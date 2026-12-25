"""Ranking channels, folding and the optional vector channel."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from deepontology_v2.model import Graph
from deepontology_v2.search import Hit, search, search_files, search_folders
from deepontology_v2.store import Map, compile_graph
from deepontology_v2.text import is_local_name
from deepontology_v2.views import Session, overview, render_search, run_search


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
    from deepontology_v2.embed import VectorIndex, build_vectors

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
    from deepontology_v2.embed import VectorIndex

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
    assert "几乎相同" in second and "50000" not in second.split("原文")[0]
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
