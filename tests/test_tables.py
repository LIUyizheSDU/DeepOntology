"""What the program adds to, and takes from, the explanation of tables."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from deepontology.build.assemble import series_spans
from deepontology.build.blocks import Column, Table
from deepontology.build.columns import Family, TableResult, _checked
from deepontology.build.extract import Claim, Found
from deepontology.build.grouping import Group
from deepontology.build.merge import collect
from deepontology.build.schemas import (
    Skeleton,
    TableCaveat,
    TableColumn,
    TableFormula,
    TableMeaning,
)


def _table(low: str = "", high: str = "", kind: str = "date") -> Table:
    columns = [Column(name="日期", type=kind, low=low, high=high), Column(name="金额")]
    return Table(name="t", locator="all", rows=28, columns=columns)


def test_caveats_with_numbers_from_nowhere_are_dropped() -> None:
    meaning = TableMeaning(
        entity="日指标",
        columns=[TableColumn(column="金额", attribute="金额")],
        caveats=[
            TableCaveat(text="共 28 行，每行一天", columns=["金额", "没有的列"]),
            TableCaveat(text="超过 5000 的金额已经折算成美元"),
        ],
    )
    done = _checked(meaning, Family("u", _table(), None), ["表 t，28 行"])
    assert [c.text for c in done.caveats] == ["共 28 行，每行一天"]
    assert done.caveats[0].columns == ["金额"]


def _work(tables: list[Table]) -> Any:
    docs = {
        f"u{i}": SimpleNamespace(content=SimpleNamespace(tables=[t])) for i, t in enumerate(tables)
    }
    group = Group(id="sg_1", kind="series", members=list(docs), reason="")
    return SimpleNamespace(docs=docs, groups=[group])


def test_a_series_tells_the_dates_of_all_its_members() -> None:
    tables = [_table("2024-01-01", "2024-01-28"), _table("2024-12-01", "2024-12-28")]
    assert series_spans(_work(tables)) == dict.fromkeys(
        ["u0", "u1"], "全套 2 份，日期 2024-01-01 至 2024-12-28"
    )
    # Dates that cannot be compared, or that one member lacks, are not guessed at.
    assert series_spans(_work([tables[0], _table("2024/1/5", "2024/2/5")])) == {}
    assert series_spans(_work([tables[0], _table()])) == {}


def test_nothing_without_a_name_becomes_a_node() -> None:
    join = {"column": "日期", "target_entity": " ", "target_table": "x", "target_column": "日期"}
    meaning = TableMeaning.model_validate({"entity": "日指标", "columns": [], "joins": [join]})
    table = TableResult(uid="u", table="t", files=["a.csv"], meaning=meaning)
    claim = Claim(source="台账.xlsx", type="rule", text="每月核对一次")
    found = Found(uid="u", claims=[claim])
    pool, edges, _ = collect(
        Skeleton(workspace_summary="", domains=[], entities=[]), {}, {}, [found], [table], {}
    )
    assert all(e.name for e in pool.entities()) and not edges


def test_a_formula_of_another_column_is_dropped() -> None:
    table = _table()
    table.columns[0].formula, table.columns[1].formula = "K5 =D7/D5", "M5 =F7/F5"
    first, second = (c.name for c in table.columns[:2])
    said = [
        TableFormula(metric=first, text="付款 ÷ 下单（=D7/D5）", cell="K5"),
        TableFormula(metric=second, text="K5:M5=D7/D5", cell="K5:M5"),
        TableFormula(metric=second, text="付款老客户 ÷ 下单老客户（=F7/F5）", cell="M5"),
        TableFormula(metric="合计", text="=SUM(Z1:Z9)"),
    ]
    meaning = TableMeaning(entity="客户", columns=[], formulas=said)
    kept = _checked(meaning, Family("u", table, None), []).formulas
    assert kept == [said[0], said[2]]
