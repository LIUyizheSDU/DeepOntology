"""Folder lists, formulas and queries over several files."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from deepontology.build.formulas import filled, letters
from deepontology.files import read_target
from deepontology.model import Graph
from deepontology.store import Map, compile_graph
from deepontology.tabular import statements


def _book(path: Path, rows: list[list[Any]], title: str = "表") -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = title
    for row in rows:
        sheet.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


@pytest.fixture
def stock(graph_data: dict[str, Any], workspace: Path, tmp_path: Path) -> Any:
    """A folder with an empty file, an unsupported one, a new one and tables of one kind."""
    folder = workspace / "销售"
    folder.mkdir()
    (folder / "a,b SOP.md").write_text("# 流程\n\n先核对再发货。\n", encoding="utf-8")
    (folder / "空的SOP.md").write_text("", encoding="utf-8")
    (folder / "模型.bin").write_bytes(b"123")
    (folder / "一月.csv").write_text("单号,金额\nA1,10\nA2,20\n", encoding="utf-8")
    (folder / "二月.csv").write_text("单号,金额\nA2,20\nA3,30\n", encoding="utf-8")
    (folder / "地区.csv").write_text("地区,经理,电话\n华东,王一,1\n华南,李二,2\n", encoding="utf-8")
    for name in ("a,b SOP.md", "一月.csv", "二月.csv", "地区.csv"):
        graph_data["sources"].append({"path": f"销售/{name}", "parsed": True})
    ident = {"id": "s_sop", "source": "销售/a,b SOP.md", "locator": "all"}
    graph_data["segments"].append(ident)
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "l.sqlite")
    (folder / "新增.md").write_text("新", encoding="utf-8")
    opened = Map(tmp_path / "l.sqlite", workspace)
    yield opened
    opened.close()


def test_a_folder_lists_everything_on_disk(stock: Map) -> None:
    text = read_target(stock, "销售/")
    assert "共 7 个文件：6 个有内容，1 个是空文件" in text and "清单完整" in text
    assert "- 空的SOP.md｜空文件" in text
    assert "不支持的格式 .bin" in text
    assert "新增.md" in text and "建图后新增" in text
    assert read_target(stock, "销售") == text  # The slash may be missing.
    assert "没有文件夹" in read_target(stock, "没有这个文件夹/")


def test_a_pattern_finds_names_in_all_folders(stock: Map, workspace: Path) -> None:
    (workspace / "会议" / "例会sop.txt").write_text("x", encoding="utf-8")
    text = read_target(stock, "*SOP*")
    assert "共 3 个文件" in text and "例会sop.txt" in text and "空的SOP.md" in text
    assert "共 2 个文件" in read_target(stock, "销售/*月.csv")


def test_an_exact_path_is_never_split_or_matched(stock: Map) -> None:
    assert "先核对再发货" in read_target(stock, "销售/a,b SOP.md")


def test_lists_stay_inside_the_workspace(stock: Map) -> None:
    for target in ("../", "/etc/", "销售/../../"):
        assert "没有文件夹" in read_target(stock, target)
    assert "- 周会纪要_0312.txt" in read_target(stock, "/") == read_target(stock, "./")


def test_empty_and_unlisted_files_are_explained(stock: Map) -> None:
    assert "空文件（0 字节）" in read_target(stock, "销售/空的SOP.md")
    assert "没有收录：不支持的格式" in read_target(stock, "销售/模型.bin")
    assert "建图后新增" in read_target(stock, "销售/新增.md")


def test_a_long_list_says_that_it_goes_on(stock: Map, workspace: Path) -> None:
    for i in range(400):
        (workspace / "销售" / f"第{i:03}号记录的说明文件.md").write_text("x", encoding="utf-8")
    text = read_target(stock, "销售/")
    assert "清单完整" not in text and "看完全部页才完整" in text
    names: set[str] = set()
    for page in range(1, 20):
        part = read_target(stock, "销售/", page)
        if "不存在" in part:
            break
        names.update(x for x in part.splitlines() if x.startswith("- 第"))
    assert len(names) == 400


def test_several_files_are_queried_together(stock: Map) -> None:
    both = "销售/一月.csv\n销售/二月.csv\n销售/地区.csv"
    tables = read_target(stock, both, sql="tables")
    assert "3 个文件，3 个表" in tables and "列与 t1 相同" in tables
    assert "1 行在不止一个文件里出现" in tables
    joined = read_target(stock, both, sql="SELECT SUM(t1.金额) FROM t1 JOIN t2 USING (单号)")
    assert "t1 = 销售/一月.csv" in joined
    total = read_target(stock, both, sql='SELECT "来源文件", SUM(金额) s FROM u1 GROUP BY 1')
    assert "| 销售/一月.csv | 30 |" in total and "重复计算" in total
    assert "| 3 |" in read_target(stock, "销售/", sql="SELECT COUNT(DISTINCT 单号) FROM u1")
    assert "没有找到「销售/三月.csv」" in read_target(
        stock, "销售/一月.csv\n销售/三月.csv", sql="SELECT 1"
    )
    assert "只允许 SELECT" in read_target(stock, both, sql="DELETE FROM t1")


def test_files_kept_out_of_the_map_are_not_queried(stock: Map, workspace: Path) -> None:
    (workspace / "销售" / "工资.csv").write_text("姓名,工资\n王一,9999\n", encoding="utf-8")
    text = read_target(stock, "销售/", sql="tables")
    assert "没有查询：销售/工资.csv" in text and "姓名" not in text
    assert "9999" not in read_target(stock, "销售/*.csv", sql="SELECT * FROM t1")
    assert "9999" not in read_target(stock, "销售/工资.csv\n销售/一月.csv", sql="SELECT * FROM t1")
    assert "9999" not in read_target(stock, "销售/工资.csv", sql="SELECT * FROM t1")


def test_several_statements_in_one_call(stock: Map) -> None:
    sql = "SELECT COUNT(*) FROM t1;\nSELECT 没有 FROM t1;\nSELECT ';' AS x"
    text = read_target(stock, "销售/一月.csv", sql=sql)
    assert "共 3 条查询，其中 1 条出错" in text and "| 2 |" in text and "| ; |" in text
    assert statements("SELECT 'a;\nb'") == ["SELECT 'a;\nb'"]
    assert statements("SELECT 1;\n\n;") == ["SELECT 1;"]


def test_formulas_are_told_by_range() -> None:
    formulas = {(r, c): f"=B{r + 1}/$F$4+C{r + 1}*2" for r in range(3, 9) for c in (3,)}
    formulas[(9, 3)] = '=SUM(D4:D9)&"A1"'
    found = filled(formulas)
    assert [x.place for x in found] == ["D4:D9", "D10"]
    assert found[0].formula == "=B4/$F$4+C4*2"
    # The same total under neighbouring columns is one rule.
    across = filled({(5, c): f"=SUM({letters(c)}1:{letters(c)}5)" for c in (1, 2, 3)})
    assert [x.place for x in across] == ["B6:D6"]
    assert letters(26) == "AA" and letters(701) == "ZZ"


def test_formulas_and_failed_results_are_shown(
    stock: Map, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deepontology import tabular
    from deepontology.build.parsers import Sheet

    grid: list[list[Any]] = [
        ["项目", "计划", "实际", "完成率"],
        ["甲", 0, 5, "#DIV/0!"],
        ["乙", 10, 5, 0.5],
    ]
    rules = {(1, 3): "=C2/B2", (2, 3): "=C3/B3"}
    monkeypatch.setattr(tabular, "sheets_of", lambda _: ([Sheet("表", grid, rules)], ""))
    tabular._cache.clear()
    text = read_target(stock, "销售/一月.csv")
    tabular._cache.clear()
    assert "#DIV/0!（公式 =C2/B2）" in text
    assert "公式（2 个单元格）" in text and "D2:D3 =C2/B2" in text


def test_records_of_a_json_file_join_with_a_table(
    graph_data: dict[str, Any], workspace: Path, tmp_path: Path
) -> None:
    items = ",".join(
        f'{{"单号": "A{i}", "品类": "{"茶" if i < 3 else "糖"}"}}' for i in range(1, 5)
    )
    (workspace / "品类.json").write_text(f'{{"数据": [{items}]}}', encoding="utf-8")
    (workspace / "说明.json").write_text('{"版本": 1}', encoding="utf-8")
    (workspace / "单.csv").write_text("单号,金额\nA1,10\nA2,20\nA3,5\n", encoding="utf-8")
    for name in ("品类.json", "说明.json", "单.csv"):
        graph_data["sources"].append({"path": name, "parsed": True})
    graph_data["segments"].append({"id": "s_json", "source": "品类.json", "locator": "all"})
    compile_graph(Graph.model_validate(graph_data), workspace, tmp_path / "j.sqlite")
    with closing(Map(tmp_path / "j.sqlite")) as m:
        found = 'SELECT 品类, SUM(金额) FROM t1 JOIN t2 USING ("单号") GROUP BY 品类 ORDER BY 2'
        text = read_target(m, "单.csv\n品类.json\n说明.json", sql=found)
        assert "| 糖 | 5 |\n| 茶 | 30 |" in text
        assert "说明.json 里没有表格" in text
        assert "| A4 | 4 |" in read_target(m, "品类.json", sql='SELECT "单号", 行号 FROM t1')
        assert "4 条记录，可以取数" in read_target(m, "品类.json")
        # Both files have the column that names the file of a row.
        twice = "SELECT 来源文件 FROM t1 JOIN t2 USING (单号)"
        assert "请写明是哪个表的，如 t1.来源文件" in read_target(m, "单.csv\n品类.json", sql=twice)
