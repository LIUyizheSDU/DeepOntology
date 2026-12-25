"""Reading workspace files by path and querying their tables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from deepontology_v2.files import file_view, find_file, is_path
from deepontology_v2.mcp_server import create_server
from deepontology_v2.model import Graph
from deepontology_v2.search import search_files, search_folders
from deepontology_v2.store import Map, compile_graph
from deepontology_v2.tabular import TableError, Tables
from deepontology_v2.text import estimate_tokens


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "明细"
    sheet.append(["2024 年推广费用"])
    sheet.append([])
    sheet.append(["月份", "渠道", "金额(元)", "金额(元)", "编号"])
    for i in range(1, 401):
        sheet.append([f"{(i - 1) % 12 + 1}月", "直通车" if i % 2 else "钻展", i, "1,200", "007"])
    other = book.create_sheet("说明")
    other.append(["负责人", "王一"])
    path = tmp_path / "费用.xlsx"
    book.save(path)
    return path


def test_sql_over_a_workbook(ledger: Path) -> None:
    tables = Tables(ledger)
    first = tables.regions[0]
    assert first.columns == ["月份", "渠道", "金额(元)", "金额(元)_2", "编号"]
    assert first.rows == 400 and "推广费用" in first.title
    names, rows, more = tables.query('SELECT 渠道, SUM("金额(元)") 合计 FROM t1 GROUP BY 1')
    assert names == ["渠道", "合计"] and not more
    assert dict(rows) == {"直通车": 40000, "钻展": 40200}
    # Amounts written as text are numbers, codes keep their zeros, rows can be traced.
    assert tables.query('SELECT 行号, "金额(元)_2", 编号 FROM t1 LIMIT 1')[1] == [(4, 1200, "007")]


@pytest.mark.parametrize(
    "sql",
    ["DELETE FROM t1", "ATTACH 'x.db' AS x", "PRAGMA writable_schema=1", "SELECT 1; SELECT 2"],
)
def test_only_reading_is_allowed(ledger: Path, sql: str, tmp_path: Path) -> None:
    with pytest.raises(TableError):
        Tables(ledger).query(sql)
    assert not (tmp_path / "x.db").exists()


def test_endless_queries_are_stopped(ledger: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("deepontology_v2.tabular.SECONDS", 0.2)
    endless = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n) SELECT MAX(i) FROM n"
    with pytest.raises(TableError, match="超过"):
        Tables(ledger).query(endless)


@pytest.fixture
def opened(graph_data: dict[str, Any], workspace: Path, ledger: Path, tmp_path: Path) -> Any:
    (workspace / "推广").mkdir()
    (workspace / "推广" / "费用.xlsx").write_bytes(ledger.read_bytes())
    graph_data["sources"].append({"path": "推广/费用.xlsx", "role": "data", "parsed": True})
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "f.sqlite")
    m = Map(tmp_path / "f.sqlite", workspace)
    yield m
    m.close()


def test_a_big_table_is_outlined_then_queried(opened: Map) -> None:
    text = file_view(opened, "推广/费用.xlsx")
    assert "t1：工作表「明细」" in text and "400 行数据" in text and "sql=" in text
    assert estimate_tokens(text) < 600
    answer = file_view(opened, "推广/费用.xlsx", sql="SELECT COUNT(*) AS 行数 FROM t1")
    assert "| 400 |" in answer
    rows = file_view(opened, "推广/费用.xlsx", sheet="明细", page=2)
    assert "第 2/" in rows and " | 直通车 | " in rows
    assert "没有工作表" in file_view(opened, "推广/费用.xlsx", sheet="没有")
    assert "no such column" in file_view(opened, "推广/费用.xlsx", sql="SELECT 某列 FROM t1")


def test_text_files_and_loose_paths(opened: Map, workspace: Path) -> None:
    text = file_view(opened, "采购管理办法.md")
    assert "# 制度/采购管理办法.md" in text and "50000" in text
    assert text.count("由总经理审批") == 1  # Parent and child passages are not both shown.
    path = str(workspace / "制度" / "采购管理办法.md")
    assert find_file(opened, path)[0] == "制度/采购管理办法.md"
    assert "可能是" in file_view(opened, "制度/采购管理办发.md")
    assert "不能用 sql" in file_view(opened, "采购管理办法.md", sql="SELECT 1")
    assert is_path(opened, "采购管理办法.md") and not is_path(opened, "s_requests")


def test_a_copied_workspace_is_not_stale(opened: Map, workspace: Path) -> None:
    path = workspace / "推广" / "费用.xlsx"
    os.utime(path, (1, 1))
    assert not opened.source_stale("推广/费用.xlsx")
    path.write_bytes(path.read_bytes() + b" ")
    assert opened.source_stale("推广/费用.xlsx")


def test_the_server_finds_a_moved_workspace(
    opened: Map, workspace: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    moved = tmp_path / "moved"
    workspace.rename(moved)
    monkeypatch.chdir(moved)
    server = create_server(tmp_path / "f.sqlite")
    call = server.call_tool("read", {"target": "推广/费用.xlsx", "sql": "SELECT 7 AS x"})
    assert "| 7 |" in str(asyncio.run(call))


def test_folders_named_by_the_task_are_listed(opened: Map) -> None:
    query = "根据推广文件夹里的资料写总结"
    folders = search_folders(opened, query, search_files(opened, query))
    # A single file needs no folder line.
    assert "推广" not in [f.path for f in folders]
    query = "整理制度文件夹里的内容"
    folders = search_folders(opened, query, search_files(opened, query))
    assert folders[0].path == "制度" and len(folders[0].files) >= 2
