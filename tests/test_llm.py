"""Configuration fallback, prompts and the model layer, with a fake endpoint."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

import pytest
from openai import APIError
from pydantic import BaseModel, ValidationError

from deepontology.build import llm as llm_module
from deepontology.build import schemas
from deepontology.build.config import Config, ConfigError, Task
from deepontology.build.llm import LLM, LLMError, load_prompt, system_prompt
from deepontology.build.state import State

ENDPOINT = {"base_url": "http://localhost", "model": "m"}
GOOD = '{"results": [{"id": "c1", "verdict": "supported"}]}'
OUTPUTS: dict[str, type[BaseModel]] = {
    "transcribe": schemas.PageText,
    "card": schemas.Cards,
    "relation": schemas.FileRelation,
    "folder": schemas.FolderSummary,
    "skeleton": schemas.Domains,
    "entities": schemas.DomainEntities,
    "extract": schemas.Extraction,
    "table": schemas.TableMeaning,
    "verify": schemas.Verdicts,
    "merge": schemas.MergeDecisions,
    "conflict": schemas.Conflict,
    "origin": schemas.Origin,
    "compare": schemas.Comparison,
    "tidy": schemas.Tidy,
    "review": schemas.Review,
}


class StreamError(APIError):
    """An error inside a stream, which carries no status code."""

    def __init__(self, text: str) -> None:
        Exception.__init__(self, text)


class FakeClient:
    """Return prepared answers and record requests."""

    def __init__(self, *answers: str, finish: str = "stop") -> None:
        self.answers = list(answers)
        self.finish = finish
        self.requests: list[dict[str, Any]] = []
        self.counts: list[int] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **request: Any) -> Any:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if answer == "stall":
            raise TimeoutError
        if answer == "busy":
            raise StreamError("Concurrency limit exceeded for user")
        if answer == "broken":
            raise StreamError("Upstream response stream ended before completion")
        finish = "" if answer.startswith("cut:") else self.finish
        return self.events(answer.removeprefix("cut:"), finish)

    async def events(self, answer: str, finish: str) -> AsyncIterator[Any]:
        for part in (answer[:9], answer[9:]):
            delta = SimpleNamespace(content=part)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=None)])
        last = SimpleNamespace(delta=SimpleNamespace(content=None), finish_reason=finish)
        yield SimpleNamespace(choices=[last])
        usage = SimpleNamespace(
            prompt_tokens=self.counts.pop(0) if self.counts else 0, completion_tokens=5
        )
        yield SimpleNamespace(choices=[], usage=usage)


def config(**extra: Any) -> Config:
    return Config.model_validate({"models": {"default": {**ENDPOINT, "vision": True}}, **extra})


def ask(llm: LLM) -> schemas.Verdicts:
    return asyncio.run(llm.run("verify", {"待核验": "c1"}, schemas.Verdicts))


def test_every_task_has_a_prompt_and_an_answer_format() -> None:
    assert set(OUTPUTS) == set(get_args(Task))
    for task in get_args(Task):
        body, sections = load_prompt(task)
        assert body.startswith("任务：") and sections
        text = system_prompt(task, OUTPUTS[task])
        assert "{工作区语言}" not in text and "JSON Schema" in text


def test_one_model_serves_every_role() -> None:
    chosen = config()
    assert {chosen.role(t) for t in get_args(Task)} == {"default"}
    more = Config.model_validate(
        {"models": {"default": ENDPOINT, "small": {**ENDPOINT, "model": "s"}}}
    )
    assert more.model("card").model == "s" and more.model("extract").model == "m"
    with pytest.raises(ConfigError):
        more.model("transcribe")


def test_task_overrides_keep_other_defaults() -> None:
    chosen = config(tasks={"extract": {"thinking": "low"}})
    assert chosen.setting("extract").thinking == "low"
    assert chosen.setting("card").thinking == "off"


def test_bad_configuration() -> None:
    with pytest.raises(ValidationError):
        Config.model_validate({"models": {"small": ENDPOINT}})
    with pytest.raises(ConfigError):
        Config().model("card")
    examples = Path(__file__).parents[1] / "examples"
    english, chinese = (Config.load(examples / f"build{x}.toml") for x in ("", ".zh-CN"))
    assert english == chinese and english.model("transcribe").model == "deepseek-flash"


def test_answers_are_cached(tmp_path: Path) -> None:
    state = State(tmp_path)
    client = FakeClient(GOOD)
    llm = LLM(config(), state, clients={"default": client})
    assert ask(llm) == ask(llm)
    assert len(client.requests) == 1
    assert llm.usage["verify"].pop("estimated_tokens") > 100
    assert llm.usage["verify"] == {
        "requests": 1,
        "cached": 1,
        "prompt_tokens": 0,
        "completion_tokens": 5,
        "prompt_cache_hit_tokens": 0,
        "reasoning_tokens": 0,
        "seconds": 0,
    }
    state.close()


def test_invalid_and_empty_answers_are_retried() -> None:
    client = FakeClient("", '{"results": [{"id": "c1", "verdict": "maybe"}]}', GOOD)
    assert ask(LLM(config(), clients={"default": client})).results[0].verdict == "supported"
    assert "verdict" in client.requests[2]["messages"][-1]["content"]


def test_silent_and_broken_connections_are_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_module, "RESEND", 0.0)
    client = FakeClient("stall", "broken", "cut:" + GOOD[:20], GOOD)
    llm = LLM(config(), clients={"default": client})
    assert ask(llm).results[0].id == "c1"
    assert llm.usage["verify"]["stalled"] == 3 and llm.usage["verify"]["requests"] == 1
    with pytest.raises(LLMError, match="没有响应"):
        ask(LLM(config(), clients={"default": FakeClient(*["stall"] * 6)}))


def test_refusals_lower_the_number_of_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_module, "WAITS", (0.0, 0.0))
    llm = LLM(config(), clients={"default": FakeClient("busy", "busy", GOOD)})
    assert ask(llm).results and llm.usage["verify"]["refused"] == 2
    assert llm._gates["default"].limit < llm.config.model("verify").concurrency
    with pytest.raises(APIError):
        ask(LLM(config(), clients={"default": FakeClient(*["busy"] * 3)}))


def test_hopeless_and_truncated_answers_fail() -> None:
    with pytest.raises(LLMError):
        ask(LLM(config(), clients={"default": FakeClient("x", "x", "x")}))
    with pytest.raises(LLMError, match="输出超过"):
        ask(LLM(config(), clients={"default": FakeClient("{", finish="length")}))


def test_thinking_and_images_in_the_request() -> None:
    client = FakeClient(GOOD, '{"blocks": []}')
    llm = LLM(config(), clients={"default": client})
    ask(llm)
    first = client.requests[0]
    assert first["extra_body"] == {"thinking": {"type": "enabled"}}
    assert first["reasoning_effort"] == "low"
    material = {"文件和页码": "a.pdf 1", "该页已提取到的文字": ""}
    page = [("image/png", b"x")]
    asyncio.run(llm.run("transcribe", material, schemas.PageText, images=page))
    second = client.requests[1]
    assert second["extra_body"] == {"thinking": {"type": "disabled"}}
    assert second["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png")


def test_material_must_match_the_prompt() -> None:
    llm = LLM(config(), clients={"default": FakeClient(GOOD)})
    with pytest.raises(ValueError, match="missing"):
        asyncio.run(llm.run("verify", {"别的": "x"}, schemas.Verdicts))


def test_small_slips_are_forgiven() -> None:
    def parse(cards: list[dict[str, Any]], last: bool = False) -> tuple[schemas.Cards, int]:
        text = "说明\n```json\n" + json.dumps({"cards": cards}) + "\n```"
        return llm_module._parse(schemas.Cards, text, last=last)

    entity = {"name": "e", "kind": "team"}
    signals = [
        {"kind": "rule", "segment": "1"},
        {"kind": "law", "segment": "2", "a": 1},
        {"kind": "metric", "segment": "3"},
    ]
    card = {"file": "F1", "entities": [entity] * 9, "signals": signals, "note": "x"}
    answer, fixed = parse([card])
    assert fixed > 0
    assert [e.kind for e in answer.cards[0].entities] == ["entity"] * 8
    assert [s.segment for s in answer.cards[0].signals] == ["1", "3"]

    # A whole card is given up only when there is no attempt left.
    with pytest.raises(ValidationError):
        parse([card, {"purpose": "p"}])
    answer, _ = parse([card, {"purpose": "p"}], last=True)
    assert [c.file for c in answer.cards] == ["F1"]
    with pytest.raises(ValidationError):
        parse([{"purpose": "p"}], last=True)
    # An answer in a format of its own is not turned into an empty card.
    with pytest.raises(ValidationError):
        parse([{"file": "F1", "title": "t", "content": "c", "type": "x"}], last=True)


def test_requests_whose_input_got_lost_are_repeated() -> None:
    client = FakeClient(GOOD, GOOD)
    client.counts = [5, 100_000]
    llm = LLM(config(), clients={"default": client})
    ask(llm)
    assert llm.usage["verify"]["lost"] == 1 and len(client.requests) == 2

    # A model that counts fewer tokens gives the same number again.
    size = llm.usage["verify"]["estimated_tokens"]
    client = FakeClient(GOOD, GOOD)
    client.counts = [size * 2 // 5] * 2
    ask(LLM(config(), clients={"default": client}))
    assert len(client.requests) == 2
