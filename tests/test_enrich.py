"""The model steps from cards to the finished graph, with scripted answers."""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TypeVar, cast

import pytest
from pydantic import BaseModel

from deepontology.build.assemble import Exporter
from deepontology.build.config import Config, Limits, Task
from deepontology.build.enrich import READING, Enriched, Stage, enrich
from deepontology.build.grouping import Group
from deepontology.build.guidance import repeats_the_user
from deepontology.build.llm import LLM, LLMError
from deepontology.build.pipeline import build
from deepontology.build.relations import apply
from deepontology.build.schemas import FileRelation
from deepontology.build.state import State
from deepontology.model import Graph
from deepontology.store import Map, compile_graph
from deepontology.views import get_view, run_search

T = TypeVar("T", bound=BaseModel)
CONFIG = Config.model_validate(
    {"models": {"default": {"base_url": "http://localhost", "model": "m", "vision": True}}}
)
POLICY = """# 采购管理办法

## 第一条 审批权限

采购申请金额超过 5 万元的，必须由总经理审批。

## 第二条 时限

供应商应当在 7 个工作日内交货，具体要求见第三条。

## 第三条 验收

验收不合格的货物不得入库。
"""
OLD = POLICY.replace("5 万元", "3 万元")


class Scripted(LLM):
    """Answer every task by simple rules and count the calls."""

    def __init__(self, state: State) -> None:
        super().__init__(CONFIG, state)
        self.calls: Counter[str] = Counter()
        self.seen: dict[str, list[str]] = {}
        self.wishes: dict[str, list[str]] = {}
        self.fail: set[str] = set()
        self.merge_as = "same"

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
        self.calls[task] += 1
        self.wishes.setdefault(task, []).append(wishes)
        text = "\n".join(material.values())
        self.seen.setdefault(task, []).append(text)
        if task in self.fail:
            raise LLMError("no answer")
        answer = output.model_validate(getattr(self, f"_{task}")(text, material))
        assert accept is None or not accept(answer)
        return answer

    def _relation(self, text: str, _: Any) -> dict[str, Any]:
        names = re.findall(r"- (F\d+)：(\S+)", text)
        order = [n for n, p in sorted(names, key=lambda x: x[1])]
        return {
            "relation": "versions",
            "order": order,
            "current": order[-1],
            "basis": "version_number",
            "reason": "版本号",
        }

    def _card(self, text: str, _: Any) -> dict[str, Any]:
        cards = []
        for part in re.split(r"(?m)^### ", text)[1:]:
            name, path = re.match(r"(F\d+)\n路径：(.+)", part).groups()  # type: ignore[union-attr]
            cards.append(
                {
                    "file": name,
                    "purpose": f"说明{Path(path).stem}",
                    "doc_type": "policy" if "办法" in path else "data",
                    "authority": "official" if "办法" in path else "unknown",
                    "domains": ["采购"],
                    "entities": [{"name": "采购申请"}],
                }
            )
        return {"cards": cards}

    def _folder(self, *_: Any) -> dict[str, Any]:
        return {"topics": [{"name": "采购", "summary": "采购审批"}], "entities": []}

    def _skeleton(self, *_: Any) -> dict[str, Any]:
        return {
            "workspace_summary": "采购资料",
            "domains": [{"name": "采购管理", "summary": "买东西", "labels": ["采购"]}],
        }

    def _entities(self, *_: Any) -> dict[str, Any]:
        entity = {"kind": "entity", "definition": "采购的申请"}
        return {"entities": [{"name": "采购申请", "aliases": ["请购单"], **entity}]}

    def _extract(self, text: str, material: Any) -> dict[str, Any]:
        if "上一轮" in material["补充材料"]:
            return {}
        passages = material["待抽取段落"]
        notes, nodes = [], []
        found = re.search(r"金额超过 (\d) 万元的，必须由总经理审批", passages)
        if found:
            quote = {"segment": "S1", "role": "rule", "quote": found.group(0)}
            rule = {"type": "rule", "text": f"超过 {found.group(1)} 万元由总经理审批"}
            notes.append({"owner": {"node": "请购单"}, "evidence": [quote], **rule})
            invented = {"segment": "S1", "quote": "金额超过 9 万元需董事会批准"}
            notes.append({**notes[0], "text": "9 万元", "evidence": [invented]})
            nodes.append({"name": "采购申请书", "is_new": True, "summary": "申请采购的单据"})
            wrong = {"segment": "S1", "quote": "验收不合格的货物不得入库"}
            owner = {"node": "采购申请书"}
            notes.append({"owner": owner, "type": "rule", "text": "臆造", "evidence": [wrong]})
            notes.append(
                {"owner": owner, "type": "rule", "text": "验收后入库", "evidence": [wrong]}
            )
        return {"nodes": nodes, "notes": notes}

    def _table(self, *_: Any) -> dict[str, Any]:
        columns = [
            {"column": "申请单号", "attribute": "单号", "type": "id"},
            {"column": "无", "attribute": "无"},
        ]
        return {"grain": "一次申请", "entity": "采购申请", "key": ["申请单号"], "columns": columns}

    def _verify(self, text: str, _: Any) -> dict[str, Any]:
        out = []
        for part in text.split("编号 ")[1:]:
            verdict = "unsupported" if "臆造" in part else "supported"
            out.append({"id": part.split("\n")[0], "verdict": verdict})
        return {"results": out}

    def _tidy(self, *_: Any) -> dict[str, Any]:
        return {"groups": []}

    def _merge(self, text: str, _: Any) -> dict[str, Any]:
        results = []
        for g in re.findall(r"### (g\d+)", text):
            results.append(
                {"group": g, "decision": self.merge_as, "canonical": "采购申请", "reason": ""}
            )
        return {"results": results}

    def _conflict(self, *_: Any) -> dict[str, Any]:
        return {"cause": "conflict", "caveat": "两份文件的限额不同", "reason": ""}

    def _review(self, *_: Any) -> dict[str, Any]:
        return {"verdict": "conflict"}

    def _origin(self, text: str, _: Any) -> dict[str, Any]:
        return {"title": "采购管理办法", "kind": "internal", "applies_to": "全体部门"}

    def _compare(self, *_: Any) -> dict[str, Any]:
        return {"differences": []}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "ws"
    (folder / "制度").mkdir(parents=True)
    (folder / "制度" / "采购管理办法_v1.md").write_text(OLD, encoding="utf-8")
    (folder / "制度" / "采购管理办法_v2.md").write_text(POLICY, encoding="utf-8")
    rows = "\n".join(f"PR-{n},部门{n % 3},{n * 100}" for n in range(1, 9))
    (folder / "申请.csv").write_text(f"申请单号,申请部门,金额\n{rows}\n", encoding="utf-8")
    return folder


@pytest.fixture
def state(tmp_path: Path) -> Iterator[State]:
    opened = State(tmp_path / "state")
    yield opened
    opened.close()


def run(
    root: Path,
    state: State,
    llm: LLM,
    until: Stage = "graph",
    config: Config = CONFIG,
    approve: Callable[[int, bool], bool] = lambda _, __: True,
) -> Enriched:
    result = build(root, state, config, workers=1)
    llm.config = config
    return asyncio.run(
        enrich(root, state, config, llm, result, "示例", until=until, approve=approve)
    )


def wanting(**extra: Any) -> Config:
    """The usual configuration with wishes of a user."""
    return Config.model_validate({**CONFIG.model_dump(exclude_unset=True), **extra})


def named(graph: Graph, name: str) -> Any:
    return next(n for n in graph.nodes if n.name == name)


def test_a_workspace_becomes_a_graph(root: Path, state: State, tmp_path: Path) -> None:
    llm = Scripted(state)
    done = run(root, state, llm)
    node = named(done.graph, "采购申请")
    rules = {n.text: n for n in node.notes if n.type == "rule"}
    # The alias, the merged name and the core entity are one node.
    assert "采购申请书" in node.aliases and len(done.graph.nodes) == 1
    assert rules["超过 5 万元由总经理审批"].status == "verified"
    # The old version is not extracted, made-up quotes and refuted claims are left out.
    assert not any("3 万元" in t or "9 万元" in t or "臆造" in t for t in rules)
    assert done.stats["quotes_not_found"] == 1
    current = [s for s in done.graph.sources if s.authoritative]
    assert [s.path for s in current] == ["制度/采购管理办法_v2.md"]
    # Only real columns are kept, and the key is confirmed by the data.
    assert [(a.column, a.key) for a in node.attributes] == [("申请单号", True)]
    assert node.data[0].files == ["申请.csv"]
    compile_graph(done.graph, root, tmp_path / "m.sqlite")
    m = Map(tmp_path / "m.sqlite")
    try:
        assert "总经理" in get_view(m, node.id) and node.id in run_search(m, "请购单谁审批")
    finally:
        m.close()


def test_a_second_build_asks_nothing_and_keeps_ids(root: Path, state: State) -> None:
    first = run(root, state, Scripted(state)).graph
    again = Scripted(state)
    second = run(root, state, again).graph
    assert not again.calls and second == first


def test_only_changed_files_are_read_again(root: Path, state: State) -> None:
    first = run(root, state, Scripted(state)).graph
    (root / "制度" / "考勤办法.md").write_text(
        "# 考勤办法\n\n员工每月迟到不得超过 3 次，超过的必须说明原因并由主管确认。\n",
        encoding="utf-8",
    )
    llm = Scripted(state)
    second = run(root, state, llm).graph
    assert llm.calls["card"] == 1 and llm.calls["extract"] == 2 and not llm.calls["skeleton"]
    assert all("考勤" in text for text in llm.seen["extract"])
    # The rule that gave nothing is pointed out once more.
    assert "还没有写进结论" in llm.seen["extract"][1]
    assert named(second, "采购申请").id == named(first, "采购申请").id


def test_known_facts_stay_when_the_budget_is_used_up(root: Path, state: State) -> None:
    first = run(root, state, Scripted(state)).graph
    poor = CONFIG.model_copy(update={"limits": Limits(extract_tokens=0)})
    result = build(root, state, poor, workers=1)
    llm = Scripted(state)
    second = asyncio.run(enrich(root, state, poor, llm, result, "示例")).graph
    assert not llm.calls["extract"] and second.nodes == first.nodes


def test_one_huge_file_is_read_only_up_to_its_limit(root: Path, state: State) -> None:
    parts = [
        f"## {n}、第{n}类物品\n\n"
        + "".join(f"第{n}类第{i}种物品必须在{i}日内登记，不得超过{n}次。\n" for i in range(1, 60))
        for n in range(1, 7)
    ]
    (root / "制度" / "大全.md").write_text("# 物品大全\n\n" + "\n".join(parts), encoding="utf-8")

    def batches(limit: int) -> int:
        folder = State(state.folder.parent / f"state{limit}")
        config = CONFIG.model_copy(update={"limits": Limits(file_tokens=limit)})
        llm = Scripted(folder)
        result = build(root, folder, config, workers=1)
        asyncio.run(enrich(root, folder, config, llm, result, "示例"))
        return sum("种物品" in text for text in llm.seen["extract"])

    assert batches(1) < batches(40_000)


def test_merged_nodes_still_answer_to_their_old_id(root: Path, state: State) -> None:
    llm = Scripted(state)
    llm.merge_as = "different"
    old = named(run(root, state, llm).graph, "采购申请书").id
    (state.folder / "corrections.json").write_text(
        json.dumps({"merge": [["采购申请", "采购申请书"]]}), encoding="utf-8"
    )
    for _ in range(2):  # The old ID must survive later builds as well.
        node = named(run(root, state, llm).graph, "采购申请")
        assert node.former_ids == [old] and node.id != old


def test_a_failed_step_costs_only_its_own_work(root: Path, state: State) -> None:
    llm = Scripted(state)
    llm.fail = {"verify", "relation", "merge"}
    done = run(root, state, llm)
    # Undecided versions are both read, and nothing counts as verified.
    assert not any(s.authoritative for s in done.graph.sources)
    notes = [n for _, n in done.graph.notes()]
    assert notes and all(n.status != "verified" for n in notes)
    assert any("3 万元" in n.text for n in notes)
    assert done.stats["problems"]


def test_stopping_early(root: Path, state: State) -> None:
    llm = Scripted(state)
    done = run(root, state, llm, until="plan")
    assert done.stats["plan"]["tokens"] > 0 and not llm.calls["extract"]  # type: ignore[index]


def test_wishes_repeat_only_the_work_they_concern(root: Path, state: State) -> None:
    text = "# 市场报告\n\n本季度天气转冷，灯具的销量有所回升，下季度预计保持平稳，不需要调整。\n"
    (root / "报告.md").write_text(text, encoding="utf-8")
    run(root, state, Scripted(state))
    guide = {"terms": {"验收": "指入库前的质检"}, "focus": ["灯具销量"], "about": "灯具公司"}
    llm = Scripted(state)
    done = run(root, state, llm, config=wanting(guide=guide))
    assert not llm.calls["card"] and not llm.calls["table"] and not llm.calls["skeleton"]
    told = [w for w in llm.wishes["extract"] if w]
    assert any("验收" in w and "质检" in w for w in told)
    assert any("灯具销量" in w for w in told) and not any("灯具公司" in w for w in told)
    assert any("灯具的销量有所回升" in seen for seen in llm.seen["extract"])
    assert not any(llm.wishes.get("verify", [])), "checking never sees the wishes"
    assert done.stats["skeleton_outdated"]
    again = Scripted(state)
    run(root, state, again, config=wanting(guide=guide))
    assert not again.calls


def test_remarks_of_the_user_are_no_evidence() -> None:
    told = "关于这份文件：一行是一笔付款；同一合同分期付款时有多行，不能按合同号去重"
    row = "FK2025001 | HT2025001 | 2025-03-14 | 预付款 | 8880.0"
    assert repeats_the_user("同一合同分期付款时有多行，不能按合同编号去重", [row], told)
    rule = "同一合同分期付款的，不能按合同号去重。"
    assert not repeats_the_user("分期付款不能按合同号去重", [rule], told), "the file says so too"
    assert not repeats_the_user("预付款不超过合同金额的三成", [row], told)


def test_private_files_never_reach_the_model(root: Path, state: State, tmp_path: Path) -> None:
    secret = "超过 8 万元的奖金必须由董事长审批"
    (root / "人事").mkdir()
    (root / "人事" / "奖金制度.md").write_text(f"# 奖金\n\n{secret}。\n", encoding="utf-8")
    (root / "人事" / "奖金制度2.md").write_text(f"# 奖金\n\n{secret}！\n", encoding="utf-8")
    # The second rule adds a remark and must not undo the first.
    rules = [{"match": "人事/", "send": False}, {"match": "*.md", "note": "正式文件"}]
    llm = Scripted(state)
    graph = run(root, state, llm, config=wanting(files=rules)).graph
    sent = "\n".join(t for texts in [*llm.seen.values(), *llm.wishes.values()] for t in texts)
    assert "采购" in sent
    assert "董事长" not in sent and "奖金" not in sent and "人事" not in sent
    compile_graph(graph, root, tmp_path / "map.sqlite")
    m = Map(tmp_path / "map.sqlite", root)
    try:
        assert "董事长" in run_search(m, "奖金审批")
    finally:
        m.close()


def test_a_private_copy_protects_its_twin(root: Path, state: State) -> None:
    (root / "人事").mkdir()
    text = (root / "制度" / "采购管理办法_v2.md").read_text(encoding="utf-8")
    (root / "人事" / "副本.md").write_text(text, encoding="utf-8")
    llm = Scripted(state)
    run(root, state, llm, config=wanting(files=[{"match": "人事/", "send": False}]))
    assert not any("5 万元" in t for texts in llm.seen.values() for t in texts)


def test_rules_decide_how_closely_files_are_read(root: Path, state: State) -> None:
    text = "# 闲谈\n\n今天大家聊了聊办公室的绿植和窗帘的颜色，没有别的事情需要记录下来。\n"
    (root / "闲谈.md").write_text(text, encoding="utf-8")
    rules = [
        {"match": "闲谈.md", "read": "full", "note": "这是装修要求"},
        {"match": "制度/", "read": "search"},
        {"match": "*.csv", "read": "ignore"},
    ]
    llm = Scripted(state)
    done = run(root, state, llm, config=wanting(files=rules))
    texts = "\n".join(llm.seen["extract"])
    assert "绿植" in texts and "总经理" not in texts and not llm.calls["table"]
    assert "装修要求" in llm.wishes["extract"][0] and "装修要求" in "".join(llm.wishes["card"])
    about = {s.path: s.summary for s in done.graph.sources}
    assert "用户说明：这是装修要求" in about["闲谈.md"]
    reading = json.loads(state.get(READING) or "")
    assert reading["闲谈.md"]["read"] == reading["闲谈.md"]["tokens"] > 0
    assert "按规则只供搜索" in reading["制度/采购管理办法_v2.md"]["why"]
    assert all(s.path != "申请.csv" for s in done.graph.sources)


def test_a_dry_run_asks_nothing_and_predicts_the_plan(root: Path, state: State) -> None:
    class Silent(LLM):
        def _client(self, *_: Any) -> Any:
            raise AssertionError("asked")

    dry = Silent(CONFIG, state, dry=True)
    before = run(root, state, dry, "plan").stats
    assert before["open"] == {"判断文件关系": 1, "资料卡": 3} and "to_read" not in before
    run(root, state, Scripted(state), "skeleton")
    seen = run(root, state, dry, "plan").stats
    planned = cast(Any, run(root, state, Scripted(state), "plan").stats["to_read"])
    assert not seen["open"] and seen["to_read"] == planned and planned["tokens"] > 0


def test_answers_about_groups() -> None:
    names = {"F1": "a", "F2": "b", "F3": "c"}
    group = Group("sg_1", "series", ["a", "b", "c"], "", representatives=["a", "b", "c"])

    def decide(kind: str = "周报", **answer: Any) -> Group | None:
        docs: Any = {u: SimpleNamespace(path=f"d/{kind}_v{n}.md") for n, u in enumerate("abc")}
        return apply(group, FileRelation(**answer), names, docs)

    few = decide(relation="series", interchangeable=True)
    assert few and few.uniform and few.sure
    # Every agreement is valid on its own, even if the model sees one template.
    bound = decide("合作协议", relation="series", interchangeable=True)
    assert bound and not bound.uniform and bound.representatives == ["a", "b", "c"]
    each = decide(relation="series")
    assert each and not each.uniform and each.representatives == ["a", "b", "c"]
    assert decide(relation="unclear") is None and decide(relation="unrelated") is None
    unsure = decide(relation="versions", order=["F1", "F2", "F3"], current="F3", basis="none")
    assert unsure and not unsure.current and not unsure.sure
    split = decide(relation="versions", outliers=["F1"], current="F3", basis="version_number")
    assert split and split.members == ["b", "c"] and split.current == "c"


def test_series_members_are_named_when_no_pattern_fits() -> None:
    paths = [f"看板/{x}看板.csv" for x in ("1月", "2月", "Q1", "Q2")]
    docs = {str(i): SimpleNamespace(path=p) for i, p in enumerate(paths)}
    group = Group("sg_1", "series", list(docs), "", uniform=True)
    out = Exporter(cast(Any, SimpleNamespace(docs=docs, groups=[group], all_paths=paths)), {})
    entity = SimpleNamespace(files=Counter({"0": 1}))
    found = out.files(cast(Any, entity))
    assert [f.path for f in found] == sorted(paths) and "共 4 份" in found[0].note
