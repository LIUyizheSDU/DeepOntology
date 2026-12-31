"""Read-only map optimizations must preserve rankings and notice edits between requests."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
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


def test_fts_cache_is_bounded_and_returns_in_order(
    map_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deepontology import store

    monkeypatch.setattr(store, "FTS_CACHE", 2)
    with closing(Map(map_path)) as m:
        sql: list[str] = []
        m.db.set_trace_callback(sql.append)
        query = '"采购"'
        rows = m.fts(query, 3, ["segment"])
        assert len(rows) == 3
        expected = rows.copy()
        rows.clear()
        assert m.fts(query, 1, ("segment",)) == expected[:1]
        assert m.fts(query, 3, ("segment",)) == expected
        assert m.fts(query, 3, ("file",))[0][2] == "file"
        assert m.fts(query, 1, ("segment",)) == expected[:1]
        assert sum("ORDER BY bm25" in s for s in sql) == 4
        for _ in range(2):
            assert m.fts(query, 500)
        assert sum("ORDER BY bm25" in s for s in sql) == 6


def test_cached_fts_refreshes_after_commit(m: Map, map_path: Path) -> None:
    import sqlite3

    q = '"newterm123"'
    assert not m.fts(q, 3, ("file",))
    with sqlite3.connect(map_path) as writer:
        writer.execute(
            "INSERT INTO fts(unit,target,field,detail,name) VALUES ('u','t','file','','newterm123')"
        )
    writer.close()
    assert m.fts(q, 3, ("file",)) == [("u", "t", "file", "")]


def test_ranking_uses_only_indexed_text(m: Map) -> None:
    from deepontology.search import rank_notes

    sql: list[str] = []
    m.db.set_trace_callback(sql.append)
    assert rank_notes(m, "采购申请")
    assert not any("FROM sources WHERE path" in s for s in sql)


def test_render_reuses_search_terms(m: Map, monkeypatch: pytest.MonkeyPatch) -> None:
    from deepontology.search import search
    from deepontology.views import render_search

    result = search(m, "采购申请")

    def no_tokenization(text: str) -> list[str]:
        raise AssertionError("render tokenized the query again")

    monkeypatch.setattr(m.tokenizer, "query_terms", no_tokenization)
    assert "采购" in render_search(m, result)
