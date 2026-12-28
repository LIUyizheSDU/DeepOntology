"""Resolve segment locators to text.

This is a stopgap until the parsing layer is designed. It reads a few common
formats with simple locators so that hand-written graphs can serve ``read``.

Locators:

* ``all`` - the whole file
* ``lines:A-B`` - text lines, 1-based and inclusive
* ``rows:A-B`` - CSV data rows after the header, rendered with the header
* ``sheet:NAME`` or ``sheet:NAME!A1:H40`` - an XLSX sheet or cell range
* ``paragraphs:A-B`` - DOCX body paragraphs, 1-based over all paragraphs
* ``table:N`` - the Nth DOCX table
* ``slides:A-B`` - PPTX slides
* ``pages:A-B`` - PDF pages
* ``json:/POINTER`` - a JSON subtree addressed by an RFC 6901 pointer
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .i18n import w

TEXT_SUFFIXES = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".py",
    ".js",
    ".ts",
    ".java",
    ".sql",
    ".html",
    ".xml",
    ".log",
    ".srt",
    ".vtt",
    ".csv",
}
MAX_TABLE_ROWS = 500


class LocatorError(ValueError):
    """Raised when a locator cannot be resolved for a file."""


def safe_path(root: Path, relative: str) -> Path:
    """Join a workspace-relative path and refuse anything outside the root."""
    base = root.resolve()
    path = (base / relative).resolve()
    if path != base and base not in path.parents:
        raise LocatorError(f"path escapes the workspace: {relative}")
    return path


def _span(arg: str) -> tuple[int, int]:
    first, _, last = arg.partition("-")
    try:
        start = int(first)
        end = int(last) if last else start
    except ValueError as error:
        raise LocatorError(f"bad range {arg!r}") from error
    if start < 1 or end < start:
        raise LocatorError(f"bad range {arg!r}")
    return start, end


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return " ".join(text.split()).replace("|", "\\|")


def markdown_table(rows: Sequence[Sequence[Any]]) -> str:
    """Render rows as a Markdown table, using the first row as the header."""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    padded = [[_cell(v) for v in r] + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(padded[0]) + " |", "|" + " --- |" * width]
    lines += ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return "\n".join(lines)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _lines(path: Path, arg: str) -> str:
    start, end = _span(arg)
    lines = _text(path).splitlines()
    if start > len(lines):
        raise LocatorError(f"file has {len(lines)} lines")
    return "\n".join(lines[start - 1 : end])


def _csv(path: Path, arg: str | None) -> str:
    rows = list(csv.reader(io.StringIO(_text(path))))
    if not rows:
        return ""
    header, body = rows[0], rows[1:]
    if arg is None:
        chosen, note = body[:MAX_TABLE_ROWS], len(body) > MAX_TABLE_ROWS
    else:
        start, end = _span(arg)
        chosen, note = body[start - 1 : end], False
    table = markdown_table([header, *chosen])
    if note:
        table += w("\n\n（共 {0} 行，只显示前 {1} 行）", len(body), MAX_TABLE_ROWS)
    return table


def _sheet(path: Path, arg: str | None) -> str:
    from openpyxl import load_workbook
    from openpyxl.utils import range_boundaries

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        names = [arg.partition("!")[0]] if arg else list(book.sheetnames)
        parts = []
        for name in names:
            if name not in book.sheetnames:
                raise LocatorError(f"no sheet {name!r}")
            sheet = book[name]
            area = arg.partition("!")[2] if arg else ""
            cells: Iterable[Any]
            if area:
                try:
                    min_col, min_row, max_col, max_row = range_boundaries(area)
                except ValueError as error:
                    raise LocatorError(f"bad cell range {area!r}") from error
                cells = sheet.iter_rows(
                    min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col
                )
            else:
                cells = sheet.iter_rows()
            rows = [[c.value for c in row] for row in cells]
            rows = [r for r in rows if any(v is not None for v in r)]
            more = len(rows) > MAX_TABLE_ROWS + 1
            table = markdown_table(rows[: MAX_TABLE_ROWS + 1])
            if more:
                table += w("\n\n（共 {0} 行，只显示前 {1} 行）", len(rows) - 1, MAX_TABLE_ROWS)
            parts.append(table if arg else f"## {name}\n\n{table}")
        return "\n\n".join(parts)
    finally:
        book.close()


def _docx(path: Path, kind: str, arg: str | None) -> str:
    from docx import Document

    doc = Document(str(path))
    if kind == "table":
        index = _span(arg or "1")[0]
        if index > len(doc.tables):
            raise LocatorError(f"document has {len(doc.tables)} tables")
        table = doc.tables[index - 1]
        return markdown_table([[c.text for c in row.cells] for row in table.rows])
    paragraphs = doc.paragraphs
    if arg is None:
        texts = [p.text for p in paragraphs if p.text.strip()]
        tables = [
            markdown_table([[c.text for c in row.cells] for row in t.rows]) for t in doc.tables
        ]
        return "\n\n".join(texts + tables)
    start, end = _span(arg)
    if start > len(paragraphs):
        raise LocatorError(f"document has {len(paragraphs)} paragraphs")
    return "\n\n".join(p.text for p in paragraphs[start - 1 : end] if p.text.strip())


def _slides(path: Path, arg: str | None) -> str:
    from pptx import Presentation

    deck = Presentation(str(path))
    slides = list(deck.slides)
    start, end = _span(arg) if arg else (1, len(slides))
    if start > len(slides):
        raise LocatorError(f"deck has {len(slides)} slides")
    parts = []
    for number in range(start, min(end, len(slides)) + 1):
        slide = slides[number - 1]
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                texts.append(shape.text_frame.text)
            if shape.has_table:
                rows = [[c.text for c in row.cells] for row in shape.table.rows]
                texts.append(markdown_table(rows))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            texts.append(w("备注：") + slide.notes_slide.notes_text_frame.text)
        parts.append(w("## 第 {0} 页\n\n", number) + "\n\n".join(texts))
    return "\n\n".join(parts)


def _pages(path: Path, arg: str | None) -> str:
    from pypdf import PdfReader

    reader = PdfReader(path)
    count = len(reader.pages)
    start, end = _span(arg) if arg else (1, count)
    if start > count:
        raise LocatorError(f"document has {count} pages")
    return "\n\n".join(
        w("## 第 {0} 页\n\n", n) + (reader.pages[n - 1].extract_text() or "").strip()
        for n in range(start, min(end, count) + 1)
    )


def _json(path: Path, pointer: str | None) -> str:
    data: Any = json.loads(_text(path))
    if pointer:
        if not pointer.startswith("/"):
            raise LocatorError("JSON pointers start with /")
        for raw in pointer[1:].split("/"):
            key = raw.replace("~1", "/").replace("~0", "~")
            if isinstance(data, list):
                try:
                    data = data[int(key)]
                except (ValueError, IndexError) as error:
                    raise LocatorError(f"no JSON item {pointer}") from error
            elif isinstance(data, dict) and key in data:
                data = data[key]
            else:
                raise LocatorError(f"no JSON item {pointer}")
    return json.dumps(data, ensure_ascii=False, indent=2)


def resolve(root: Path, relative: str, locator: str) -> str:
    """Return the text of *locator* within the file at *relative* under *root*."""
    path = safe_path(root, relative)
    if not path.is_file():
        raise LocatorError(f"missing file {relative}")
    kind, _, arg = locator.partition(":")
    value = arg or None
    suffix = path.suffix.casefold()
    if kind == "all":
        value = None
    if kind == "lines":
        return _lines(path, arg)
    if suffix == ".csv" and kind in {"all", "rows"}:
        return _csv(path, value)
    if suffix in {".xlsx", ".xlsm"} and kind in {"all", "sheet"}:
        return _sheet(path, value)
    if suffix == ".docx" and kind in {"all", "paragraphs", "table"}:
        return _docx(path, kind, value)
    if suffix == ".pptx" and kind in {"all", "slides"}:
        return _slides(path, value)
    if suffix == ".pdf" and kind in {"all", "pages"}:
        return _pages(path, value)
    if suffix == ".json" and kind in {"all", "json"}:
        return _json(path, value)
    if kind == "all" and (suffix in TEXT_SUFFIXES or not suffix):
        return _text(path)
    raise LocatorError(f"locator {locator!r} is not supported for {suffix or 'this file'}")
