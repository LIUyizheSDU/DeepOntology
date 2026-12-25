"""Answer questions about spreadsheets with SQL, without handing over every row.

Each table region of a workbook becomes one SQLite table in memory. The original
file is only read. Statements are limited to reading, in time and in size.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .build.parsers import Sheet, sheets_of
from .build.tables import header_row, regions, text_of
from .text import clip

SUFFIXES = {".xlsx", ".xlsm", ".xls", ".csv", ".tsv"}
#: Original row number, so that a result can be traced and edited in the file.
ROW = "行号"
SECONDS = 15.0
MAX_RESULT = 2000
_AMOUNT = re.compile(r"[-+]?[¥￥$€]?\s?\d{1,3}(,\d{3})+(\.\d+)?|[-+]?(0|[1-9]\d{0,10})(\.\d+)?")


class TableError(ValueError):
    """A question about a table that cannot be answered, with a hint."""


@dataclass
class Region:
    """One table inside a sheet; rows and columns count from 0."""

    name: str
    sheet: Sheet
    top: int
    bottom: int
    left: int
    columns: list[str]
    #: Index of the first data row; the row above holds the names if ``named``.
    first: int
    named: bool
    title: str = ""

    @property
    def rows(self) -> int:
        """Return the number of data rows."""
        return self.bottom - self.first + 1


def _value(value: Any) -> Any:
    """Turn a cell into something SQL can compare and add up."""
    if value is None or isinstance(value, int | float) and not isinstance(value, bool):
        return value
    if isinstance(value, bool | dt.datetime | dt.date | dt.time):
        return text_of(value)
    text = str(value).strip()
    # Codes such as 007 stay text, and so do percentages.
    if _AMOUNT.fullmatch(text):
        number = float(re.sub(r"[,¥￥$€\s]", "", text))
        return int(number) if number.is_integer() else number
    return text or None


def _names(cells: list[Any], width: int) -> list[str]:
    out: list[str] = []
    seen = {ROW.casefold()}
    for i in range(width):
        base = clip(text_of(cells[i]) if i < len(cells) else "", 60).replace('"', "'")
        base = base or f"第{i + 1}列"
        name, n = base, 1
        while name.casefold() in seen:
            n += 1
            name = f"{base}_{n}"
        seen.add(name.casefold())
        out.append(name)
    return out


def _records(t: Region) -> Iterator[list[Any]]:
    """Yield the data rows of a region, blank ones left out."""
    width = len(t.columns)
    for r in range(t.first, t.bottom + 1):
        cells = t.sheet.grid[r][t.left : t.left + width]
        if any(text_of(v) for v in cells):
            yield [r + 1, *map(_value, cells), *[None] * (width - len(cells))]


def _allow(action: int, *_: Any) -> int:
    allowed = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE,
    }
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


class Tables:
    """The tables of one file."""

    def __init__(self, path: Path) -> None:
        self.sheets, self.issue = sheets_of(path)
        self.regions: list[Region] = []
        for sheet in self.sheets:
            title = ""
            spans = regions(sheet.grid)
            for i, (top, bottom, left, right) in enumerate(spans):
                rows = [r[left : right + 1] for r in sheet.grid[top : bottom + 1]]
                cells = [text_of(v) for r in rows for v in r if text_of(v)]
                if len(cells) <= 2 and bottom - top <= 1 and i + 1 < len(spans):
                    title = " ".join(cells)
                    continue
                width = right - left + 1
                head = header_row(rows, width)
                names = _names(rows[head] if head is not None else [], width)
                above = [text_of(v) for r in rows[: head or 0] for v in r if text_of(v)]
                self.regions.append(
                    Region(
                        name=f"t{len(self.regions) + 1}",
                        sheet=sheet,
                        top=top,
                        bottom=bottom,
                        left=left,
                        columns=names,
                        first=top + (0 if head is None else head + 1),
                        named=head is not None,
                        title=clip(" ".join(dict.fromkeys([title, *above])).strip(), 120),
                    )
                )
                title = ""
        self._db: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        if self._db is not None:
            return self._db
        db = sqlite3.connect(":memory:", check_same_thread=False)
        for t in self.regions:
            names = ", ".join(f'"{c}"' for c in [ROW, *t.columns])
            db.execute(f'CREATE TABLE "{t.name}" ({names})')
            marks = ",".join("?" * (len(t.columns) + 1))
            db.executemany(f'INSERT INTO "{t.name}" VALUES ({marks})', _records(t))
        db.commit()
        db.set_authorizer(_allow)
        self._db = db
        return db

    def query(self, sql: str) -> tuple[list[str], list[tuple[Any, ...]], bool]:
        """Run one SELECT; return column names, rows and whether rows were left out."""
        with self._lock:
            db = self._connect()
            end = time.monotonic() + SECONDS
            db.set_progress_handler(lambda: int(time.monotonic() > end), 10_000)
            try:
                cursor = db.execute(sql.strip().rstrip(";；"))
                rows = cursor.fetchmany(MAX_RESULT + 1)
            except (sqlite3.Error, sqlite3.Warning) as error:
                text = str(error)
                if "interrupted" in text:
                    text = f"查询超过 {SECONDS:.0f} 秒"
                elif "not authorized" in text or "prohibited" in text:
                    text = "只允许 SELECT 查询"
                raise TableError(text) from error
            finally:
                db.set_progress_handler(None, 0)
            names = [d[0] for d in cursor.description or []]
        return names, rows[:MAX_RESULT], len(rows) > MAX_RESULT


_cache: OrderedDict[tuple[str, int, int], Tables] = OrderedDict()
_cache_lock = threading.Lock()
MAX_OPEN = 6


def open_tables(path: Path) -> Tables:
    """Load a file, or return it from memory while it has not changed."""
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _cache_lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    tables = Tables(path)
    with _cache_lock:
        _cache[key] = tables
        while len(_cache) > MAX_OPEN:
            _cache.popitem(last=False)
    return tables
