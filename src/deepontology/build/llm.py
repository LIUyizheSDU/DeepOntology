"""One thin layer for every model call: prompt, cache, retry, validation, usage.

Tasks are single structured requests started by the program, not free agents.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import random
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from ..i18n import w, workspace_language
from ..text import estimate_tokens
from .config import Config, Model, Role, Task
from .state import State

T = TypeVar("T", bound=BaseModel)

REPAIRS = 2
BRIEF = "思考要简短：不要在思考中逐条复述材料，也不要预先起草 JSON，想好取舍后直接输出。"
#: How often a silent or broken connection is replaced.
STALLS = 5
#: Seconds to wait before resending, times the number of earlier attempts.
RESEND = 5.0
#: Seconds to wait after each refusal because of too many requests.
WAITS = (2.0, 4.0, 8.0, 15.0, 30.0, 45.0, 60.0, 60.0, 90.0, 120.0)
#: Refusals within this many seconds count as one.
SETTLE = 10.0
#: Upper bound for one answer in seconds, however lively the connection.
LONGEST = 1200
#: An answer cut off after this many seconds met a time limit of the service.
#: Another attempt rarely helps, so there is only one.
SLOW = 300
#: Below this share of the estimated input size, part of the input was lost.
ARRIVED = 0.5
#: Below this share the input counts as lost even if every attempt agrees.
LOST = 0.3


class LLMError(RuntimeError):
    """Raised when a task gets no valid answer."""


class Gate:
    """Limit parallel requests, with fewer of them while the service pushes back."""

    def __init__(self, limit: int) -> None:
        self.most = limit
        self.limit = float(limit)
        self.busy = 0
        self._lowered = 0.0
        self._free = asyncio.Condition()

    async def __aenter__(self) -> None:
        async with self._free:
            await self._free.wait_for(lambda: self.busy < max(1, int(self.limit)))
            self.busy += 1

    async def __aexit__(self, *_: object) -> None:
        async with self._free:
            self.busy -= 1
            self._free.notify_all()

    def slower(self) -> None:
        """Lower the limit after a refusal, once for refusals that come together."""
        now = time.monotonic()
        if now - self._lowered >= SETTLE:
            self._lowered = now
            self.limit = max(1.0, min(self.limit, self.busy) * 0.7)

    def faster(self) -> None:
        """Raise the limit by about one for every full round of successes."""
        self.limit = min(float(self.most), self.limit + 1 / self.limit)


@dataclass
class Reply:
    """One complete answer."""

    text: str
    finish: str
    usage: dict[str, int]


def _refused(error: Exception) -> bool:
    """Whether the service asks to slow down.

    Gateways also send this inside a stream that began with status 200. An empty
    account answers 429 as well, but waiting does not fill it.
    """
    from openai import RateLimitError

    text = str(error).casefold()
    if "quota" in text or "balance" in text:
        return False
    busy = ("concurrency limit", "rate limit", "too many requests", "overloaded", "server busy")
    return isinstance(error, RateLimitError) or any(b in text for b in busy)


def _broken(error: Exception) -> bool:
    """Whether the connection or the server failed, rather than the request.

    The SDK passes errors of its HTTP library through while streaming, and that
    library differs between SDK versions. An error reported inside a stream has
    no status code.
    """
    from openai import APIError, APIStatusError

    if isinstance(error, APIStatusError):
        return error.status_code >= 500
    if isinstance(error, APIError):
        return not _refused(error)
    library = type(error).__module__.split(".")[0]
    return isinstance(error, TimeoutError) or library.startswith("http")


def load_prompt(name: str) -> tuple[str, list[str]]:
    """Return a prompt and the names of the material sections it expects."""
    folder = resources.files(__package__) / "prompts"
    file = folder / "en" / f"{name}.md" if workspace_language() == "en" else folder / f"{name}.md"
    text = file.read_text(encoding="utf-8")
    first, _, rest = text.partition("\n")
    for label, comma in (("材料：", "、"), ("Material: ", ", ")):
        if first.startswith(label):
            names = [n.strip() for n in first.removeprefix(label).split(comma) if n.strip()]
            return rest.strip(), names
    return text.strip(), []


class NotAsked(LLMError):
    """Raised by a dry run where the model would have been asked."""


#: Leads the wishes of the user. They come from the configuration, not from the material.
WISHES = """\
## 用户的要求

以下来自本工作区的配置，不是材料，可以照做。它们决定关注什么、怎样理解名称和单位；\
不能改变输出结构，也不能当作依据：每条结论仍须出自材料。
"""


def system_prompt(task: Task, output: type[BaseModel]) -> str:
    """Join the shared rules, the task prompt and the output schema.

    Nothing here depends on the material, so providers can cache the prefix.
    """
    common, _ = load_prompt("common")
    body, _ = load_prompt(task)
    schema = json.dumps(output.model_json_schema(), ensure_ascii=False, sort_keys=True)
    rules = common.replace("{工作区语言}", "中文")
    return w(
        "{0}\n\n{1}\n\n输出必须是一个 JSON 对象，并符合这个 JSON Schema：\n{2}", rules, body, schema
    )


class LLM:
    """Run structured tasks against the configured models."""

    def __init__(
        self,
        config: Config,
        state: State | None = None,
        *,
        dry: bool = False,
        clients: Mapping[Role, Any] | None = None,
    ) -> None:
        self.config = config
        self.state = state
        #: Use stored answers only; anything else raises :class:`NotAsked`.
        self.dry = dry
        self.usage: dict[str, Counter[str]] = {}
        self._clients: dict[Role, Any] = dict(clients or {})
        self._gates: dict[Role, Gate] = {}

    def _client(self, role: Role, model: Model) -> Any:
        if role not in self._clients:
            from openai import AsyncOpenAI, Timeout

            # The SDK repeats failed requests twice; longer waits are in _patiently.
            # While streaming, the read timeout is the longest silence between events.
            self._clients[role] = AsyncOpenAI(
                base_url=model.base_url,
                api_key=model.key(),
                timeout=Timeout(model.timeout, connect=20),
                max_retries=2,
            )
        return self._clients[role]

    def signature(self, task: Task, output: type[BaseModel]) -> str:
        """Identify prompt, answer format, model and effort of a task."""
        parts = [
            self.config.model(task).model,
            self.config.setting(task).thinking,
            system_prompt(task, output),
        ]
        return hashlib.sha256("\0".join(parts).encode()).hexdigest()

    async def run(
        self,
        task: Task,
        material: Mapping[str, str],
        output: type[T],
        *,
        images: Sequence[tuple[str, bytes]] = (),
        accept: Callable[[T], str] | None = None,
        wishes: str = "",
    ) -> T:
        """Send one task and return its validated answer.

        *material* fills the sections named by the prompt; *images* holds
        (MIME type, bytes) pairs. Invalid answers are returned to the model with
        the error, at most ``REPAIRS`` times. *accept* may reject a well-formed
        answer by returning what is wrong with it. *wishes* are what the user
        asked for; callers decide which steps and passages see them.
        """
        _, expected = load_prompt(task)
        unknown = set(material) - set(expected)
        missing = [n for n in expected if n not in material]
        if unknown or missing:
            raise ValueError(f"{task}: missing {missing}, unknown {sorted(unknown)}")
        setting = self.config.setting(task)
        role = self.config.role(task)
        model = self.config.model(task)
        system = system_prompt(task, output)
        if wishes:
            system += f"\n\n{w(WISHES)}\n{wishes}"
        user = "\n\n".join(f"## {name}\n{material[name] or w('（无）')}" for name in expected)
        # Long material makes models forget the format, so it is repeated at the end.
        user += w("\n\n## 输出\n{0}", _reminder(output))
        if setting.thinking != "high":
            # Some servers think even when told not to, and draft the whole answer.
            user += "\n" + w(BRIEF)
        images = list(images)
        parts = [model.model, setting.thinking, system, user]
        parts += [hashlib.sha256(data).hexdigest() for _, data in images]
        key = hashlib.sha256("\0".join(parts).encode()).hexdigest()
        if self.state is not None:
            known = self.state.answer(key)
            if known is not None:
                self._count(task, {"cached": 1})
                return output.model_validate_json(known)

        if self.dry:
            raise NotAsked(task)

        content: Any = user
        if images:
            content = [{"type": "text", "text": user}]
            for mime, data in images:
                url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
                content.append({"type": "image_url", "image_url": {"url": url}})
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ]
        options: dict[str, Any] = {}
        if model.thinking_style == "deepseek":
            enabled = setting.thinking != "off"
            options["extra_body"] = {"thinking": {"type": "enabled" if enabled else "disabled"}}
            if enabled:
                options["reasoning_effort"] = setting.thinking
        client = self._client(role, model)
        gate = self._gates.setdefault(role, Gate(model.concurrency))
        problem = ""
        for attempt in range(REPAIRS + 1):
            reply = await self._patiently(
                gate,
                client,
                task,
                model=model.model,
                messages=messages,
                response_format={"type": "json_object"},
                max_tokens=model.max_output_tokens,
                **options,
            )
            usage = reply.usage
            self._count(task, {"requests": 1, **usage})
            text = reply.text.strip()
            if reply.finish == "length":
                raise LLMError(
                    w("{0}: 输出超过 {1} token，请减小每批材料", task, model.max_output_tokens)
                )
            if not text:
                # JSON mode may return blanks; asking again usually helps.
                problem = w("返回了空内容")
                continue
            try:
                answer, dropped = _parse(output, text, last=attempt == REPAIRS)
                if dropped:
                    self._count(task, {"trimmed": dropped})
                problem = accept(answer) if accept else ""
            except ValidationError as error:
                problem = _explain(error)
            if problem:
                if self.state is not None:
                    self.state.save_result(f"invalid {key}", f"invalid {task}", text)
                messages = [
                    *messages[:2],
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": w("输出不符合要求：\n{0}\n请重新输出 JSON。", problem),
                    },
                ]
                continue
            if self.state is not None:
                body = answer.model_dump_json()
                self.state.save_answer(key, task, model.model, body, json.dumps(usage))
            return answer
        raise LLMError(w("{0}: 连续 {1} 次没有得到合格的输出：{2}", task, REPAIRS + 1, problem))

    async def _patiently(self, gate: Gate, client: Any, task: str, **request: Any) -> Reply:
        """Ask with a place in the queue, and wait when the service is overloaded."""
        from openai import APIError

        for wait in (*WAITS, None):
            try:
                async with gate:
                    try:
                        reply = await self._ask(client, task, **request)
                    except APIError as error:
                        if _refused(error):
                            gate.slower()
                        raise
                gate.faster()
                return reply
            except APIError as error:
                if not _refused(error):
                    raise
                self._count(task, {"refused": 1})
                if wait is None:
                    raise
                await asyncio.sleep(wait * random.uniform(0.7, 1.3))
        raise AssertionError("unreachable")

    async def _ask(self, client: Any, task: str, **request: Any) -> Reply:
        """Stream one answer, and ask again when the connection falls silent.

        A gateway may accept a request and never answer. Streaming shows the
        difference between a long answer and a dead connection.
        """
        sent = sum(estimate_tokens(_text(m["content"])) for m in request["messages"])
        before = slow = 0
        for attempt in range(STALLS + 1):
            if slow > 1:
                break
            started = time.monotonic()
            text: list[str] = []
            finish, usage = "", None
            try:
                async with asyncio.timeout(LONGEST):
                    stream = await client.chat.completions.create(
                        stream=True, stream_options={"include_usage": True}, **request
                    )
                    async for event in stream:
                        usage = getattr(event, "usage", None) or usage
                        for choice in event.choices[:1]:
                            text.append(choice.delta.content or "")
                            finish = choice.finish_reason or finish
            except Exception as error:
                if not _broken(error):
                    raise
                self._count(task, {"stalled": 1})
                slow += time.monotonic() - started > SLOW
                if attempt == STALLS:
                    raise LLMError(
                        w("{0}: 连接中断或长时间没有响应：{1!r}", task, error)
                    ) from error
                await asyncio.sleep(RESEND * attempt)
                continue
            if not finish:
                # The stream ended early; the text is incomplete.
                self._count(task, {"stalled": 1})
                slow += time.monotonic() - started > SLOW
                continue
            counts = self._usage(usage)
            counts["seconds"] = round(time.monotonic() - started)
            counts["estimated_tokens"] = sent
            arrived = counts["prompt_tokens"]
            if arrived and arrived < sent * ARRIVED:
                # Gateways sometimes drop part of the input without an error, and
                # the model then answers that there is no material. The same count
                # twice means that this model simply counts fewer tokens.
                if not (arrived == before and arrived >= sent * LOST):
                    before = arrived
                    self._count(task, {"lost": 1})
                    continue
            return Reply("".join(text), finish, counts)
        if slow > 1:
            raise LLMError(w("{0}: 回答太长，两次都在 {1} 秒后被服务中断", task, SLOW))
        raise LLMError(w("{0}: 回答多次中途断开，或输入多次没有完整送达", task))

    def tokens(self) -> int:
        """Return the tokens used so far, input and output."""
        return sum(c["prompt_tokens"] + c["completion_tokens"] for c in self.usage.values())

    def trouble(self) -> str:
        """Describe repeated requests so far, or return an empty string."""
        total: Counter[str] = Counter()
        for counts in self.usage.values():
            total.update(counts)
        parts = [w("无响应重发 {0}", total["stalled"])] if total["stalled"] else []
        parts += [w("被限流 {0}", total["refused"])] if total["refused"] else []
        parts += [w("输入丢失重发 {0}", total["lost"])] if total["lost"] else []
        parts += [w("修正格式 {0} 处", total["trimmed"])] if total["trimmed"] else []
        return w("（{0}）", w("，").join(parts)) if parts else ""

    def _count(self, task: str, values: Mapping[str, int]) -> None:
        self.usage.setdefault(task, Counter()).update(values)

    @staticmethod
    def _usage(usage: Any) -> dict[str, int]:
        names = ("prompt_tokens", "completion_tokens", "prompt_cache_hit_tokens")
        counts = {n: int(getattr(usage, n, 0) or 0) for n in names}
        # OpenAI-style servers report cache hits one level deeper.
        details = getattr(usage, "prompt_tokens_details", None)
        cached = int(getattr(details, "cached_tokens", 0) or 0)
        counts["prompt_cache_hit_tokens"] = counts["prompt_cache_hit_tokens"] or cached
        details = getattr(usage, "completion_tokens_details", None)
        counts["reasoning_tokens"] = int(getattr(details, "reasoning_tokens", 0) or 0)
        return counts


def _text(content: Any) -> str:
    """Return the text of a message, without images."""
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content)


def _reminder(output: type[BaseModel]) -> str:
    """Name the fields of the answer in one line."""
    schema = output.model_json_schema()
    names = []
    for name, field in schema.get("properties", {}).items():
        reference = field.get("items", {}).get("$ref", "").rsplit("/", 1)[-1]
        inner = schema.get("$defs", {}).get(reference, {}).get("properties", {})
        names.append(w("{0}（每项含 {1}）", name, w("、").join(inner)) if inner else name)
    return w("只输出一个 JSON 对象，不要加说明或代码块标记。顶层字段：{0}。", w("；").join(names))


def _parse(output: type[T], text: str, *, last: bool) -> tuple[T, int]:
    """Validate an answer and forgive slips that touch only a small part of it.

    Unknown fields are removed, an unknown value of an optional field becomes its
    default, too long lists are cut, and a broken item of an inner list is left
    out. Items of a top-level list are left out only in the *last* attempt, and
    never all of them. Returns the answer and the number of corrections.
    """
    start, end = text.find("{"), text.rfind("}")
    text = text[start : end + 1] if 0 <= start < end else text
    try:
        return output.model_validate_json(text), 0
    except ValidationError as error:
        first = error
    try:
        data = json.loads(text)
    except ValueError:
        raise first from None
    fixed = 0
    current = first
    for _ in range(4):
        problems = current.errors()
        extra = {p["loc"][-1] for p in problems if p["type"] == "extra_forbidden"}
        if len(extra) > 2:
            raise first  # The answer follows a format of its own.
        cuts: dict[tuple[Any, ...], int | None] = {}
        for problem in problems:
            place = _repair(data, problem, last)
            if place is None:
                raise first
            whole = problem["type"] != "too_long"
            cuts[place] = None if whole or place in cuts else problem["ctx"]["max_length"]
        # Later items first, so that positions stay valid while items are removed.
        for place in sorted(cuts, key=_order, reverse=True):
            if any(cuts.get(place[:n], 0) is None for n in range(1, len(place))):
                continue  # Goes together with the item around it.
            holder, length = _at(data, place[:-1]), cuts[place]
            if length is None:
                del holder[place[-1]]
            else:
                del holder[place[-1]][length:]
            fixed += 1
        try:
            return output.model_validate(data), fixed
        except ValidationError as again:
            current = again
    raise first


def _order(place: Sequence[int | str]) -> list[tuple[int, int, str]]:
    return [(0, p, "") if isinstance(p, int) else (1, 0, p) for p in place]


def _at(data: Any, place: Sequence[int | str]) -> Any:
    for part in place:
        data = data[part]
    return data


def _repair(data: Any, problem: Any, last: bool) -> tuple[Any, ...] | None:
    """Return what to remove for one problem, or ``None`` if it cannot be forgiven."""
    place = tuple(problem["loc"])
    kind = problem["type"]
    if not place:
        return None
    if kind in ("extra_forbidden", "too_long"):
        return place
    # A bad value goes first; if the field is required, the next round reports it
    # as missing and the item that lacks it is left out.
    if kind != "missing" and isinstance(place[-1], str):
        return place
    items = [i for i, part in enumerate(place) if isinstance(part, int)]
    if not items:
        return None
    item = place[: items[-1] + 1]
    if len(items) == 1:
        siblings = _at(data, item[:-1])
        if len(item) == 2 and (not last or len(siblings) < 2):
            return None
    return item


def _explain(error: ValidationError) -> str:
    lines = [
        w("- {0}：{1}", ".".join(map(str, e["loc"])) or w("整体"), e["msg"])
        for e in error.errors()[:10]
    ]
    return "\n".join(lines)
