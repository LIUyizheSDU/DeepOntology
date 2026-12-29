"""Overview, node, edge, domain and read views."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from deepontology.disputes import reading
from deepontology.model import Dispute, Graph, Note
from deepontology.search import search_folders
from deepontology.store import Map, compile_graph
from deepontology.text import estimate_tokens
from deepontology.views import (
    _source_tag,
    _version_notes,
    conflict_rows,
    get_view,
    overview,
    read_view,
    run_search,
    unit_of,
)


def test_unconfirmed_versions_are_not_called_outdated(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    for source in graph_data["sources"]:
        source.pop("authoritative", None)
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "u.sqlite")
    opened = Map(tmp_path / "u.sqlite")
    try:
        text = get_view(opened, "n_approval") + read_view(opened, "s_policy_approval")
        assert "现行版未确认" in text and "非权威版本" not in text
    finally:
        opened.close()


def test_overview_lists_domains_caveats_and_unparsed(m: Map) -> None:
    text = overview(m)
    for expected in ("[D_procure] 采购管理", "[D_org] 组织（共享）", "## 跨域关系", "## 注意事项"):
        assert expected in text
    assert "未解析：会议/周会录音_0312.m4a（音频尚未转写）" in text
    assert estimate_tokens(text) <= 2600


def test_overview_with_task_points_to_files_and_nodes(m: Map) -> None:
    text = overview(m, "统计研发部 2024 年设备采购的预算执行率")
    files, nodes = text.split("## 相关节点")
    assert "## 相关文件夹" in files
    assert any(path.rsplit("/", 1)[-1] in files for path in m.node_files["n_budget_execution"])
    assert "预算执行率（n_budget_execution）" in nodes
    assert "业务域" not in text
    assert estimate_tokens(text) <= 1600


def test_task_overview_warns_about_the_listed_files_only(m: Map) -> None:
    text = overview(m, "统计研发部 2024 年设备采购的预算执行率")
    listed, rest = text.split("## 使用时注意")
    warned = re.findall(r"（([^（）]+)）$", rest.split("\n## ")[0], re.M)
    assert warned and all(name in listed for name in warned)


def test_copies_are_not_called_versions(m: Map) -> None:
    first, second = list(m.sources.values())[:2]
    for s in (first, second):
        s.version_group = "cg_0123456789"
    m.versions["cg_0123456789"] = [first, second]
    note = _version_notes(m, [first.path])
    assert note == [f"正文几乎相同，只有标题或编号不同，看一份即可：{first.path}、{second.path}"]
    assert "另有正文相同的文件" in _source_tag(m, first)


def test_several_nodes_in_one_call(m: Map) -> None:
    text = get_view(m, "n_purchase_request, n_approval，n_missing")
    assert text.count("｜业务域：") == 2
    assert "未找到 ID「n_missing」" in text
    many = get_view(m, ",".join(m.nodes))
    assert estimate_tokens(many) <= 7000
    if len(m.nodes) > 6:
        assert "一次最多查看 6 项" in many


def test_overview_respects_budget(m: Map) -> None:
    text = overview(m, budget=120)
    assert "篇幅所限省略" in text
    assert estimate_tokens(text) <= 160


def test_node_view_sections(m: Map) -> None:
    text = get_view(m, "n_purchase_request")
    for heading in (
        "## 属性",
        "## 数据",
        "## 规则（2）",
        "## 注意（2）",
        "## 关系（4）",
        "## 相关文件",
    ):
        assert heading in text
    assert "- 金额（列 金额(元)，元）" in text
    assert "← 采购审批（n_approval） 审批 本节点" in text
    assert "原文" not in text.split("## 相关文件")[1]


def test_node_view_with_text_includes_sources(m: Map) -> None:
    text = get_view(m, "n_approval", with_text=True)
    assert "## 原文" in text
    assert "单笔金额超过 50000 元，由总经理审批" in text
    assert "非权威版本" in text


def test_edge_domain_note_and_segment_views(m: Map) -> None:
    edge = get_view(m, "e_request_budget")
    assert "关联方式：采购申请.申请部门 = 预算科目.部门" in edge
    assert "数量关系：N:1" in edge
    domain = get_view(m, "D_budget")
    assert "预算执行率（n_budget_execution）" in domain and "与其他业务域的关系" in domain
    note = get_view(m, "r_tier_high")
    assert "采购审批（n_approval）" in note
    assert 'read("s_requests")' in get_view(m, "s_requests")


def test_unknown_id_suggests_search(m: Map) -> None:
    text = get_view(m, "审批")
    assert text.startswith("未找到 ID「审批」") and "可能是" in text


def test_read_returns_bounded_segment(m: Map) -> None:
    text = read_view(m, "s_policy_approval")
    assert "文件：制度/采购管理办法.md（制度·权威版本）" in text
    assert "紧急维修类采购" in text and "## 四、验收与付款" not in text
    assert "上一段：s_policy_request" in text and "上级：s_policy" in text
    assert "引用本段：采购审批（n_approval）" in text


def test_read_pages_long_segments(m: Map) -> None:
    first = read_view(m, "s_policy", page=1, page_tokens=60)
    assert "第 1/" in first and 'read("s_policy", page=2)' in first
    assert "不存在" in read_view(m, "s_policy", page=99, page_tokens=60)


def test_read_rejects_other_ids(m: Map) -> None:
    assert "不是段落 ID" in read_view(m, "n_approval")
    assert "未找到段落" in read_view(m, "s_nothing")


def test_read_flags_files_changed_after_compile(map_path: Path, workspace: Path) -> None:
    path = workspace / "会议" / "周会纪要_0312.txt"
    path.write_text(path.read_text(encoding="utf-8") + "4. 新增事项\n", encoding="utf-8")
    m = Map(map_path)
    try:
        assert "文件在建图后已修改" in read_view(m, "s_minutes")
    finally:
        m.close()


def test_a_series_without_a_simple_pattern_is_one_line(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    paths = [f"看板/{x}看板.csv" for x in ("1月", "2月", "Q1", "Q2")]
    graph_data["sources"] += [{"path": p, "series": "sg_1"} for p in paths]
    node = next(n for n in graph_data["nodes"] if n["id"] == "n_approval")
    node.setdefault("files", []).extend({"path": p, "role": "data"} for p in paths)
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "s.sqlite")
    opened = Map(tmp_path / "s.sqlite")
    try:
        lines = [x for x in get_view(opened, "n_approval").splitlines() if "看板" in x]
        assert len(lines) == 1 and "（4 份）" in lines[0]
        assert all(p.split("/")[1] in lines[0] for p in paths)
        assert opened.file_nodes[paths[3]] == ["n_approval"]
    finally:
        opened.close()


def test_domain_names_files_that_no_node_mentions(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    graph_data["sources"].append(
        {"path": "散件/通讯录.txt", "domain": "D_org", "summary": "各部门值班联系人"}
    )
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "d.sqlite")
    opened = Map(tmp_path / "d.sqlite")
    try:
        text = get_view(opened, "D_org")
        assert "没有节点提到的文件" in text and "散件/通讯录.txt — 各部门值班联系人" in text
    finally:
        opened.close()


def test_several_nodes_share_the_room_for_sources(m: Map) -> None:
    text = get_view(m, "n_purchase_request,n_approval", with_text=True)
    assert text.count("## 原文") == 2 and estimate_tokens(text) <= 9500


def test_statements_that_bind_the_reader_come_first(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    def view(applies: str) -> tuple[float, str]:
        for source in graph_data["sources"]:
            source["applies"] = applies
        compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "x.sqlite")
        opened = Map(tmp_path / "x.sqlite")
        try:
            return opened.importance["n_approval"], get_view(opened, "n_approval")
        finally:
            opened.close()

    outside, own = view("参考资料"), view("内部制度；适用：全公司")
    assert outside[0] < own[0]
    assert "（参考资料）" in outside[1] and "（参考资料）" not in own[1]


def test_a_long_node_answers_the_question_first(m: Map) -> None:
    node = m.nodes["n_approval"]
    base = next(x for x in node.notes if x.type == "rule")
    for i in range(80):
        text = f"第 {i} 类物资的登记方式由仓库自行安排，并在月底之前统一整理归档备查"
        node.notes.append(base.model_copy(update={"id": f"r_x{i}", "text": text}))
    node.notes.append(base.model_copy(update={"id": "r_y", "text": "境外供应商付款要附汇率证明"}))
    plain = get_view(m, "n_approval")
    assert "没有列出" in plain and estimate_tokens(plain) <= 1700
    assert "汇率证明" in get_view(m, "n_approval", about="境外付款需要什么汇率材料")


def test_a_big_series_says_how_its_names_vary_and_whose_summary_it_shows(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    paths = [f"销售/2024{i:02}_销售数据.csv" for i in range(1, 13)]
    graph_data["sources"] += [{"path": p, "series": "sg_1", "role": "data"} for p in paths]
    graph_data["sources"][-12]["summary"] = "2024 年 1 月华东区的销售明细"
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "s.sqlite")
    opened = Map(tmp_path / "s.sqlite")
    try:
        text = overview(opened, "汇总全年销售数据，画出 202412 的销售趋势")
        line = next(x for x in text.splitlines() if "销售数据.csv" in x)
        assert "202401_销售数据.csv … 202412_销售数据.csv 共 12 份" in line
        assert "以 202401_销售数据.csv 为例：2024 年 1 月华东区" in line
    finally:
        opened.close()


def test_unchecked_caveats_are_marked(m: Map) -> None:
    text = overview(m, "统计研发部 2024 年设备采购的预算执行率")
    lines = text.split("## 使用时注意")[1].split("##")[0].strip().splitlines()
    for line in lines:
        note = next(x for _, x in m.graph.notes() if x.text[:30] in line)
        assert ("[待确认]" in line) == (note.status == "proposed")


def test_a_contradiction_shows_the_passage_about_it_first(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    graph = Graph.model_validate(graph_data)
    note = next(n for _, n in graph.notes() if n.evidence and n.evidence[0].quote)
    other = next(n for _, n in graph.notes() if n is not note)
    # The passage in question comes last in the note.
    about = note.evidence[0].quote
    first = note.evidence[0].model_copy(update={"quote": "办法"})
    note.evidence = [first, note.evidence[0]]
    graph.disputes = [Dispute(id="x_1", text=about, sides=[[note.id], [other.id]])]
    compile_graph(graph, workspace, tmp_path / "d.sqlite")
    opened = Map(tmp_path / "d.sqlite")
    try:
        (row,) = conflict_rows(opened)
    finally:
        opened.close()
    assert [q["quote"] for q in row["sides"][0]["notes"][0]["quotes"]] == [about, "办法"]


def _opposed(
    graph_data: dict[str, Any], workspace: Path, path: Path, kind: Any, *applies: str
) -> tuple[Map, Note, Note]:
    """Compile a map in which statements of two files contradict each other."""
    graph = Graph.model_validate(graph_data)
    place = {s.id: s.source for s in graph.segments}
    notes = [n for _, n in graph.notes() if n.type != "caveat" and n.evidence]
    one = notes[0]
    other = next(n for n in notes if place[n.evidence[0].segment] != place[one.evidence[0].segment])
    for note, text in zip((one, other), applies, strict=True):
        note.evidence = note.evidence[:1]
        note.status = "disputed"
        source = next(s for s in graph.sources if s.path == place[note.evidence[0].segment])
        source.applies = text
    owner = next(n for n in graph.nodes if one in n.notes)
    owner.notes.append(Note(id="c_x", type="caveat", text="两份文件的规定不同"))
    graph.disputes = [
        Dispute(
            id="x_1",
            topic="限额",
            kind=kind,
            text="两份文件的规定不同",
            sides=[[one.id], [other.id]],
        )
    ]
    compile_graph(graph, workspace, path)
    return Map(path), one, other


@pytest.mark.parametrize(
    ("kind", "left", "right", "side", "why"),
    [
        ("conflict", "内部制度", "参考资料", 0, "参考资料"),
        ("conflict", "模板", "内部制度", 1, "参考资料"),
        (
            "conflict",
            "内部制度；时间：2024-01-01 起",
            "内部制度；时间：2025年3月1日起",
            1,
            "2025-03-01",
        ),
        (
            "conflict",
            "内部制度；时间：In force since 1 March 2025",
            "会议纪要；时间：2024-05",
            0,
            "2025-03-01",
        ),
        ("conflict", "内部制度；时间：2024-01-01", "内部制度；时间：2999-01-01", None, "没有写明"),
        (
            "conflict",
            "内部制度；发布：甲；时间：2024-01",
            "内部制度；发布：乙；时间：2025-01",
            None,
            "没有写明",
        ),
        (
            "conflict",
            "合同或协议；时间：2024-01-01",
            "合同或协议；时间：2025-01-01",
            None,
            "没有写明",
        ),
        ("conflict", "外部法规或政府文件", "模板", None, "没有写明"),
        ("conflict", "内部制度", "适用：运营部", 0, "内部制度"),
        ("unclear", "内部制度", "参考资料", None, "适用情形"),
    ],
)
def test_an_open_contradiction_has_a_default_where_the_files_give_one(
    graph_data: dict[str, Any],
    workspace: Path,
    tmp_path: Path,
    kind: str,
    left: str,
    right: str,
    side: int | None,
    why: str,
) -> None:
    opened, *_ = _opposed(graph_data, workspace, tmp_path / "d.sqlite", kind, left, right)
    try:
        found = reading(opened, opened.graph.disputes[0])
        (row,) = conflict_rows(opened)
    finally:
        opened.close()
    assert found.side == side == row["default"]
    assert why in found.why and row["why"] == found.why


def test_agents_get_every_side_and_the_one_to_work_with(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    opened, one, other = _opposed(
        graph_data, workspace, tmp_path / "d.sqlite", "conflict", "内部制度", "参考资料"
    )
    try:
        owner = opened.notes[one.id][0]
        for text in (
            get_view(opened, owner),
            get_view(opened, one.id),
            get_view(opened, other.id),
            get_view(opened, "x_1"),
            run_search(opened, one.text),
            run_search(opened, other.text),
        ):
            assert one.text[:20] in text and other.text[:20] in text
            assert "暂按" in text and "先问用户" in text
        # The caveat only repeats the contradiction, so its sides stand in its place.
        assert "两份文件的规定不同" not in get_view(opened, owner)
        assert "暂按本条" in get_view(opened, one.id)
        assert "暂按本条" not in get_view(opened, other.id)
    finally:
        opened.close()


def test_a_unit_is_not_said_twice() -> None:
    def note(value: str, unit: str) -> Note:
        return Note(id="r_1", type="rule", text="x", value=value, unit=unit)

    assert unit_of(note("30", "天")) == "天"
    assert unit_of(note("Operations director, 2 working days", "working days")) == ""
    assert unit_of(note("10 个工作日内提交；超过 30 天不再受理", "工作日；天")) == ""


def test_task_overview_names_the_parts_of_the_main_files(m: Map) -> None:
    text = overview(m, "统计研发部 2024 年设备采购的预算执行率")
    parts = text.split("## 主要文件的内容")[1].split("\n## ")[0]
    assert "申请编号、申请部门" in parts, "the columns of a table"
    assert text.rstrip().endswith("核对。"), "the advice at the end is never cut off"


def test_a_series_counts_once_in_the_size_of_its_folder(tmp_path: Path) -> None:
    sources = [{"path": f"计划/plan_{n}.md", "series": "sg_1"} for n in range(80)]
    sources += [{"path": f"杂项/{n}.md"} for n in range(80)]
    data = {"workspace": {"name": "x"}, "sources": sources}
    out = tmp_path / "many.sqlite"
    compile_graph(Graph.model_validate(data), None, out)
    opened = Map(out)
    try:
        found = search_folders(opened, "整理计划和杂项两个文件夹", [])
        assert [f.path for f in found] == ["计划"]
    finally:
        opened.close()
