"""Find table regions in a cell grid and describe their columns.

Rows are never copied into the graph. A large table is represented by its
column statistics and a few sample rows; a small one is kept whole.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

from ..i18n import w
from ..locate import markdown_table
from ..text import clip, estimate_tokens
from .blocks import Block, Column, Table
from .sketch import sketch

Grid = Sequence[Sequence[Any]]

MAX_COLUMNS = 80
SAMPLE_ROWS = 5
SMALL_TABLE_TOKENS = 800
MAX_VALUES = 12
CELL_CHARS = 160
#: Rows a header may take, and the size of what may stand above a table as its context.
MAX_HEADER = 3
CONTEXT_ROWS = 3
CONTEXT_CELLS = 12
_LABELLED = re.compile(r"[^：:\d]{1,12}[：:]\s*\S")
_NUMBER = re.compile(r"^[-+]?[¥$€]?\d{1,3}(,\d{3})+(\.\d+)?%?$|^[-+]?[¥$€]?\d+(\.\d+)?%?$")
_DATE = re.compile(r"^\d{4}[-/.年]\d{1,2}([-/.月]\d{1,2}日?|月)?([ T]\d{1,2}:\d{2}(:\d{2})?)?$")


def text_of(value: Any) -> str:
    """Render a cell the way a person would read it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return w("是") if value else w("否")
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else f"{value:.10g}"
    if isinstance(value, dt.datetime):
        plain = value.time() == dt.time(0)
        return value.date().isoformat() if plain else value.isoformat(" ", "minutes")
    return " ".join(str(value).split())


def kind_of_value(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return "date"
    text = text_of(value)
    # Leading zeros and very long digit runs are codes, not quantities.
    if _NUMBER.match(text) and not re.match(r"^0\d|^\d{12,}$", text):
        return "number"
    return "date" if _DATE.match(text) else "text"


def _as_number(value: Any) -> float | None:
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(re.sub(r"[,¥$€%]", "", text_of(value)))
    except ValueError:
        return None


def _filled(row: Sequence[Any]) -> list[int]:
    return [i for i, v in enumerate(row) if text_of(v)]


def _is_header(row: Sequence[Any], width: int, following: Sequence[Any] | None) -> bool:
    """Whether a row looks like column names rather than data or a title."""
    cells = [v for v in row if text_of(v)]
    if len(cells) < 2 or len(cells) < 0.6 * width:
        return False
    if any(len(text_of(v)) > 40 for v in cells):
        return False
    names = [text_of(v) for v in cells]
    if len(set(names)) < 0.8 * len(names):
        return False
    # "部门：… 单位：万元" tells about the table, it does not name its columns.
    if 2 * sum(bool(_LABELLED.match(v)) for v in names) >= len(names):
        return False
    texts = sum(kind_of_value(v) == "text" for v in cells)
    if texts >= 0.8 * len(cells):
        return True
    # Years or months as column names: numeric headers over a text first column.
    return (
        bool(following)
        and kind_of_value(cells[0]) == "text"
        and texts >= 1
        and len(cells) >= 3
        and all(kind_of_value(v) != "number" or 1900 <= (_as_number(v) or 0) <= 2100 for v in cells)
    )


def regions(grid: Grid) -> list[tuple[int, int, int, int]]:
    """Split a sheet at blank rows into (top, bottom, left, right), all inclusive.

    A blank row inside one table does not split it: the lower part is joined
    back when it spans the same columns and does not start with a header.
    """
    spans: list[list[int]] = []
    start: int | None = None
    for i in range(len(grid) + 1):
        blank = i == len(grid) or not _filled(grid[i])
        if blank and start is not None:
            cols = [c for row in grid[start:i] for c in _filled(row)]
            spans.append([start, i - 1, min(cols), max(cols)])
            start = None
        elif not blank and start is None:
            start = i
    out: list[list[int]] = []
    for span in spans:
        if out:
            prev = out[-1]
            same = span[2] >= prev[2] and span[3] <= prev[3] and prev[1] > prev[0]
            row = grid[span[0]][prev[2] : prev[3] + 1]
            wide = len(_filled(row)) >= 2
            if same and wide and not _is_header(row, prev[3] - prev[2] + 1, None):
                prev[1] = span[1]
                continue
        out.append(span)
    return [(a, b, c, d) for a, b, c, d in out]


def header_row(rows: Grid, width: int) -> int | None:
    """Return the index of the row with the column names, looked for in the first six."""
    return next(
        (
            i
            for i in range(min(6, len(rows) - 1))
            if _is_header(rows[i], width, rows[i + 1] if i + 1 < len(rows) else None)
        ),
        None,
    )


def _groups(upper: Sequence[Any], lower: Sequence[Any], width: int) -> list[str] | None:
    """Join two header rows of merged cells, or return None if they are not such a pair.

    A name of the upper row stands over the empty cells to its right. Below it there must
    be at least two names, or none at all; a row of data does not keep to that.
    """

    def cell(row: Sequence[Any], i: int) -> str:
        return text_of(row[i]) if i < len(row) else ""

    over = [cell(upper, i) for i in range(width)]
    under = [cell(lower, i) for i in range(width)]
    filled = [i for i in range(width) if under[i]]
    if not filled or any(
        len(under[i]) > 40 or kind_of_value(lower[i]) != "text" or under[i].startswith("=")
        for i in filled
    ):
        return None
    out = [a or b for a, b in zip(over, under, strict=True)]
    starts = [i for i in range(width) if over[i]]
    joined = False
    for start, end in zip(starts, [*starts[1:], width], strict=True):
        parts = [i for i in range(start, end) if under[i]]
        if not parts:
            continue
        if len(parts) < 2 and under[start]:
            return None
        # The last name may have only empty columns after it that belong to nobody.
        if under[start] or len(parts) >= 1:
            for i in parts:
                out[i] = f"{over[start]}/{under[i]}"
            joined = True
    return out if joined else None


def header(rows: Grid, width: int) -> tuple[int, int, list[str]] | None:
    """Return the first and the last header row and the column names they give together.

    Forms often have headers of two or three rows: "金额" over "单价" and "合价" becomes
    "金额/单价" and "金额/合价".
    """
    found = header_row(rows, width)
    if found is None:
        return None
    first = last = found
    names = [text_of(v) for v in rows[found][:width]]
    names += [""] * (width - len(names))
    while last - first < MAX_HEADER - 1 and last + 2 < len(rows) and not all(names):
        below = _groups(names, rows[last + 1], width)
        if below is None:
            break
        names, last = below, last + 1
    if first and last - first < MAX_HEADER - 1:
        top = [text_of(v) for v in rows[first - 1][:width]]
        named = [v for v in top if v]
        # A title or a line such as "部门：… 单位：万元" is not a level of the header.
        if len(named) >= 2 and not any(re.search("[：:]|^[=☐□]", v) or len(v) > 20 for v in named):
            above = _groups(rows[first - 1], names, width)
            if above is not None:
                names, first = above, first - 1
    return first, last, names


def context(grid: Grid, spans: Sequence[tuple[int, int, int, int]], index: int) -> str:
    """Return a few cells that stand alone above a table, such as its period or customer."""
    if not index:
        return ""
    top, bottom, left, right = spans[index - 1]
    rows = [row[left : right + 1] for row in grid[top : bottom + 1]]
    cells = [text_of(v) for row in rows for v in row if text_of(v)]
    if len(rows) > CONTEXT_ROWS or len(cells) > CONTEXT_CELLS:
        return ""
    if header_row(rows, right - left + 1) is not None:
        return ""
    return clip(" ".join(dict.fromkeys(cells)), 160)


def _column(name: str, values: list[Any], formula: str) -> Column:
    present = [v for v in values if text_of(v)]
    texts = [text_of(v) for v in present]
    counts = Counter(texts)
    kinds = Counter(kind_of_value(v) for v in present)
    kind = "text"
    if kinds:
        top, hits = kinds.most_common(1)[0]
        kind = top if hits >= 0.9 * len(present) else "mixed" if len(kinds) > 1 else top
    column = Column(
        name=clip(name, 60),
        type=kind,
        filled=round(len(present) / len(values), 3) if values else 0.0,
        distinct=len(counts),
        unique=len(present) == len(values) >= 3 and len(counts) == len(values),
        formula=clip(formula, 200),
    )
    if kind == "number":
        numbers = [n for n in map(_as_number, present) if n is not None]
        if numbers:
            column.low, column.high = text_of(min(numbers)), text_of(max(numbers))
    elif kind == "date" and texts:
        column.low, column.high = min(texts), max(texts)
    repeated = len(counts) <= MAX_VALUES and len(present) > len(counts)
    if kind in {"text", "bool", "mixed"} and repeated:
        column.values = [clip(v, 30) for v, _ in counts.most_common(MAX_VALUES)]
    return column


def _describe(table: Table) -> str:
    labels = {
        "number": w("数值"),
        "date": w("日期"),
        "bool": w("是否"),
        "text": w("文本"),
        "mixed": w("混合"),
    }
    lines = [w("共 {0} 行数据，{1} 列。", table.rows, len(table.columns))]
    for c in table.columns:
        facts = [labels.get(c.type, c.type)]
        if c.filled < 1:
            facts.append(w("填写率 {0:.0%}", c.filled))
        if c.unique:
            facts.append(w("每行不同"))
        if c.low:
            facts.append(
                w("{0} 至 {1}", c.low, c.high) if c.low != c.high else w("均为 {0}", c.low)
            )
        if c.values:
            facts.append(w("取值：") + w("、").join(c.values))
        if c.formula:
            facts.append(w("公式：{0}", c.formula))
        lines.append(w("- {0}：", c.name) + w("，").join(facts))
    return "\n".join(lines)


def table_block(
    rows: Grid,
    name: str,
    locator: str,
    *,
    first_row: int = 1,
    formulas: dict[int, str] | None = None,
    note: str = "",
    known: bool = False,
) -> tuple[Block, Table | None]:
    """Turn one region into an atomic block, with statistics when it has a header.

    With *known*, the first row certainly holds the names of the columns.
    """
    width = max((len(r) for r in rows), default=0)
    levels = (0, 0, [text_of(v) for v in rows[0]]) if known else header(rows, width)
    top, head = (levels[0], levels[1]) if levels else (None, None)
    # Many rows of numbers or formulas without a header are still data, not a form.
    if head is None and len(rows) > 30:
        cells = [v for r in rows for v in r if text_of(v)]
        plain = sum(kind_of_value(v) == "text" and not text_of(v).startswith("=") for v in cells)
        headless = plain <= 0.6 * len(cells)
    else:
        headless = False
    shown = [[clip(text_of(v), CELL_CHARS) for v in r[:MAX_COLUMNS]] for r in rows[:400]]
    caption: list[str] = []
    table: Table | None = None
    if head is not None or headless:
        for row in rows[: top or 0]:
            text = " ".join(dict.fromkeys(text_of(v) for v in row if text_of(v)))
            if text:
                caption.append(text)
        names = levels[2] if levels else []
        body = [r for r in rows[0 if head is None else head + 1 :] if _filled(r)]
        columns = []
        for i in range(min(width, MAX_COLUMNS)):
            values = [r[i] if i < len(r) else None for r in body]
            label = names[i] if i < len(names) else ""
            if not label and not any(text_of(v) for v in values):
                continue
            columns.append(
                _column(label or w("第{0}列", i + 1), values, (formulas or {}).get(i, ""))
            )
        hashes, distinct = sketch("\x1f".join(text_of(v) for v in r) for r in body)
        table = Table(
            row_hashes=hashes,
            distinct_rows=distinct,
            name=name,
            locator=locator,
            rows=len(body),
            header_row=None if head is None else first_row + head,
            columns=columns,
        )
        shown = shown[top or 0 :]
    whole = markdown_table(shown)
    prefix = [*caption, *([note] if note else [])]
    if len(rows) <= 400 and estimate_tokens(whole) <= SMALL_TABLE_TOKENS:
        parts = [*prefix, whole]
        used = [f"{c.name} = {c.formula}" for c in table.columns if c.formula] if table else []
        if used:
            parts.append(w("公式：") + w("；").join(used))
    elif table is not None:
        extra = 1 if head is None or top is None else head - top + 1
        sample = markdown_table(shown[: SAMPLE_ROWS + extra])
        parts = [*prefix, _describe(table), w("前 {0} 行：", SAMPLE_ROWS), sample]
    else:
        # A form or free layout: keep the text of the first rows, without empty cells.
        lines = [" | ".join(v for v in r if v) for r in shown]
        parts = [*prefix, "\n".join(x for x in lines if x)]
        if len(rows) > 400:
            parts.append(w("（共 {0} 行，只收录前 400 行）", len(rows)))
    text = "\n\n".join(p for p in parts if p)
    return Block(kind="table", text=text, locator=locator, atomic=True, title=name), table
