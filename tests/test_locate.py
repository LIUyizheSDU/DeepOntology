"""Locator resolution for the formats used by hand-written graphs."""

from __future__ import annotations

from pathlib import Path

import pytest

from deepontology_v2.locate import LocatorError, markdown_table, resolve


def test_text_lines_and_whole_file(workspace: Path) -> None:
    text = resolve(workspace, "制度/采购管理办法.md", "lines:16-17")
    assert text.splitlines()[0] == "## 三、审批权限"
    assert "总经理" in resolve(workspace, "会议/周会纪要_0312.txt", "all")


def test_csv_rows_keep_header(workspace: Path) -> None:
    table = resolve(workspace, "数据/采购申请_2024.csv", "rows:2-3")
    lines = table.splitlines()
    assert lines[0].startswith("| 申请编号 |")
    assert "PR-2024-002" in lines[2] and "PR-2024-003" in lines[3]
    assert len(lines) == 4


def test_json_pointer(workspace: Path) -> None:
    text = resolve(workspace, "数据/预算计划_2024.json", "json:/items/2")
    assert "设备采购" in text and "200000" in text
    with pytest.raises(LocatorError):
        resolve(workspace, "数据/预算计划_2024.json", "json:/items/9")


def test_xlsx_sheet_and_range(tmp_path: Path) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "明细"
    for row in [["部门", "金额"], ["行政部", 100], ["研发部", 200]]:
        sheet.append(row)
    book.save(tmp_path / "a.xlsx")
    whole = resolve(tmp_path, "a.xlsx", "sheet:明细")
    assert "| 研发部 | 200 |" in whole
    part = resolve(tmp_path, "a.xlsx", "sheet:明细!A1:B2")
    assert "研发部" not in part and "行政部" in part
    with pytest.raises(LocatorError):
        resolve(tmp_path, "a.xlsx", "sheet:不存在")


def test_docx_paragraphs_and_tables(tmp_path: Path) -> None:
    from docx import Document

    doc = Document()
    doc.add_paragraph("第一段")
    doc.add_paragraph("第二段")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "职级"
    table.cell(1, 0).text = "经理"
    doc.save(str(tmp_path / "a.docx"))
    assert resolve(tmp_path, "a.docx", "paragraphs:2") == "第二段"
    assert "| 经理 |" in resolve(tmp_path, "a.docx", "table:1")


def test_pptx_slides(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    deck = Presentation()
    for title in ("背景", "方案"):
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = title
        box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
        box.text_frame.text = f"{title}内容"
    deck.save(str(tmp_path / "a.pptx"))
    text = resolve(tmp_path, "a.pptx", "slides:2")
    assert "第 2 页" in text and "方案内容" in text and "背景" not in text


def _pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def test_pdf_pages(tmp_path: Path) -> None:
    (tmp_path / "a.pdf").write_bytes(_pdf("Approval limit 5000"))
    text = resolve(tmp_path, "a.pdf", "pages:1")
    assert "第 1 页" in text and "Approval limit 5000" in text
    with pytest.raises(LocatorError):
        resolve(tmp_path, "a.pdf", "pages:3")


def test_rejects_escape_and_unsupported(workspace: Path) -> None:
    with pytest.raises(LocatorError):
        resolve(workspace, "../outside.txt", "all")
    with pytest.raises(LocatorError):
        resolve(workspace, "制度/采购管理办法.md", "slides:1")
    with pytest.raises(LocatorError):
        resolve(workspace, "制度/采购管理办法.md", "lines:9-3")


def test_markdown_table_escapes_cells() -> None:
    table = markdown_table([["a", "b"], ["x|y", "line\nbreak"]])
    assert table.splitlines()[2] == "| x\\|y | line break |"
