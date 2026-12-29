"""Where rules come from, what documents disagree on, and what is said twice."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from test_enrich import Scripted, named, run

from deepontology.build.config import Task
from deepontology.build.merge import _condition
from deepontology.build.quotes import uncited
from deepontology.build.state import State
from deepontology.corrections import Corrections
from deepontology.model import Graph
from deepontology.store import Map, compile_graph
from deepontology.views import get_view

HOTEL = "# {title}\n\n## 住宿标准\n\n经理级员工出差住宿费标准不超过 {limit} 元每晚，超出自理。\n\n"
MEAL = "## 餐费标准\n\n员工出差餐费补贴标准为每天 {meal} 元，由部门经理审批后报销。\n"


class Travel(Scripted):
    """Take every sentence with an amount as a rule."""

    unsupported = False

    def _relation(self, *_: Any) -> dict[str, Any]:
        return {"relation": "unrelated"}

    def _entities(self, *_: Any) -> dict[str, Any]:
        names = ["差旅费", "从不出现的名称"]
        return {"entities": [{"name": n, "kind": "entity", "definition": n} for n in names]}

    def _extract(self, text: str, material: Any) -> dict[str, Any]:
        if "上一轮" in material["补充材料"]:
            return {}
        notes = []
        for line in material["待抽取段落"].splitlines():
            if " 元" in line:
                quote = {"segment": "S1", "quote": line.strip()}
                rule = {"type": "rule", "text": line.strip(), "evidence": [quote]}
                notes.append({"owner": {"node": "差旅费"}, **rule})
        return {"nodes": [{"name": "附件.xlsx", "is_new": True}], "notes": notes}

    def _origin(self, text: str, _: Any) -> dict[str, Any]:
        abroad = "海外" in text
        return {
            "title": "海外差旅办法" if abroad else "差旅费管理规定",
            "kind": "internal",
            "applies_to": "海外分公司" if abroad else "总部",
        }

    def _compare(self, text: str, _: Any) -> dict[str, Any]:
        difference = {
            "topic": "住宿费",
            "left": ["a1"],
            "right": ["b1", "b99"],
            "relation": "scope",
            "statement": "经理级住宿费上限不同：一份规定 500 元，另一份规定 220 元。",
        }
        invented = {**difference, "statement": "一份规定 777 元，另一份规定 220 元。"}
        return {"differences": [difference, invented]}


@pytest.fixture
def travel(tmp_path: Path) -> Path:
    folder = tmp_path / "ws"
    folder.mkdir()
    for title, limit, meal in (("差旅费管理规定", 500, 100), ("海外差旅办法", 220, 100)):
        text = HOTEL.format(title=title, limit=limit) + MEAL.format(meal=meal)
        (folder / f"{title}.md").write_text(text, encoding="utf-8")
    return folder


@pytest.fixture
def state(tmp_path: Path) -> Any:
    opened = State(tmp_path / "state")
    yield opened
    opened.close()


def test_differing_policies_are_pointed_out(travel: Path, state: State, tmp_path: Path) -> None:
    llm = Travel(state)
    done = run(travel, state, llm)
    node = named(done.graph, "差旅费")
    caveats = [n for n in node.notes if n.type == "caveat"]
    assert caveats[0].text == "经理级住宿费上限不同：一份规定 500 元，另一份规定 220 元。"
    assert not any("777" in c.text for c in caveats)
    # The proof quotes both files, and the reader sees whom each one binds.
    files = {
        s.source for s in done.graph.segments for r in caveats[0].evidence if r.segment == s.id
    }
    assert len(files) == 2
    compile_graph(done.graph, travel, tmp_path / "m.sqlite")
    m = Map(tmp_path / "m.sqlite")
    try:
        view = get_view(m, node.id)
    finally:
        m.close()
    assert "《海外差旅办法》" in view and "适用：海外分公司" in view and "适用：总部" in view
    assert view.index("500 元，另一份") < view.index("## 规则")
    again = Travel(state)
    assert run(travel, state, again).graph == done.graph and not again.calls


class Clash(Travel):
    """Both rules bind the same people, so only one of them can hold."""

    def _compare(self, text: str, material: Any) -> dict[str, Any]:
        found = super()._compare(text, material)["differences"][0]
        return {"differences": [{**found, "relation": "conflict"}]}


def texts(graph: Graph, notes: list[str]) -> list[str]:
    known = {note.id: note.text for _, note in graph.notes()}
    return [known[i] for i in notes]


def test_a_person_settles_a_contradiction(travel: Path, state: State) -> None:
    first = run(travel, state, Clash(state)).graph
    (dispute,) = first.disputes
    assert dispute.kind == "conflict" and dispute.text
    (left,), (right,) = (texts(first, side) for side in dispute.sides)
    assert {"500" in left, "500" in right} == {True, False}
    status = {n.text: n.status for _, n in first.notes()}
    assert status[left] == status[right] == "disputed"

    # Decisions come after all comparisons, so that they cost nothing.
    corrections = Corrections()
    corrections.add("prefer", left, "", right)
    corrections.save(state.folder)
    llm = Clash(state)
    done = run(travel, state, llm)
    left_over = {n.text: n.status for _, n in done.graph.notes()}
    assert not llm.calls and not done.graph.disputes
    assert left_over[left] == "verified" and right not in left_over
    assert dispute.text not in left_over
    assert len(done.sections["按人工裁定不采用的说法"]) == 1

    # The latest decision about the same statements counts.
    corrections.add("both", left, right)
    assert [e.kind for e in corrections.entries()] == ["both"]
    corrections.save(state.folder)
    kept = {n.text: n.status for _, n in run(travel, state, Clash(state)).graph.notes()}
    assert kept[left] == kept[right] == "verified" and dispute.text not in kept
    assert corrections.remove(corrections.entries()[0]) and not corrections.entries()


def test_a_decision_ends_with_the_statement_it_chose(travel: Path, state: State) -> None:
    first = run(travel, state, Clash(state)).graph
    left, right = (texts(first, side)[0] for side in first.disputes[0].sides)
    corrections = Corrections()
    corrections.add("prefer", "早已删掉的规定", "", left)
    corrections.save(state.folder)
    graph = run(travel, state, Clash(state)).graph
    assert {left, right} <= {n.text for _, n in graph.notes()} and graph.disputes


def test_many_new_comparisons_need_consent(travel: Path, state: State) -> None:
    run(travel, state, Travel(state))
    asked: list[bool] = []

    def refuse(_: int, reading: bool) -> bool:
        asked.append(reading)
        return False

    class Changed(Clash):
        """Another version of the question, so that no stored answer fits."""

        def signature(self, task: Task, output: type[BaseModel]) -> str:
            own = super().signature(task, output)
            return own + "new" if task == "compare" else own

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("deepontology.build.work.FREE_TOKENS", 0)
        llm = Changed(state)
        done = run(travel, state, llm, approve=refuse)
    assert asked == [False] and not llm.calls["compare"]
    assert done.graph.uncompared == 1 and done.graph.nodes


def test_names_without_content_are_left_out(travel: Path, state: State) -> None:
    done = run(travel, state, Travel(state))
    assert [n.name for n in done.graph.nodes] == ["差旅费"]


def test_rules_without_a_claim_are_found() -> None:
    text = (
        "第一条 出差须提前三天申请。第二条 报销单由部门经理审批。"
        "\n办公室位于三楼东侧靠窗位置。\n字号使用 16 号字体并居中排列。"
    )
    quotes, claims = ["出差须提前三天申请"], ["出差须提前 3 天申请"]
    assert uncited(text, quotes, claims, strict=False) == ["第二条 报销单由部门经理审批。"]
    assert len(uncited(text, quotes, claims, strict=True)) == 2


def test_a_table_of_limits_must_be_stated_cell_by_cell() -> None:
    table = "类别\t住宿费\t餐费\n经理级\t220\t50\n其他人员\t180\t35"
    vague = "限额按人员类别分档设定"
    assert len(uncited(table, [table], [vague], strict=True)) == 2
    exact = "经理级住宿费 220 元、餐费 50 元；其他人员住宿费 180 元、餐费 35 元"
    assert not uncited(table, [table], [vague, exact], strict=True)


@pytest.mark.parametrize(
    ("kind", "issuers", "compared"),
    [
        ("contract", ("甲公司", "乙公司"), False),  # Two deals differ as a matter of course.
        ("reference", ("甲公司", "乙公司"), False),
        ("reference", ("甲公司", "甲公司"), True),
        ("internal", ("行政部", "财务部"), True),
    ],
)
def test_only_documents_that_bind_the_same_reader_are_compared(
    travel: Path, state: State, kind: str, issuers: tuple[str, str], compared: bool
) -> None:
    class Kinds(Travel):
        def _origin(self, text: str, material: Any) -> dict[str, Any]:
            issuer = issuers["海外" in text]
            return {**super()._origin(text, material), "kind": kind, "issuer": issuer}

    llm = Kinds(state)
    run(travel, state, llm)
    assert bool(llm.calls["compare"]) == compared
    # Neither are their statements on one node.
    assert bool(llm.calls["conflict"]) == compared


class Reviewed(Clash):
    """The reviewer finds that each limit binds other people."""

    quotes = ("海外差旅办法", "差旅费管理规定")

    def _review(self, text: str, material: Any) -> dict[str, Any]:
        lines = material["各条说法"].splitlines()
        groups: dict[bool, list[str]] = {True: [], False: []}
        for line in lines:
            groups["出自《海外" in line].append(line[1 : line.index("]")])
        sides = [
            {
                "ids": ids,
                "about": "海外分公司" if abroad else "总部",
                "quote": self.quotes[not abroad],
            }
            for abroad, ids in groups.items()
        ]
        return {"verdict": "apart", "sides": sides, "reason": "适用的人不同"}


def test_a_review_clears_up_what_is_no_contradiction(travel: Path, state: State) -> None:
    llm = Reviewed(state)
    done = run(travel, state, llm)
    assert llm.calls["review"] and not done.graph.disputes
    rules = {n.condition: n for n in named(done.graph, "差旅费").notes if n.type == "rule"}
    assert {"海外分公司", "总部"} <= set(rules)
    assert all(n.status != "disputed" for n in rules.values())
    assert not any(n.type == "caveat" for _, n in done.graph.notes())
    assert "适用的人不同" in done.sections["复核后认为不是矛盾"][0]
    again = Reviewed(state)
    assert run(travel, state, again).graph == done.graph and not again.calls


def test_a_review_without_proof_changes_nothing(travel: Path, state: State) -> None:
    llm = Reviewed(state)
    llm.quotes = ("海外差旅办法", "原文里没有这句话")
    done = run(travel, state, llm)
    assert done.graph.disputes and not done.sections["复核后认为不是矛盾"]
    # The reviewer is told what is wrong and gets two more tries.
    assert llm.calls["review"] == 3 * len(done.graph.disputes)
    assert "原文里没有这句话" in llm.seen["review"][-1]


def test_a_reviewer_can_ask_for_more(travel: Path, state: State) -> None:
    class Curious(Clash):
        def _review(self, text: str, material: Any) -> dict[str, Any]:
            if not material["补充材料"]:
                return {"verdict": "unclear", "needs": [{"kind": "search", "query": "餐费补贴"}]}
            return {"verdict": "unclear", "statement": "两份规定的上限不同，适用谁没有写明。"}

    note = "# 通知\n\n餐费补贴从本月起随工资发放，不再单独报销，请各部门转告员工。\n"
    (travel / "通知.md").write_text(note, encoding="utf-8")
    llm = Curious(state)
    (dispute,) = run(travel, state, llm).graph.disputes
    assert "随工资发放" in llm.seen["review"][-1].split("你要的")[1]
    assert dispute.kind == "unclear" and dispute.text == "两份规定的上限不同，适用谁没有写明。"


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("经理级（policy/official）", "经理级"),
        ("来源：合作/partner_9.md（template/unknown）", ""),
        ("适用于新加坡市场（来源文件为 新加坡.md，另引用越南文件）", "适用于新加坡市场"),
        ("金额超过 5 万元（含）", "金额超过 5 万元（含）"),
    ],
)
def test_a_condition_does_not_name_files(text: str, kept: str) -> None:
    assert _condition(text) == kept
