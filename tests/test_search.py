"""Ranking channels, folding and the optional vector channel."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from deepontology.model import EvidenceRef, Graph
from deepontology.search import Hit, search, search_files, search_folders
from deepontology.store import Map, compile_graph, source_line
from deepontology.text import is_local_name
from deepontology.views import Session, _note_line, overview, render_search, run_search


def _targets(m: Map, query: str) -> list[str]:
    return [h.target for h in search(m, query).hits]


def test_alias_hit_comes_first(m: Map) -> None:
    result = search(m, "请购单要填哪些内容")
    assert result.hits[0].target == "n_purchase_request"
    assert result.hits[0].tier == 0
    assert "别名「请购单」" in result.hits[0].reasons


def test_rule_text_credits_its_owner(m: Map) -> None:
    hit = search(m, "总经理审批").hits[0]
    assert hit.target == "n_approval"
    assert any(r.startswith("规则「") for r in hit.reasons)


def test_column_name_is_matched_exactly(m: Map) -> None:
    hit = search(m, "金额(元)").hits[0]
    assert hit.target == "n_purchase_request"
    assert "数据列「金额(元)」" in hit.reasons


def test_segment_text_reaches_the_citing_node(m: Map) -> None:
    assert _targets(m, "PR-2024-004")[0] == "n_purchase_request"


def test_parent_segment_is_folded_when_children_are_shown(m: Map) -> None:
    targets = _targets(m, "审批权限 金额")
    assert "n_approval" in targets
    assert "s_policy" not in targets


def test_results_are_capped_and_deterministic(m: Map) -> None:
    first = render_search(m, search(m, "采购申请 预算 审批"))
    second = render_search(m, search(m, "采购申请 预算 审批"))
    assert first == second
    hits = search(m, "采购申请 预算 审批").hits
    assert 3 <= len(hits) <= 10
    assert sum(h.kind == "edge" for h in hits) <= 4


def test_repeated_matches_in_one_channel_are_capped() -> None:
    many = Hit("a", "node", ranks={"fts": [3, 4, 5, 6, 7, 8, 9, 10]})
    strong = Hit("b", "node", ranks={"fts": [1], "vector": [0]})
    assert strong.fuse() > many.fuse()
    assert many.fuse() == Hit("c", "node", ranks={"fts": [3, 4, 5]}).fuse()


def test_no_hits_explains_next_step(m: Map) -> None:
    result = search(m, "量子计算")
    assert result.hits == []
    text = render_search(m, result)
    assert "没有找到" in text and "1 份文件未解析" in text


def test_search_reports_version_groups(m: Map) -> None:
    text = run_search(m, "审批阈值")
    assert "权威版本是 制度/采购管理办法.md" in text


class FakeEmbedder:
    """Deterministic character-bigram embedder for offline tests."""

    key = "fake"
    dim = 64

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def query(self, text: str) -> list[float]:
        return self._vector(text)

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        chars = [c for c in text if not c.isspace()]
        for a, b in zip(chars, chars[1:], strict=False):
            vec[hashlib.md5((a + b).encode()).digest()[0] % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


def test_vector_channel_with_fake_embedder(map_path: Path, tmp_path: Path) -> None:
    pytest.importorskip("sqlite_vec")
    from deepontology.embed import VectorIndex, build_vectors

    fake = FakeEmbedder()
    count = build_vectors(map_path, fake, cache=tmp_path / "emb.sqlite")
    assert count > 20
    again = build_vectors(map_path, fake, cache=tmp_path / "emb.sqlite")
    assert again == count
    m = Map(map_path)
    try:
        index = VectorIndex(m, fake)
        assert index.status == "ready"
        result = search(m, "部门负责人审批的额度", vector=index)
        assert result.semantic == "已启用"
        assert any("语义相近" in r for h in result.hits for r in h.reasons)
        mismatch = VectorIndex(m, type("Other", (FakeEmbedder,), {"key": "other"})())
        assert mismatch.status == "off" and "不一致" in mismatch.reason
    finally:
        m.close()


def test_map_without_vectors_reports_semantic_off(m: Map) -> None:
    pytest.importorskip("sqlite_vec")
    from deepontology.embed import VectorIndex

    index = VectorIndex(m)
    assert index.status == "off"
    assert search(m, "审批", vector=index).semantic.startswith("未启用")


def test_search_states_the_rule_that_answers(m: Map) -> None:
    text = render_search(m, search(m, "采购审批 总经理"))
    # In full and with its source, so that no second call is needed.
    assert "规则：" in text and "来源 " in text
    assert "50000" in text


def test_files_named_by_the_task_come_first(m: Map) -> None:
    for path in m.sources:
        stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if len(stem) >= 4:
            assert search_files(m, f"请核对{stem}的内容")[0].best == path


def test_a_file_series_is_one_entry(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    twins = [s for s in graph_data["sources"] if s.get("parsed", True)][:2]
    for source in twins:
        source["series"] = "G_1"
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "s.sqlite")
    opened = Map(tmp_path / "s.sqlite")
    try:
        query = " ".join(s["path"] for s in twins)
        hits = [h for h in search_files(opened, query) if len(h.paths) == 2]
        assert len(hits) == 1 and hits[0].paths == sorted(s["path"] for s in twins)
        assert all(s["path"].rsplit("/", 1)[-1] in overview(opened, query) for s in twins[:1])
    finally:
        opened.close()


def test_search_names_full_paths(m: Map) -> None:
    assert "\n- 制度/" in run_search(m, "总经理审批").split("文件：")[-1]


def test_names_of_one_document_only_are_not_searched(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    for name in ("本公司", "公司", "甲方", "附件 1", "附表3", "本办法"):
        assert is_local_name(name)
    for name in ("公司章程", "本金", "甲方代表", "项目部", "请购单"):
        assert not is_local_name(name)
    graph_data["nodes"][0]["aliases"] = ["本公司", "独特别名"]
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "a.sqlite")
    opened = Map(tmp_path / "a.sqlite")
    reasons = [r for h in search(opened, "本公司的情况").hits for r in h.reasons]
    assert not any("别名" in r for r in reasons)
    assert "别名「独特别名」" in search(opened, "独特别名").hits[0].reasons


def test_a_conversation_does_not_see_a_statement_twice(m: Map) -> None:
    session = Session()
    first = run_search(m, "采购审批 总经理", session=session)
    assert "50000" in first
    second = run_search(m, "总经理 采购审批 金额", session=session)
    assert "几乎相同" in second and "规则：单笔超过 50000 元" not in second
    overview(m, "采购", session=session)  # Starts again, as after a compaction.
    assert "50000" in run_search(m, "采购审批 总经理", session=session)


def test_folders_are_found_by_name_and_content(m: Map) -> None:
    folder = next(f for f, files in m.folders.items() if len(files) >= 2)
    query = f"整理{folder.rsplit('/', 1)[-1]}文件夹里的内容"
    assert search_folders(m, query, search_files(m, query))[0].path == folder
    assert f"### {folder}/" in overview(m, query)


def test_unrelated_questions_are_said_to_have_no_direct_answer(m: Map) -> None:
    assert search(m, "采购审批 金额 总经理").direct
    assert not search(m, "量子 芯片 光刻 审批 温度 真空").direct


def test_the_best_statements_of_the_map_lead(m: Map) -> None:
    result = search(m, "单笔超过 50000 元由谁审批")
    assert "r_tier_high" in result.leads and len(result.leads) <= 3
    text = render_search(m, result)
    head = text.split("\n1. ")[0]
    assert "最相关的条目：" in head and "由总经理审批" in head and "n_approval" in head
    assert text.count("由总经理审批") == 1  # The node below does not repeat it.


def test_known_statements_make_room_for_new_ones(m: Map) -> None:
    session = Session()
    query = "采购审批 金额"
    seen: list[str] = []
    for _ in range(2):
        run_search(m, query, session=session)
        seen.append(",".join(sorted(session.notes)))
    assert seen[0] != seen[1]  # What was shown took no places in the second answer.
    assert "前面已给出、与此仍相关" in run_search(m, query, session=session)


def test_a_question_without_an_answer_gets_no_leads(m: Map) -> None:
    assert search(m, "员工宠物托管补贴").leads == []
    assert "最相关的条目" not in run_search(m, "员工宠物托管补贴")


def test_a_passage_is_left_out_only_if_a_leading_statement_cites_it(m: Map) -> None:
    result = search(m, "单笔超过 50000 元由谁审批")
    passages = {h.target for h in result.hits if h.kind == "segment"}
    cited = {r.segment for i in result.leads for r in m.notes[i][1].evidence}
    assert not passages & cited


def test_outside_and_replaced_sources_do_not_lead(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    node = next(n for n in graph_data["nodes"] if n["id"] == "n_approval")
    text = "单笔超过 50000 元的采购须经公司总经理书面审批同意"
    for key, name, applies in (
        ("other", "甲校采购办法", "参考资料；发布：甲大学；适用：甲大学各院系"),
        ("own", "本司采购办法", "内部制度；适用：全体员工；时间：2024 年起"),
    ):
        path = f"参考/{name}.md"
        (workspace / "参考").mkdir(exist_ok=True)
        (workspace / path).write_text(f"# {name}\n\n{text}（{name}）\n", encoding="utf-8")
        ident = f"s_{key}"
        graph_data["sources"].append(
            {"path": path, "role": "policy", "parsed": True, "applies": applies, "title": name}
        )
        graph_data["segments"].append({"id": ident, "source": path, "locator": "lines:1-3"})
        note: dict[str, Any] = {"id": f"r_{key}", "type": "rule", "text": f"{text}（{name}）"}
        cite = {"segment": ident, "role": "rule", "quote": text}
        note |= {"status": "verified", "evidence": [cite]}
        node["notes"].append(note)
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "o.sqlite")
    opened = Map(tmp_path / "o.sqlite")
    try:
        text = run_search(opened, "单笔超过 50000 元的采购由谁审批")
        lines = text.splitlines()
        own = next(i for i, x in enumerate(lines) if "（本司采购办法）" in x)
        other = next(i for i, x in enumerate(lines) if "（甲校采购办法）" in x)
        assert own < other
        # Whom a source binds, and since when, stands beside the statement.
        assert "适用：全体员工，2024 年起" in lines[own]
        assert "参考资料，甲大学，适用：甲大学各院系" in lines[other]
    finally:
        opened.close()


def test_the_source_shown_is_the_one_that_counts(m: Map) -> None:
    owner, note = m.notes["r_tier_high"]
    outside = "s_policy_2022_approval"
    m.binding[m.segments[outside].source] = 0.1
    note = note.model_copy(
        update={"evidence": [EvidenceRef(segment=outside), *note.evidence], "id": "r_two"}
    )
    m.notes["r_two"] = (owner, note)
    assert "s_policy_approval" in _note_line(m, note)


def test_a_statement_is_found_by_the_row_it_was_taken_from(
    graph_data: dict[str, Any], tmp_path: Path
) -> None:
    text = "| 等级 | 情形 | 时限 |\n| B 级 | 单个门店无法收银 | 6小时内修复 |"
    graph_data["segments"].append(
        {
            "id": "s_faults",
            "source": graph_data["sources"][0]["path"],
            "title": "时限",
            "text": text,
        }
    )
    graph_data["nodes"][0].setdefault("notes", []).append(
        {
            "id": "r_fault",
            "type": "rule",
            "text": "B 级设备故障的修复时限为6小时。",
            "evidence": [{"segment": "s_faults", "quote": "6小时内修复"}],
        }
    )
    path = tmp_path / "rows.sqlite"
    compile_graph(Graph.model_validate(graph_data), None, path)
    with closing(Map(path)) as m:
        result = search(m, "门店无法收银多久修复")
        assert result.leads[:1] == ["r_fault"]
        assert "原文：B 级 | 单个门店无法收银 | 6小时内修复" in render_search(m, result)
        # The question may also use only the words of the statement.
        assert "原文：" not in render_search(m, search(m, "B 级设备故障修复时限"))


def test_source_line_stays_short_and_adds_something() -> None:
    assert source_line("甲\n乙 | 丙\n丁", "丙") == "乙 | 丙"
    assert source_line("甲\n丙\n丁", "丙") == ""
    assert source_line("甲", "没有的话") == ""
    assert len(source_line("长" * 900 + "结论" + "长" * 900, "结论")) <= 240


def test_what_another_file_says_on_the_same_subject_comes_along(
    graph_data: dict[str, Any], tmp_path: Path
) -> None:
    """A meeting changes a deadline in words that the question does not share."""
    files = [s["path"] for s in graph_data["sources"] if not s.get("version_group")][:2]
    said = {
        "r_policy": "临时补单：应在 5 个工作日内补齐手续。",
        "r_meeting": "临时补单：自七月起期限缩短为 3 日。",
        "r_other": "样品寄送：自七月起由仓库负责。",
    }
    for (ident, text), file in zip(said.items(), [*files, files[1]], strict=True):
        graph_data["segments"].append({"id": f"s_{ident}", "source": file, "text": text})
        graph_data["nodes"][0].setdefault("notes", []).append(
            {
                "id": ident,
                "type": "rule",
                "text": text,
                "evidence": [{"segment": f"s_{ident}", "quote": text[:4]}],
            }
        )
    path = tmp_path / "later.sqlite"
    compile_graph(Graph.model_validate(graph_data), None, path)
    with closing(Map(path)) as m:
        leads = search(m, "补齐手续要在几个工作日内").leads
        assert leads[0] == "r_policy" and "r_meeting" in leads and "r_other" not in leads


def test_cached_candidates_are_isolated(map_path: Path, tmp_path: Path) -> None:
    pytest.importorskip("sqlite_vec")
    from deepontology.embed import VectorIndex, build_vectors

    fake = FakeEmbedder()
    build_vectors(map_path, fake, cache=tmp_path / "vectors.sqlite")
    with closing(Map(map_path)) as m:
        sql: list[str] = []
        m.db.set_trace_callback(sql.append)
        index = VectorIndex(m, fake)
        q = "采购审批"
        original = index.search(q, 4, ["file"])
        assert len(original) == 4
        original.clear()
        assert len(index.search(q, 4, ("file",))) == 4
        assert len(index.search(q, 2, ("file",))) == 2
        assert index.search(q, 4, ("note",))[0][2] == "note"
        assert index.search("预算", 4, ("file",))
        assert index.search(q, 4, ("missing",)) == []
        assert index.search(q, 4, ("missing",)) == []
        assert VectorIndex(m, fake).search(q, 4, ("file",))
        assert sum("FROM vec v " in s for s in sql) == 6


def test_vector_cache_lru(map_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("sqlite_vec")
    from deepontology import embed

    monkeypatch.setattr(embed, "RESULT_CACHE", 2, raising=False)
    fake = FakeEmbedder()
    embed.build_vectors(map_path, fake, cache=tmp_path / "vectors.sqlite")
    with closing(Map(map_path)) as m:
        sql: list[str] = []
        m.db.set_trace_callback(sql.append)
        index = embed.VectorIndex(m, fake)
        for q in ("采购审批", "预算管理", "采购审批", "会议纪要", "预算管理"):
            assert index.search(q)
        assert sum("FROM vec v " in s for s in sql) == 4
        for _ in range(2):
            assert index.search("大结果集", 100)
        assert sum("FROM vec v " in s for s in sql) == 6


def test_vector_refresh_on_external_commit(map_path: Path, tmp_path: Path) -> None:
    import sqlite3

    pytest.importorskip("sqlite_vec")
    from deepontology.embed import VectorIndex, build_vectors

    fake = FakeEmbedder()
    build_vectors(map_path, fake, cache=tmp_path / "vectors.sqlite")
    with closing(Map(map_path)) as m:
        index = VectorIndex(m, fake)
        assert index.search("采购", 1, ("file",))[0][1] != "updated"
        with closing(sqlite3.connect(map_path)) as writer:
            writer.execute("UPDATE vec_units SET target='updated' WHERE field='file'")
            writer.commit()
        assert index.search("采购", 1, ("file",))[0][1] == "updated"
    with closing(Map(map_path)) as reopened:
        assert VectorIndex(reopened, fake).search("采购", 1, ("file",))[0][1] == "updated"


def test_cached_vectors_do_not_hide_edits(map_path: Path, workspace: Path, tmp_path: Path) -> None:
    pytest.importorskip("sqlite_vec")
    from deepontology.embed import VectorIndex, build_vectors
    from deepontology.views import read_view

    fake = FakeEmbedder()
    build_vectors(map_path, fake, cache=tmp_path / "vectors.sqlite")
    with closing(Map(map_path)) as m:
        index = VectorIndex(m, fake)
        q = "采购申请 已批准 金额"
        sql: list[str] = []
        m.db.set_trace_callback(sql.append)
        run_search(m, q, vector=index)
        assert any("FROM vec v " in s for s in sql)
        (workspace / m.segments["s_minutes"].source).write_text("new", encoding="utf8")
        sql.clear()
        run_search(m, q, vector=index)
        assert not any("FROM vec v " in s for s in sql)
        assert any("FROM sources WHERE path" in s for s in sql)
        assert "文件在建图后已修改" in read_view(m, "s_minutes")
