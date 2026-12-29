"""Read workspace files into blocks. No parser here needs a GPU or a model.

Each parser takes a path and returns :class:`Parsed`. Content that cannot be
read is reported through ``issue`` and ``needs`` instead of being dropped.
Raise ``PARSER_VERSION`` whenever output changes, so cached results are redone.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any, Literal

from ..i18n import w
from ..locate import markdown_table
from ..text import clip, estimate_tokens
from .blocks import Block, Parsed, Table
from .formulas import filled
from .tables import header_row, kind_of_value, table_block, text_of

PARSER_VERSION = "8"

TEXT = {".md", ".markdown", ".txt", ".rst", ".log", ".srt", ".vtt", ".tex"}
CODE = {
    *(".py .js .mjs .cjs .ts .tsx .jsx .java .go .rs .c .h .cpp .hpp .cs .rb .php".split()),
    *(".sh .bat .sql .yaml .yml .toml .ini .cfg .conf .properties .xml .tf .css".split()),
    *(".scss .vue .r".split()),
}
IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".mp4", ".mov", ".avi", ".mkv"}
OFFICE = {".docx", ".xlsx", ".xlsm", ".pptx", ".xls", ".doc", ".ppt"}
SUPPORTED = (
    TEXT
    | CODE
    | IMAGE
    | AUDIO
    | OFFICE
    | {".csv", ".tsv", ".json", ".jsonl", ".html", ".htm", ".pdf", ".eml", ".ipynb"}
)

#: Formats whose rows :func:`sheets_of` can return.
GRIDS = {".xlsx", ".xlsm", ".xls", ".csv", ".tsv", ".json", ".jsonl"}

MAX_TEXT_BYTES = 20_000_000
MAX_CODE_CHARS = 200_000
MAX_ROWS = 200_000
MAX_SHEET_COLUMNS = 200
MAX_PDF_PAGES = 2000
JSON_TOKENS = 700

_CJK = r"\u3400-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef"
_NUMBERED = [
    (1, re.compile(r"^第[一二三四五六七八九十百零〇\d]+[章编篇部]([\s:：、.].*|\S{0,30})$")),
    (2, re.compile(r"^第[一二三四五六七八九十百零〇\d]+节([\s:：、.].*|\S{0,30})$")),
    (1, re.compile(r"^(?:chapter|part)\s+(?:\d{1,2}|[ivxl]+)\b[^.;,]{0,60}$", re.I)),
    (
        2,
        re.compile(
            r"^(?:section|article|appendix|annex)\s+(?:\d{1,2}|[ivxl]+|[a-z])\b[^.;,]{0,60}$", re.I
        ),
    ),
    (2, re.compile(r"^[一二三四五六七八九十]{1,3}[、.．]\s*\S.{0,38}$")),
    (3, re.compile(r"^[（(][一二三四五六七八九十]{1,3}[)）]\s*\S.{0,36}$")),
]
_DECIMAL = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){1,3})[.、]?\s+(\S.{0,60})$")


class ParseError(ValueError):
    """Raised when a file cannot be read at all."""


def decode(data: bytes) -> str:
    """Decode text, trying UTF-8, UTF-16 with a mark, then GB18030."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _read(path: Path) -> str:
    with path.open("rb") as stream:
        return decode(stream.read(MAX_TEXT_BYTES)).replace("\r\n", "\n").replace("\r", "\n")


def heading_level(line: str) -> int:
    """Return the level of a numbered heading such as ``第三章`` or ``2.1 范围``, else 0."""
    line = line.strip()
    if not line or len(line) > 45 or line[-1] in "。；;，,：:？?！!":
        return 0
    for level, pattern in _NUMBERED:
        if pattern.match(line):
            return level
    match = _DECIMAL.match(line)
    return match.group(1).count(".") + 1 if match and not line[-1].isdigit() else 0


# Plain text, Markdown and code


def _markdown(text: str, *, numbered: bool = False) -> Iterator[Block]:
    buffer: list[str] = []
    start = 0
    fence = ""

    def flush(end: int) -> Iterator[Block]:
        nonlocal buffer
        body = "\n".join(buffer).strip("\n")
        if body.strip():
            table = body.lstrip().startswith("|") and body.count("\n") >= 1
            kind: Literal["table", "text"] = "table" if table else "text"
            yield Block(kind=kind, text=body, locator=f"lines:{start}-{end}")
        buffer = []

    lines = text.split("\n")
    for number, line in enumerate(lines, 1):
        mark = re.match(r"^\s*(```+|~~~+)", line)
        if mark and (not fence or line.strip().startswith(fence)):
            fence = "" if fence else mark.group(1)
        if not fence and not mark:
            head = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
            level = len(head.group(1)) if head else heading_level(line) if numbered else 0
            if level:
                yield from flush(number - 1)
                title = head.group(2) if head else line.strip()
                title = re.sub(r"[*_`]{1,3}", "", title)
                yield Block(kind="heading", text=title, level=level, locator=f"lines:{number}")
                continue
            if not line.strip():
                yield from flush(number - 1)
                continue
        if not buffer:
            start = number
        buffer.append(line)
    yield from flush(len(lines))


def parse_text(path: Path) -> Parsed:
    """Parse Markdown and plain text."""
    markdown = path.suffix.casefold() in {".md", ".markdown"}
    blocks = list(_markdown(_read(path), numbered=not markdown))
    title = next((b.text for b in blocks if b.kind == "heading"), "")
    return Parsed(blocks=blocks, title=title)


def parse_code(path: Path) -> Parsed:
    """Keep code as line windows; it is indexed but not interpreted."""
    text = _read(path)
    issue = ""
    if len(text) > MAX_CODE_CHARS:
        text, issue = text[:MAX_CODE_CHARS], w("文件过大，只收录前 {0} 个字符", MAX_CODE_CHARS)
    lines = [line[:400] for line in text.split("\n")]
    blocks = []
    start = 0
    while start < len(lines):
        end, size = start, 0
        while end < len(lines) and end - start < 120 and size < 600:
            size += estimate_tokens(lines[end])
            end += 1
        body = "\n".join(lines[start:end]).strip("\n")
        if body.strip():
            blocks.append(
                Block(kind="code", text=body, locator=f"lines:{start + 1}-{end}", atomic=True)
            )
        start = end
    return Parsed(blocks=blocks, issue=issue)


def parse_notebook(path: Path) -> Parsed:
    """Read the cells of a Jupyter notebook without outputs."""
    cells = json.loads(_read(path)).get("cells", [])
    blocks: list[Block] = []
    for i, cell in enumerate(cells):
        source = cell.get("source", "")
        body = source if isinstance(source, str) else "".join(source)
        where = f"json:/cells/{i}"
        if cell.get("cell_type") == "markdown":
            blocks += [b.model_copy(update={"locator": where}) for b in _markdown(body)]
        elif body.strip():
            blocks.append(Block(kind="code", text=body, locator=where))
    return Parsed(blocks=blocks)


# Tables


def _grid_blocks(
    grid: list[list[Any]],
    name: str,
    formulas: dict[tuple[int, int], str],
    locate: Callable[[int, int, int, int], str],
    note: str,
) -> tuple[list[Block], list[Table]]:
    from .tables import context, regions

    blocks: list[Block] = []
    tables: list[Table] = []
    caption: list[str] = []
    spans = regions(grid)
    for i, (top, bottom, left, right) in enumerate(spans):
        rows = [row[left : right + 1] for row in grid[top : bottom + 1]]
        cells = sum(1 for r in rows for v in r if text_of(v))
        # A lone line above a table is its title, not a table.
        if cells <= 2 and bottom - top <= 1 and i + 1 < len(spans):
            caption.append(" ".join(text_of(v) for r in rows for v in r if text_of(v)))
            continue
        inside = {
            (r, c): f for (r, c), f in formulas.items() if top <= r <= bottom and left <= c <= right
        }
        around = "" if caption else context(grid, spans, i)
        caption += [w("表格上方：{0}", around)] if around else []
        block, table = table_block(
            rows,
            name,
            locate(top, bottom, left, right),
            first_row=top + 1,
            formulas=_by_column(rows, inside, top, left),
            note=w("；").join([*caption, *([note] if note else [])]),
        )
        caption = []
        blocks.append(block)
        if table is not None:
            tables.append(table)
    return blocks, tables


#: Rules named for one column; a total below the rows is the usual second one.
MAX_RULES = 3


def _by_column(
    rows: list[list[Any]], cells: dict[tuple[int, int], str], top: int, left: int
) -> dict[int, str]:
    """Write the formulas of each column as its own cells have them, the widest rule first.

    A rule filled to the right is written once per column with the references of that column:
    a shared "K5:M5 =D7/D5" was read as one formula for three different metrics.
    *cells* are placed in the sheet, *rows* are the table whose corner is at *top*, *left*.
    """
    found: dict[int, dict[tuple[int, int], str]] = {}
    for (r, c), formula in cells.items():
        found.setdefault(c, {})[(r, c)] = formula
    head = header_row(rows, max(map(len, rows), default=0))
    out: dict[int, str] = {}
    names = [
        {i: _plain(v, (top + r, left + i) in cells) for i, v in enumerate(row) if text_of(v)}
        for r, row in enumerate(rows)
    ]
    for c, own in found.items():
        items = sorted(filled(own), key=lambda x: (x.top - x.bottom, x.top))
        more = w("；另有 {0} 种", len(items) - MAX_RULES) if len(items) > MAX_RULES else ""
        told = [f"{_heading(names, x.top - top, c - left, head)}{x}" for x in items[:MAX_RULES]]
        out[c - left] = w("；").join(told) + more
    return out


def _plain(value: Any, formula: bool) -> str:
    """Return a cell that may be a heading as text, and "" for numbers, formulas and errors."""
    text = text_of(value)
    return "" if formula or text.startswith(("=", "#")) or kind_of_value(value) != "text" else text


def _heading(names: list[dict[int, str]], row: int, column: int, head: int | None) -> str:
    """Return the name a second row of headings gives to the formulas below it, or nothing.

    Small forms often stack two tables: the column name at the top is wrong for the lower one.
    """
    if head is None:
        return ""
    for r in range(row - 1, head, -1):
        used = names[r]
        if len(used) >= 2 and column in used and all(used.values()):
            name = used[column]
            return "" if name == names[head].get(column) else w("（标题为「{0}」）", clip(name, 40))
    return ""


def _trim(rows: Iterator[list[Any]]) -> list[list[Any]]:
    grid: list[list[Any]] = []
    empty = 0
    for row in rows:
        if any(text_of(v) for v in row):
            empty = 0
        else:
            empty += 1
            if empty > 1000:
                break
        grid.append(row)
        if len(grid) >= MAX_ROWS:
            break
    while grid and not any(text_of(v) for v in grid[-1]):
        grid.pop()
    return grid


@dataclass
class Sheet:
    """The cells of one worksheet, or of a whole CSV file."""

    name: str
    grid: list[list[Any]]
    #: Formulas by (row, column), both counted from 0.
    formulas: dict[tuple[int, int], str] = field(default_factory=dict)
    hidden: bool = False
    #: Number of the first row; 0 if the names above the records are not part of the file.
    start: int = 1
    #: Whether the first row certainly holds the column names, and all others are data.
    known: bool = False


def _sheet_blocks(sheets: list[Sheet]) -> Parsed:
    from openpyxl.utils import get_column_letter

    out = Parsed()
    for sheet in sheets:

        def locate(top: int, bottom: int, left: int, right: int, name: str = sheet.name) -> str:
            first = f"{get_column_letter(left + 1)}{top + 1}"
            return f"sheet:{name}!{first}:{get_column_letter(right + 1)}{bottom + 1}"

        hidden = w("（隐藏工作表）") if sheet.hidden else ""
        found, stats = _grid_blocks(sheet.grid, sheet.name, sheet.formulas, locate, hidden)
        out.blocks += found
        out.tables += stats
    return out


def _calculated(path: Path) -> tuple[list[Sheet], str]:
    """Read a workbook; results that were never saved are calculated with LibreOffice."""
    sheets, missing = _xlsx_sheets(path.read_bytes())
    if not missing:
        return sheets, ""
    if converter() is not None:
        try:
            done, left = _xlsx_sheets(office_convert(path, "xlsx", ".xlsx"))
        except (ParseError, OSError, subprocess.SubprocessError, ValueError, KeyError):
            done, left = sheets, missing
        if left < missing:
            issue = w("{0} 个公式的结果由 LibreOffice 计算，文件里没有保存", missing - left)
            if left:
                issue += w("；另有 {0} 个只能看到公式", left)
            return done, issue
    return sheets, w("{0} 个公式没有保存计算结果，只能看到公式", missing)


def parse_xlsx(path: Path) -> Parsed:
    """Read every sheet of an Excel workbook, with values and formulas."""
    sheets, issue = _calculated(path)
    parsed = _sheet_blocks(sheets)
    parsed.issue = issue
    return parsed


def sheets_of(path: Path) -> tuple[list[Sheet], str]:
    """Return the cells of a spreadsheet or CSV file and what is wrong with it."""
    actual = sniff(path, path.suffix.casefold())
    if actual in {".xlsx", ".xlsm"}:
        return _calculated(path)
    if actual == ".xls":
        return _xls_sheets(path), ""
    if actual in {".csv", ".tsv"}:
        grid = _csv_grid(path)
        return ([Sheet(path.stem, grid)] if grid else []), ""
    if actual in {".json", ".jsonl"}:
        return [Sheet(n or path.stem, g, start=0) for n, g in _record_lists(_json(path))], ""
    raise ParseError(w("不是表格文件"))


def _empty_results(sheet: Any, columns: int) -> set[tuple[int, int]]:
    """Return the cells whose result was saved and is an empty text."""
    return {
        (r, c)
        for r, row in enumerate(sheet.iter_rows(max_col=columns))
        for c, cell in enumerate(row)
        if cell.value is None and getattr(cell, "data_type", "") == "str"
    }


def _xlsx_sheets(data: bytes) -> tuple[list[Sheet], int]:
    """Read every sheet with values and formulas; also count formulas without a result."""
    from openpyxl import load_workbook

    values = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sources = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    out: list[Sheet] = []
    uncached = 0
    for sheet in values.worksheets:
        sheet.reset_dimensions()
        limit = MAX_SHEET_COLUMNS
        grid = _trim(list(row) for row in sheet.iter_rows(max_col=limit, values_only=True))
        formulas: dict[tuple[int, int], str] = {}
        empty: set[tuple[int, int]] | None = None
        raw = sources[sheet.title]
        raw.reset_dimensions()
        for r, row in enumerate(raw.iter_rows(max_row=len(grid) or 1, max_col=limit)):
            for c, cell in enumerate(row):
                value = cell.value
                if isinstance(value, str) and value.startswith("=") and len(value) > 1:
                    formulas[(r, c)] = value
                    # Files written by scripts have formulas but no cached results.
                    if r < len(grid) and c < len(grid[r]) and grid[r][c] is None:
                        if empty is None:
                            empty = _empty_results(sheet, limit)
                        if (r, c) in empty:
                            continue
                        grid[r][c] = value
                        uncached += 1
        if grid:
            hidden = sheet.sheet_state != "visible"
            out.append(Sheet(sheet.title, grid, formulas, hidden))
    values.close()
    sources.close()
    return out, uncached


def _unlocked(path: Path) -> bytes:
    """Return a workbook, opened with Excel's built-in password if it is only write-protected.

    Excel encrypts such files with a fixed password and opens them without asking.
    """
    import msoffcrypto

    data = path.read_bytes()
    try:
        with path.open("rb") as stream:
            locked = msoffcrypto.OfficeFile(stream)
            if not locked.is_encrypted():
                return data
            out = io.BytesIO()
            locked.load_key(password="VelvetSweatshop")
            locked.decrypt(out)
            return out.getvalue()
    except Exception:  # The library raises many kinds; the reader reports the real problem.
        return data


def _xls_sheets(path: Path) -> list[Sheet]:
    import xlrd

    try:
        book = xlrd.open_workbook(str(path))
    except xlrd.XLRDError:  # Most often an encrypted file.
        book = xlrd.open_workbook(file_contents=_unlocked(path))
    out: list[Sheet] = []
    for sheet in book.sheets():
        rows: list[list[Any]] = []
        for r in range(min(sheet.nrows, MAX_ROWS)):
            row: list[Any] = []
            for cell in sheet.row(r)[:MAX_SHEET_COLUMNS]:
                value = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        value = xlrd.xldate_as_datetime(value, book.datemode)
                    except (ValueError, OverflowError):
                        pass
                row.append(None if value == "" else value)
            rows.append(row)
        out.append(Sheet(sheet.name, _trim(iter(rows))))
    return out


def parse_xls(path: Path) -> Parsed:
    """Read a legacy Excel workbook."""
    return _sheet_blocks(_xls_sheets(path))


def _csv_grid(path: Path) -> list[list[Any]]:
    text = _read(path)
    first = text.split("\n", 1)[0]
    delimiter = max("\t,;|", key=first.count) if first else ","
    csv.field_size_limit(10_000_000)
    rows = csv.reader(io.StringIO(text), delimiter=delimiter)
    return _trim([v or None for v in row] for row in rows)


def parse_csv(path: Path) -> Parsed:
    """Read a CSV or TSV file."""
    grid = _csv_grid(path)
    if not grid:
        return Parsed()
    block, table = table_block(grid, path.stem, "all")
    return Parsed(blocks=[block], tables=[table] if table else [])


# JSON


def _scalar(value: Any) -> bool:
    return not isinstance(value, dict | list)


def _records(items: list[Any]) -> list[list[Any]] | None:
    """Return a grid when a list holds similar, mostly flat objects."""
    if len(items) < 3 or not all(isinstance(x, dict) for x in items):
        return None
    counts = Counter(k for x in items for k in x)
    keys = [k for k, n in counts.items() if n >= 0.5 * len(items)][:MAX_SHEET_COLUMNS]
    if len(keys) < 2:
        return None
    rows: list[list[Any]] = [list(keys)]
    for item in items:
        row = []
        for k in keys:
            v = item.get(k)
            row.append(v if _scalar(v) else json.dumps(v, ensure_ascii=False))
        rows.append(row)
    return rows


def _record_lists(data: Any, name: str = "", depth: int = 0) -> Iterator[tuple[str, list[Any]]]:
    """Yield the lists of similar objects in JSON data as grids, by their place."""
    if isinstance(data, list):
        grid = _records(data)
        if grid is not None:
            yield name, grid
    elif isinstance(data, dict) and depth < 6:
        for key, value in data.items():
            yield from _record_lists(value, f"{name}.{key}".strip("."), depth + 1)


def _json(path: Path) -> Any:
    text = _read(path)
    if path.suffix.casefold() == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return json.loads(text)


def _json_blocks(data: Any, pointer: str, name: str) -> Iterator[tuple[Block, Table | None]]:
    where = f"json:{pointer}" if pointer else "all"
    text = json.dumps(data, ensure_ascii=False, indent=1)
    if estimate_tokens(text) <= JSON_TOKENS:
        yield Block(kind="code", text=text, locator=where, atomic=True, title=name), None
        return
    if isinstance(data, list):
        grid = _records(data)
        if grid is not None:
            yield table_block(grid, name or w("记录"), where)
            return
        sample = json.dumps(data[:20], ensure_ascii=False, indent=1)
        note = w("共 {0} 项，节选：\n{1}", len(data), clip(sample, 2000))
        yield Block(kind="code", text=note, locator=where, atomic=True, title=name), None
        return
    if isinstance(data, dict) and pointer.count("/") < 6:
        small: dict[str, Any] = {}
        large: list[tuple[str, Any]] = []
        for key, value in data.items():
            size = estimate_tokens(json.dumps(value, ensure_ascii=False))
            if size > JSON_TOKENS // 2 and not _scalar(value):
                large.append((key, value))
            else:
                small[key] = value
        if small:
            body = json.dumps(small, ensure_ascii=False, indent=1)
            yield Block(kind="code", text=body, locator=where, title=name), None
        for key, value in large[:200]:
            step = key.replace("~", "~0").replace("/", "~1")
            yield from _json_blocks(value, f"{pointer}/{step}", f"{name}.{key}".strip("."))
        return
    yield Block(kind="code", text=clip(text, 4000), locator=where, atomic=True, title=name), None


def _key_paths(data: Any, prefix: str = "", depth: int = 0) -> Iterator[str]:
    if isinstance(data, dict) and depth < 4:
        for key, value in data.items():
            yield f"{prefix}{key}"
            yield from _key_paths(value, f"{prefix}{key}.", depth + 1)
    elif isinstance(data, list):
        for item in data[:5]:
            yield from _key_paths(item, f"{prefix}[]", depth + 1)


def parse_json(path: Path) -> Parsed:
    """Read JSON or JSON lines."""
    try:
        data = _json(path)
    except (json.JSONDecodeError, RecursionError):
        blocks = list(_markdown(_read(path)))
        return Parsed(blocks=blocks, issue=w("不是合法的 JSON，按纯文本收录"))
    pairs = list(_json_blocks(data, "", ""))
    keys = sorted(set(_key_paths(data)))[:300]
    return Parsed(
        blocks=[b for b, _ in pairs], tables=[t for _, t in pairs if t], meta={"keys": keys}
    )


# Office documents


def parse_docx(path: Path) -> Parsed:
    """Read paragraphs and tables of a Word document in body order."""
    from docx import Document
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(path.read_bytes()))
    blocks: list[Block] = []
    paragraph = table = 0
    for item in doc.iter_inner_content():
        if isinstance(item, Paragraph):
            paragraph += 1
            text = item.text.strip()
            if not text:
                continue
            style = (item.style.name if item.style is not None else "") or ""
            match = re.match(r"(?:heading|标题)\s*(\d)", style, re.I)
            level = int(match.group(1)) if match else 1 if style in {"Title", "标题"} else 0
            if not level and not style.lower().startswith("toc"):
                level = heading_level(text)
                bold = [r for r in item.runs if r.text.strip()]
                if not level and len(text) <= 30 and text[-1] not in "。；，,;：:":
                    level = 3 if bold and all(r.bold for r in bold) else 0
            kind = "heading" if level and len(text) <= 80 else "text"
            blocks.append(
                Block(
                    kind="heading" if kind == "heading" else "text",
                    text=text,
                    level=level if kind == "heading" else 0,
                    locator=f"paragraphs:{paragraph}",
                )
            )
        elif isinstance(item, DocxTable):
            table += 1
            rows = []
            for row in item.rows:
                cells: list[str] = []
                last = None
                for cell in row.cells:
                    # A merged cell is returned once per grid column.
                    cells.append("" if cell._tc is last else cell.text)
                    last = cell._tc
                rows.append(cells)
            body = markdown_table(rows)
            if any(c.strip() for r in rows for c in r):
                blocks.append(Block(kind="table", text=body, locator=f"table:{table}"))
    title = next((b.text for b in blocks if b.kind == "heading"), "") or (
        doc.core_properties.title or ""
    )
    pictures = len(doc.inline_shapes)
    size = sum(len(b.text) for b in blocks)
    if size < 30 and pictures:
        return Parsed(blocks=blocks, title=title, issue=w("内容主要是图片"), needs="vision")
    return Parsed(blocks=blocks, title=title, meta={"pictures": pictures})


def _shape_texts(shapes: Any) -> Iterator[tuple[int, int, str]]:
    for shape in shapes:
        top, left = int(shape.top or 0), int(shape.left or 0)
        if hasattr(shape, "shapes"):
            for _, _, text in _shape_texts(shape.shapes):
                yield top, left, text
            continue
        if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
            yield top, left, shape.text_frame.text.strip()
        if getattr(shape, "has_table", False):
            rows = [[c.text for c in row.cells] for row in shape.table.rows]
            yield top, left, markdown_table(rows)
        if getattr(shape, "has_chart", False):
            chart = shape.chart
            parts = [chart.chart_title.text_frame.text] if chart.has_title else []
            try:
                for plot in chart.plots:
                    names = [text_of(c) for c in plot.categories]
                    rows = [["", *names]]
                    rows += [[s.name, *(text_of(v) for v in s.values)] for s in plot.series]
                    parts.append(markdown_table(rows))
            except (ValueError, KeyError, AttributeError, NotImplementedError):
                pass
            yield top, left, w("图表：") + "\n".join(parts)


def _pictures(shapes: Any) -> int:
    return sum(
        _pictures(s.shapes) if hasattr(s, "shapes") else int(getattr(s, "shape_type", None) == 13)
        for s in shapes
    )


def parse_pptx(path: Path) -> Parsed:
    """Read one block per slide, including tables, charts and notes."""
    from pptx import Presentation

    deck = Presentation(io.BytesIO(path.read_bytes()))
    blocks = []
    vision = []
    for number, slide in enumerate(deck.slides, 1):
        title_shape = slide.shapes.title
        title = " ".join(title_shape.text_frame.text.split()) if title_shape is not None else ""
        texts = [t for _, _, t in sorted(_shape_texts(slide.shapes), key=lambda x: x[:2])]
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                texts.append(w("备注：") + notes)
        body = "\n\n".join(texts)
        if len(body) < 20 and _pictures(slide.shapes):
            vision.append(number)
        if body:
            where = f"slides:{number}"
            name = clip(title or texts[0], 40)
            blocks.append(Block(text=body, locator=where, atomic=True, title=name))
    title = blocks[0].title if blocks else ""
    issue = w("{0} 页以图片为主，文字不全", len(vision)) if vision else ""
    needs = "vision" if vision else ""
    return Parsed(
        blocks=blocks,
        title=title,
        issue=issue,
        needs="vision" if needs else "",
        vision_pages=vision,
        meta={"slides": len(deck.slides)},
    )


# PDF


def _join_lines(lines: list[str]) -> str:
    out = ""
    for line in lines:
        if not out:
            out = line
        elif out.endswith("-") and line[:1].islower():
            out = out[:-1] + line
        elif re.search(f"[{_CJK}]$", out) or re.match(f"[{_CJK}]", line):
            out += line
        else:
            out += " " + line
    return out


def parse_pdf(path: Path) -> Parsed:
    """Read a PDF with pdfium; find headings by font size and numbering."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    pdf = pdfium.PdfDocument(path)
    pages: list[list[tuple[str, float]]] = []
    vision: list[int] = []
    total = len(pdf)
    for index in range(min(total, MAX_PDF_PAGES)):
        page = pdf[index]
        text_page = page.get_textpage()
        text = text_page.get_text_range()
        lines: list[tuple[str, float]] = []
        cursor = 0
        for piece in re.split(r"(\r\n|\n|\r)", text):
            stripped = piece.strip()
            if stripped:
                at = min(cursor + piece.index(stripped), max(text_page.count_chars() - 1, 0))
                size = float(raw.FPDFText_GetFontSize(text_page.raw, at))
                clean = stripped.replace("\ufffe", "-").replace("\x00", "")
                lines.append((clean, round(size, 1)))
            cursor += len(piece)
        if sum(len(t) for t, _ in lines) < 20:
            images = page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3)
            if any(True for _ in images):
                vision.append(index + 1)
        pages.append(lines)
        text_page.close()
        page.close()
    pdf.close()

    # Drop running headers and footers: edge lines repeated on most pages.
    def mask(line: str) -> str:
        return re.sub(r"\d+", "#", line)

    edges = Counter(mask(t) for lines in pages for t in {x for x, _ in (*lines[:2], *lines[-2:])})
    repeated = {t for t, n in edges.items() if len(pages) >= 4 and n > 0.5 * len(pages)}
    sizes: Counter[float] = Counter()
    for lines in pages:
        for text, size in lines:
            sizes[size] += len(text)
    body = sizes.most_common(1)[0][0] if sizes else 0.0
    # A size that carries much of the text is body text, even when small print in
    # tables is more common; headings are rare.
    total_chars = sum(sizes.values())
    larger = sorted(
        (s for s, n in sizes.items() if body and s >= 1.15 * body and n <= 0.1 * total_chars),
        reverse=True,
    )

    blocks: list[Block] = []
    for number, lines in enumerate(pages, 1):
        where = f"pages:{number}"
        edge = {0, 1, len(lines) - 2, len(lines) - 1}
        buffer: list[str] = []

        def flush(place: str = where, held: list[str] = buffer) -> None:
            if held:
                blocks.append(Block(text=_join_lines(held), locator=place))
                held.clear()

        for i, (text, size) in enumerate(lines):
            if i in edge and (mask(text) in repeated or re.fullmatch(r"[-—\s]*\d+[-—\s]*", text)):
                continue
            level = heading_level(text)
            if not level and size in larger and 2 <= len(text) <= 60:
                level = min(larger.index(size) + 1, 4) if re.search(r"[^\W\d]", text) else 0
            if level:
                flush()
                previous = blocks[-1] if blocks else None
                same = previous and previous.kind == "heading" and previous.locator == where
                if same and previous and previous.level == level and len(previous.text) < 40:
                    if not heading_level(text):
                        previous.text = _join_lines([previous.text, text])
                        continue
                blocks.append(Block(kind="heading", text=text, level=level, locator=where))
                continue
            buffer.append(text)
            if re.search(r"[。.!?！？:：；;]$", text) and sum(map(len, buffer)) > 200:
                flush()
        flush()
    title = next((b.text for b in blocks if b.kind == "heading"), "")
    issue = ""
    if vision:
        issue = w("{0} / {1} 页是扫描图，没有文字", len(vision), total)
    elif total > MAX_PDF_PAGES:
        issue = w("只收录前 {0} 页", MAX_PDF_PAGES)
    return Parsed(
        blocks=blocks,
        title=title,
        issue=issue,
        needs="vision" if vision else "",
        vision_pages=vision,
        meta={"pages": total},
    )


# HTML and mail


def _html_blocks(source: str) -> list[Block]:
    from lxml import html

    if not source.strip():
        return []
    # lxml refuses str input that carries an encoding declaration.
    tree = html.fromstring(source.encode("utf-8"), parser=html.HTMLParser(encoding="utf-8"))
    for node in list(tree.iter("script", "style", "noscript", "template", "svg")):
        node.drop_tree()
    blocks: list[Block] = []
    leaf = {"p", "li", "blockquote", "pre", "dt", "dd", "td", "th", "div", "section", "article"}
    block_tags = leaf | {"ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6"}
    for node in tree.iter():
        tag = node.tag if isinstance(node.tag, str) else ""
        if any(p.tag == "table" for p in node.iterancestors()):
            continue
        if re.fullmatch(r"h[1-6]", tag):
            text = " ".join(node.text_content().split())
            if text:
                blocks.append(Block(kind="heading", text=text, level=int(tag[1])))
        elif tag == "table":
            rows = [
                [" ".join(c.text_content().split()) for c in tr.xpath("./td|./th")]
                for tr in node.iter("tr")
            ]
            rows = [r for r in rows if any(r)]
            if rows:
                blocks.append(Block(kind="table", text=markdown_table(rows)))
        elif tag in leaf or tag == "body":
            nested = any(c.tag in block_tags for c in node.iterdescendants())
            parts = (
                [node.text or "", *(c.tail or "" for c in node)]
                if nested
                else [node.text_content()]
            )
            text = " ".join(" ".join(parts).split())
            if text:
                blocks.append(Block(text=text))
    return blocks


def parse_html(path: Path) -> Parsed:
    """Read headings, paragraphs and tables of a web page."""
    blocks = _html_blocks(_read(path))
    title = next((b.text for b in blocks if b.kind == "heading"), "")
    return Parsed(blocks=blocks, title=title)


def parse_mail(path: Path) -> Parsed:
    """Read headers, body and attachment names of a mail message."""
    message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    names = {
        "subject": w("主题"),
        "from": w("发件人"),
        "to": w("收件人"),
        "cc": w("抄送"),
        "date": w("日期"),
    }
    head = [w("{0}：{1}", label, message[key]) for key, label in names.items() if message[key]]
    files = [a.get_filename() or w("未命名") for a in message.iter_attachments()]
    if files:
        head.append(w("附件：") + w("、").join(files))
    blocks = [Block(text="\n".join(head))] if head else []
    body = message.get_body(preferencelist=("plain", "html"))
    if body is not None:
        try:
            content = str(body.get_content())
        except (LookupError, UnicodeError):
            content = decode(bytes(body.get_payload(decode=True) or b""))
        if body.get_content_type() == "text/html":
            blocks += _html_blocks(content)
        else:
            blocks += [Block(text=b.text) for b in _markdown(content)]
    subject = str(message["subject"] or "")
    issue = w("有 {0} 个附件未解析", len(files)) if files else ""
    return Parsed(blocks=blocks, title=subject, issue=issue)


# Dispatch


def converter() -> str | None:
    """Return the LibreOffice command, if it is installed."""
    return shutil.which("soffice") or shutil.which("libreoffice")


def office_convert(path: Path, target: str, suffix: str = "") -> bytes:
    """Convert a file with LibreOffice; *suffix* corrects a wrong extension."""
    tool = converter()
    if tool is None:
        raise ParseError(w("没有安装 LibreOffice"))
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as inputs:
        # A neutral name: the output must not depend on odd characters in the original one.
        source = Path(inputs) / f"input{suffix or path.suffix}"
        shutil.copyfile(path, source)
        profile = f"-env:UserInstallation=file://{folder}/profile"
        command = [tool, profile, "--headless", "--convert-to", target, "--outdir", folder]
        command.append(str(source))
        done = subprocess.run(command, capture_output=True, timeout=100, check=False)
        output = Path(folder) / f"input.{target}"
        if done.returncode or not output.is_file():
            raise ParseError(w("LibreOffice 转换失败"))
        return output.read_bytes()


def _convert(path: Path, word: bool) -> Parsed:
    """Convert a legacy Word or PowerPoint file with LibreOffice when it is installed."""
    if converter() is None:
        return Parsed(issue=w("旧版 Office 格式，需要安装 LibreOffice 才能读取"), needs="convert")
    target = "docx" if word else "pptx"
    data = office_convert(path, target, ".doc" if word else ".ppt")
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / f"output.{target}"
        output.write_bytes(data)
        return parse_docx(output) if word else parse_pptx(output)


#: Main stream of each legacy Office format.
OLE_STREAMS = {".ppt": "PowerPoint Document", ".doc": "WordDocument", ".xls": "Workbook"}


def sniff(path: Path, suffix: str) -> str:
    """Correct an Office extension that does not match the file signature."""
    if suffix not in OFFICE | {".pdf"}:
        return suffix
    with path.open("rb") as stream:
        head = stream.read(2048)
    if head.startswith(b"%PDF") or b"%PDF-" in head[:1024]:
        return ".pdf"
    if head.startswith(b"PK"):
        import zipfile

        try:
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
        except zipfile.BadZipFile as error:
            raise ParseError(w("文件已损坏")) from error
        for folder, kind in (("word/", ".docx"), ("xl/", ".xlsx"), ("ppt/", ".pptx")):
            if any(n.startswith(folder) for n in names):
                return kind
        raise ParseError(w("压缩包内不是 Office 文档"))
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        legacy = {".docx": ".doc", ".xlsx": ".xls", ".xlsm": ".xls", ".pptx": ".ppt"}
        expected = legacy.get(suffix, suffix)
        # The container lists its streams by name. Another kind counts only without the
        # expected stream, because documents may embed each other.
        data = path.read_bytes()
        found = [k for k, name in OLE_STREAMS.items() if name.encode("utf-16-le") in data]
        return expected if expected in found or not found else found[0]
    if b"\x00" in head:
        raise ParseError(w("文件内容与扩展名不符，无法识别"))
    lowered = head.lstrip().lower()
    if lowered.startswith((b"<html", b"<!doctype html", b"<table", b"<meta")):
        return ".html"
    if suffix in {".xls", ".xlsx"}:
        return ".csv"
    return ".txt"


def parse(path: Path, suffix: str | None = None) -> Parsed:
    """Parse one file, choosing the reader by extension and file signature."""
    suffix = (suffix or path.suffix).casefold()
    if suffix in IMAGE:
        return Parsed(issue=w("图片，需要视觉模型读取"), needs="vision", vision_pages=[1])
    if suffix in AUDIO:
        return Parsed(issue=w("音视频，需要转写"), needs="audio")
    actual = sniff(path, suffix)
    readers: dict[str, Callable[[Path], Parsed]] = {
        ".xlsx": parse_xlsx,
        ".xlsm": parse_xlsx,
        ".xls": parse_xls,
        ".csv": parse_csv,
        ".tsv": parse_csv,
        ".json": parse_json,
        ".jsonl": parse_json,
        ".docx": parse_docx,
        ".pptx": parse_pptx,
        ".doc": lambda p: _convert(p, word=True),
        ".ppt": lambda p: _convert(p, word=False),
        ".pdf": parse_pdf,
        ".html": parse_html,
        ".htm": parse_html,
        ".eml": parse_mail,
        ".ipynb": parse_notebook,
    }
    if actual in readers:
        parsed = readers[actual](path)
    elif actual in CODE:
        parsed = parse_code(path)
    elif actual in TEXT:
        parsed = parse_text(path)
    else:
        raise ParseError(w("不支持的格式 {0}", suffix))
    if actual != suffix:
        note = w("扩展名是 {0}，实际内容是 {1}", suffix, actual)
        parsed.issue = w("{0}；{1}", parsed.issue, note) if parsed.issue else note
        parsed.meta["actual"] = actual
    if not parsed.blocks and not parsed.issue:
        parsed.issue = w("没有可读取的文字")
    return parsed
