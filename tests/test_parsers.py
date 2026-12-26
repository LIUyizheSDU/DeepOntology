"""Parsers, table detection and segmentation on small generated files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from deepontology.build import parsers
from deepontology.build.blocks import Block, Parsed, join_locators
from deepontology.build.content import read_content
from deepontology.build.parsers import heading_level, parse
from deepontology.build.segment import pieces, segment_ids


def test_markdown_headings_fences_and_locators(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    text = "# 总则\n\n正文\n\n```\n# 不是标题\n```\n\n## 范围\n\n第二段\n"
    path.write_text(text, encoding="utf-8")
    blocks = parse(path).blocks
    heads = [(b.text, b.level) for b in blocks if b.kind == "heading"]
    assert heads == [("总则", 1), ("范围", 2)]
    assert blocks[1].locator == "lines:3-3"


@pytest.mark.parametrize(
    ("line", "level"),
    [
        ("第三章 采购审批", 1),
        ("一、适用范围", 2),
        ("（二）审批权限", 3),
        ("2.1 适用范围", 2),
        ("第十二条 金额超过五万元的，由总经理审批。", 0),
        ("1.5 2.5", 0),
        ("普通的一行文字", 0),
    ],
)
def test_numbered_headings(line: str, level: int) -> None:
    assert heading_level(line) == level


def test_gb18030_text_is_decoded(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_bytes("领用登记表".encode("gb18030"))
    assert parse(path).blocks[0].text == "领用登记表"


def test_xlsx_regions_header_types_and_formulas(tmp_path: Path) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "台账"
    sheet.append(["2024 年物资台账"])
    sheet.append([])
    sheet.append(["编号", "品名", "数量", "单价", "金额"])
    for i in range(200):
        sheet.append([f"W{i:04d}", "纸" if i % 2 else "笔", i, 2.5, f"=C{i + 4}*D{i + 4}"])
    path = tmp_path / "a.xlsx"
    book.save(path)
    parsed = parse(path)
    assert len(parsed.tables) == 1
    table = parsed.tables[0]
    assert (table.rows, table.header_row) == (200, 3)
    columns = {c.name: c for c in table.columns}
    assert columns["编号"].unique and columns["编号"].type == "text"
    assert columns["数量"].type == "number" and columns["数量"].high == "199"
    assert set(columns["品名"].values) == {"纸", "笔"}
    assert columns["金额"].formula == "E4:E203 =C4*D4（引用随单元格移动，E203 为 =C203*D203）"
    text = parsed.blocks[0].text
    assert "2024 年物资台账" in text and "共 200 行数据" in text and "W0150" not in text
    assert parsed.blocks[0].locator == "sheet:台账!A3:E203"
    assert "公式" in parsed.issue


def test_small_table_is_kept_whole(tmp_path: Path) -> None:
    path = tmp_path / "a.csv"
    path.write_text("部门,预算\n行政部,100\n研发部,200\n", encoding="utf-8")
    text = parse(path).blocks[0].text
    assert "| 行政部 | 100 |" in text and "| 研发部 | 200 |" in text


def test_numbers_without_a_header_are_summarized(tmp_path: Path) -> None:
    path = tmp_path / "a.csv"
    path.write_text("\n".join(f"{i},{i * 2},{i * 3},甲" for i in range(1, 900)), encoding="utf-8")
    parsed = parse(path)
    assert parsed.tables[0].rows == 899 and parsed.tables[0].header_row is None
    assert "第2列：数值" in parsed.blocks[0].text and "| 700 |" not in parsed.blocks[0].text


def test_docx_keeps_body_order(tmp_path: Path) -> None:
    from docx import Document

    doc = Document()
    doc.add_heading("报销办法", 1)
    doc.add_paragraph("前文说明。")
    table = doc.add_table(rows=2, cols=2)
    for cell, value in zip([c for r in table.rows for c in r.cells], "甲乙丙丁", strict=True):
        cell.text = value
    doc.add_paragraph("后文说明。")
    path = tmp_path / "a.docx"
    doc.save(str(path))
    kinds = [b.kind for b in parse(path).blocks]
    assert kinds == ["heading", "text", "table", "text"]


def test_pptx_slides_are_separate_segments(tmp_path: Path) -> None:
    from pptx import Presentation

    deck = Presentation()
    for name in ("目标", "计划"):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = name
        slide.placeholders[1].text = f"{name}的内容"
    path = tmp_path / "a.pptx"
    deck.save(str(path))
    found = pieces(parse(path))
    assert [(p.title, p.locator) for p in found] == [("目标", "slides:1"), ("计划", "slides:2")]


def test_json_records_become_a_table(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    rows = [{"id": i, "city": "北京", "note": "说明文字" * 5} for i in range(200)]
    path.write_text(json.dumps({"meta": {"v": 1}, "rows": rows}), encoding="utf-8")
    parsed = parse(path)
    assert parsed.tables[0].rows == 200
    assert parsed.tables[0].locator == "json:/rows"


def test_mail_headers_and_body(tmp_path: Path) -> None:
    path = tmp_path / "a.eml"
    path.write_text(
        "Subject: Budget\nFrom: a@example.com\nContent-Type: text/plain; charset=utf-8\n\nHello\n",
        encoding="utf-8",
    )
    text = "\n".join(b.text for b in parse(path).blocks)
    assert "主题：Budget" in text and "Hello" in text


def test_wrong_extension_and_broken_files(tmp_path: Path) -> None:
    fake = tmp_path / "a.docx"
    fake.write_text("其实是纯文本", encoding="utf-8")
    content = read_content(fake, ".docx")
    assert content.pieces and "实际内容是 .txt" in content.issue
    broken = tmp_path / "b.xlsx"
    broken.write_bytes(b"PK\x03\x04broken")
    assert read_content(broken, ".xlsx").failed


def test_images_report_what_they_need(tmp_path: Path) -> None:
    path = tmp_path / "a.png"
    path.write_bytes(b"\x89PNG")
    assert parse(path).needs == "vision"


def test_join_locators() -> None:
    assert join_locators(["lines:1-3", "lines:4", "lines:9-10"]) == "lines:1-10"
    assert join_locators(["paragraphs:1", "table:1", "paragraphs:2"]) == (
        "paragraphs:1;table:1;paragraphs:2"
    )


def test_segments_respect_limits_and_sections() -> None:
    long = "这是一句比较长的规定内容。" * 200
    parsed = Parsed(
        blocks=[
            Block(kind="heading", text="第一章", level=1),
            Block(text=long),
            Block(kind="heading", text="第二章", level=1),
            Block(text="短内容"),
        ]
    )
    found = pieces(parsed)
    assert all(p.tokens <= 800 for p in found)
    assert "".join(p.text for p in found).count("这是一句比较长的规定内容。") == 200
    assert found[-1].title == "第二章" and "第一章" not in found[-1].text


def test_a_run_of_headings_cannot_grow_without_limit() -> None:
    line = "被误判成标题的正文文字"
    parsed = Parsed(blocks=[Block(kind="heading", text=line, level=2) for _ in range(500)])
    found = pieces(parsed)
    assert max(p.tokens for p in found) <= 900
    assert sum(p.text.count(line) for p in found) == 500


def test_large_document_table_repeats_its_header() -> None:
    rows = "\n".join(f"| 项目{i} | 说明文字说明文字 |" for i in range(200))
    parsed = Parsed(blocks=[Block(kind="table", text=f"| 名称 | 说明 |\n| --- | --- |\n{rows}")])
    found = pieces(parsed)
    assert len(found) > 1 and all(p.text.startswith("| 名称 | 说明 |") for p in found)


def test_segment_ids_survive_edits_elsewhere() -> None:
    def ids(first: str) -> list[str]:
        blocks = []
        for name, body in (("甲", first), ("乙", "不变的内容")):
            blocks += [Block(kind="heading", text=name, level=1), Block(text=body)]
        return segment_ids("f_1", pieces(Parsed(blocks=blocks)))

    before, after = ids("旧"), ids("新")
    assert before[0] != after[0] and before[1] == after[1]
    assert ids("旧") == before


def test_missing_formula_results_are_calculated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openpyxl import Workbook

    def book(name: str, total: object) -> Path:
        out = Workbook()
        sheet = out.active
        assert sheet is not None
        for row in (["部门", "金额"], ["研发", 120], ["市场", 80], ["合计", total]):
            sheet.append(row)
        out.save(tmp_path / name)
        return tmp_path / name

    source, solved = book("预算.xlsx", "=SUM(B2:B3)"), book("solved.xlsx", 200)
    monkeypatch.setattr(parsers, "converter", lambda: None)
    assert "1 个公式没有保存计算结果" in parse(source).issue

    monkeypatch.setattr(parsers, "converter", lambda: "soffice")
    monkeypatch.setattr(parsers, "office_convert", lambda *_: solved.read_bytes())
    done = parse(source)
    assert "200" in done.blocks[0].text and "由 LibreOffice 计算" in done.issue

    def broken(*_: object) -> bytes:
        raise parsers.ParseError("LibreOffice 转换失败")

    monkeypatch.setattr(parsers, "office_convert", broken)
    assert "=SUM(B2:B3)" in parse(source).blocks[0].text


def test_legacy_office_files_are_told_apart_by_content(tmp_path: Path) -> None:
    def ole(name: str, *streams: str) -> str:
        path = tmp_path / name
        body = b"".join(s.encode("utf-16-le") for s in streams)
        path.write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 2100 + body)
        return parsers.sniff(path, path.suffix)

    assert ole("评分表.xlsx", "WordDocument") == ".doc"
    assert ole("总表.xls", "WordDocument", "Workbook") == ".xls"
    assert ole("旧表.xlsx") == ".xls"


def test_a_formula_with_an_empty_result_is_an_empty_cell(tmp_path: Path) -> None:
    import zipfile

    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in (["姓名", "备注"], ["甲", '=IF(1=1,"","x")'], ["乙", "=1+1"]):
        sheet.append(row)
    book.save(tmp_path / "raw.xlsx")
    path = tmp_path / "名单.xlsx"
    with zipfile.ZipFile(tmp_path / "raw.xlsx") as old, zipfile.ZipFile(path, "w") as new:
        for name in old.namelist():
            data = old.read(name)
            if name == "xl/worksheets/sheet1.xml":
                before = data
                data = data.replace(b'<c r="B2">', b'<c r="B2" t="str">')
                assert data != before
            new.writestr(name, data)
    sheets, missing = parsers._xlsx_sheets(path.read_bytes())
    parsed = parsers._sheet_blocks(sheets)
    assert missing == 1 and "=1+1" in parsed.blocks[0].text
    assert "| 甲 |  |" in parsed.blocks[0].text


def test_pages_of_a_mislabelled_file_can_be_shown(tmp_path: Path) -> None:
    from PIL import Image

    from deepontology.build.vision import render

    path = tmp_path / "培训.pptx"
    Image.new("RGB", (200, 100), "white").save(path, "PDF")
    assert [i[:2] for i in render(path, 1)] == [b"\xff\xd8"]


@pytest.mark.parametrize(
    ("rows", "names"),
    [
        (  # A second level under one name, and names that span both rows.
            [["序号", "金额（元）", ""], ["", "单价", "合价"], ["1", 2, 3], ["2", 4, 5]],
            ["序号", "金额（元）/单价", "金额（元）/合价"],
        ),
        (  # The upper row is too sparse to be found as the header by itself.
            [
                ["", "", "店内活动", "", "详细", ""],
                ["月份", "主题", "促销", "推广", "时间", "资源"],
                ["1月", "春", "a", "b", 1, 2],
                ["2月", "夏", "a", "b", 1, 2],
            ],
            ["月份", "主题", "店内活动/促销", "店内活动/推广", "详细/时间", "详细/资源"],
        ),
        (  # The first row of data is no second level.
            [["快捷键", "", "操作"], ["CTRL+C", "——", "复制"], ["CTRL+V", "——", "粘贴"]],
            ["快捷键", "", "操作"],
        ),
        (  # Neither is a line with the unit above the table.
            [
                ["部门：甲局", "", "单位：万元"],
                ["项目", "收入", "支出"],
                ["一", 1, 2],
                ["二", 1, 2],
            ],
            ["项目", "收入", "支出"],
        ),
    ],
)
def test_headers_of_several_rows_are_joined(rows: list[list[Any]], names: list[str]) -> None:
    from deepontology.build.tables import header

    found = header(rows, len(names))
    assert found is not None and found[2] == names


def test_what_stands_above_a_table_and_all_its_formulas_are_kept(tmp_path: Path) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.append(["客户", "甲公司", "期间", "2024 年 3 月"])
    sheet.append([])
    sheet.append(["品名", "数量", "单价", "金额"])
    for i in range(4, 9):
        sheet.append([f"货{i}", i, 2, f"=B{i}*C{i}"])
    sheet.append(["合计", "=SUM(B4:B8)", "", "=SUM(D4:D8)"])
    path = tmp_path / "a.xlsx"
    book.save(path)
    parsed = parse(path)
    text = next(b.text for b in parsed.blocks if "货4" in b.text)
    assert "表格上方：客户 甲公司 期间 2024 年 3 月" in text
    column = next(c for t in parsed.tables for c in t.columns if c.name == "金额")
    assert column.formula == "D4:D8 =B4*C4（引用随单元格移动，D8 为 =B8*C8）；D9 =SUM(D4:D8)"


def test_formulas_filled_to_the_right_are_told_for_each_column(tmp_path: Path) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["店铺", "下单人数", "新客下单", "新客占比", "总付款率", "新客付款率"])
    sheet.append(["甲", 10, 4, "=C2/B2", "=B4/B2", "=C4/C2"])
    sheet.append(["店铺", "付款人数", "新客付款", "付款新客占比"])
    sheet.append(["甲", 5, 1, "=C4/B4"])
    source = tmp_path / "付款.xlsx"
    book.save(source)
    columns = {c.name: c.formula for c in parse(source).tables[0].columns}
    assert columns["总付款率"] == "E2 =B4/B2"
    assert columns["新客付款率"] == "F2 =C4/C2"
    # The second row of headings names the lower formula.
    assert columns["新客占比"] == "D2 =C2/B2；（标题为「付款新客占比」）D4 =C4/B4"
