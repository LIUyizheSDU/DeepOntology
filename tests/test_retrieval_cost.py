"""Read-only map optimizations must preserve rankings and notice edits between requests."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from deepontology.store import BM25_WEIGHTS, Map
from deepontology.views import _absent, overview, run_search


def test_name_rows_reused(m: Map) -> None:
    sql: list[str] = []
    m.db.set_trace_callback(sql.append)
    first = m.name_rows()
    assert first and m.name_rows() == first
    assert sum("FROM names" in s for s in sql) == 1


def test_absence_needs_no_ranking(m: Map) -> None:
    sql: list[str] = []
    m.db.set_trace_callback(sql.append)
    assert _absent(m, ["采购", "不存在的术语", "总经理"]) == ["不存在的术语"]
    assert not any("bm25(" in s.lower() for s in sql)


@pytest.mark.parametrize("tool", [run_search, overview])
def test_one_check_per_file_per_call(m: Map, tool: Callable[[Map, str], str]) -> None:
    sql: list[str] = []
    m.db.set_trace_callback(sql.append)
    for _ in range(2):
        sql.clear()
        tool(m, "采购申请 总经理审批")
        checks = [s for s in sql if "FROM sources WHERE path" in s]
        assert checks and len(checks) == len(set(checks))


def test_checks_are_isolated(m: Map, workspace: Path) -> None:
    path = "制度/采购管理办法.md"
    file = workspace / path
    original = file.read_bytes()
    with m.check_sources():
        assert not m.source_stale(path)
        file.write_text("changed", encoding="utf-8")
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(m.source_stale, path).result()
        assert not m.source_stale(path)
    assert m.source_stale(path)
    file.write_bytes(original)
    with pytest.raises(RuntimeError), m.check_sources():
        assert not m.source_stale(path)
        file.unlink()
        raise RuntimeError
    assert m.source_stale(path)


def test_fts_range_preserves_order(m: Map) -> None:
    weights = ", ".join(map(str, BM25_WEIGHTS))
    sql: list[str] = []
    m.db.set_trace_callback(sql.append)
    for field in ("note", "segment", "file", "folder", "missing"):
        expr = '"采购" OR "审批"'
        expected = list(
            m.db.execute(
                "SELECT unit,target,field,detail FROM fts WHERE fts MATCH ? AND field=? "
                f"ORDER BY bm25(fts,{weights}),unit LIMIT 5",
                (expr, field),
            )
        )
        assert m.fts(expr, 5, (field,)) == expected
    assert any("rowid BETWEEN" in s for s in sql)
