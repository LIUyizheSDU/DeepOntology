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
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .build.parsers import Sheet, sheets_of
from .build.tables import context, header, regions, text_of
from .i18n import w
from .text import clip

SUFFIXES = {".xlsx", ".xlsm", ".xls", ".csv", ".tsv"}
#: Lists of similar objects in these files can be queried, but are shown as they are.
RECORDS = {".json", ".jsonl"}
SECONDS = 15.0
MAX_RESULT = 2000
#: Files of one query, and their size together.
MAX_FILES = 60
MAX_BYTES = 120_000_000
#: SQLite joins at most this many tables in one view.
MAX_UNION = 500
_AMOUNT = re.compile(r"[-+]?[¥￥$€]?\s?\d{1,3}(,\d{3})+(\.\d+)?|[-+]?(0|[1-9]\d{0,10})(\.\d+)?")


def row_column() -> str:
    """Name the column with the row number in the file, by which a result can be traced."""
    return w("行号")


def file_column() -> str:
    """Name the column with the file of a row, when several files are queried together."""
    return w("来源文件")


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
    #: Path of the file, when several are queried together.
    file: str = ""

    @property
    def formulas(self) -> dict[tuple[int, int], str]:
        """Return the formulas inside the region by row and column of the sheet."""
        right = self.left + len(self.columns)
        return {
            (r, c): f
            for (r, c), f in self.sheet.formulas.items()
            if self.top <= r <= self.bottom and self.left <= c < right
        }

    @property
    def rows(self) -> int:
        """Return the number of data rows."""
        return self.bottom - self.first + 1


def _value(value: Any) -> Any:
    """Turn a cell into something SQL can compare and add up."""
    if isinstance(value, int) and not -(2**63) <= value < 2**63:
        return str(value)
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


def _names(cells: list[Any], width: int, *taken: str) -> list[str]:
    out: list[str] = []
    seen = {x.casefold() for x in (row_column(), *taken)}
    for i in range(width):
        base = clip(text_of(cells[i]) if i < len(cells) else "", 60).replace('"', "'")
        base = base or w("第{0}列", i + 1)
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
            yield [r + t.sheet.start, *map(_value, cells), *[None] * (width - len(cells))]


def _allow(action: int, *_: Any) -> int:
    allowed = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE,
    }
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


class Queries:
    """Tables loaded into one database in memory that can only be read."""

    def __init__(self, tables: list[Region]) -> None:
        self.regions = tables
        self._db: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    def _load(self, db: sqlite3.Connection) -> None:
        for t in self.regions:
            extra = [row_column(), file_column()] if t.file else [row_column()]
            names = ", ".join(f'"{c}"' for c in [*extra, *t.columns])
            db.execute(f'CREATE TABLE "{t.name}" ({names})')
            marks = ",".join("?" * (len(t.columns) + len(extra)))
            rows = ([r[0], t.file, *r[1:]] if t.file else r for r in _records(t))
            db.executemany(f'INSERT INTO "{t.name}" VALUES ({marks})', rows)

    def _connect(self) -> sqlite3.Connection:
        if self._db is None:
            db = sqlite3.connect(":memory:", check_same_thread=False)
            self._load(db)
            db.commit()
            db.set_authorizer(_allow)
            self._db = db
        return self._db

    def query(self, sql: str, end: float = 0.0) -> tuple[list[str], list[tuple[Any, ...]], bool]:
        """Run one SELECT; return column names, rows and whether rows were left out.

        Several statements of one call share the time until *end*.
        """
        with self._lock:
            db = self._connect()
            end = end or time.monotonic() + SECONDS
            db.set_progress_handler(lambda: int(time.monotonic() > end), 10_000)
            try:
                cursor = db.execute(sql.strip().rstrip(";；"))
                rows = cursor.fetchmany(MAX_RESULT + 1)
            except (sqlite3.Error, sqlite3.Warning) as error:
                text = str(error)
                if "interrupted" in text:
                    text = w("查询超过 {0:.0f} 秒", SECONDS)
                elif "not authorized" in text or "prohibited" in text:
                    text = w("只允许 SELECT 查询")
                elif "ambiguous column" in text:
                    column = text.rsplit(" ", 1)[-1]
                    text = w("不止一个表有「{0}」这一列，请写明是哪个表的，如 t1.{0}", column)
                raise TableError(text) from error
            finally:
                db.set_progress_handler(None, 0)
            names = [d[0] for d in cursor.description or []]
        return names, rows[:MAX_RESULT], len(rows) > MAX_RESULT


def statements(sql: str) -> list[str]:
    """Split a text into statements that end with a semicolon at the end of a line."""
    out: list[str] = []
    current = ""
    for line in sql.splitlines(keepends=True):
        current += line
        if line.rstrip().endswith(";") and sqlite3.complete_statement(current):
            out.append(current.strip())
            current = ""
    return [x for x in [*out, current.strip()] if x.strip(";； \n")]


class Tables(Queries):
    """The tables of one file, or of the sheets a map has kept of it."""

    def __init__(self, path: Path | None, kept: list[Sheet] | None = None) -> None:
        self.sheets, self.issue = sheets_of(path) if path else (kept or [], "")
        super().__init__([])
        for sheet in self.sheets:
            if sheet.known:
                names = _names(sheet.grid[0], len(sheet.grid[0]))
                name, bottom = f"t{len(self.regions) + 1}", len(sheet.grid) - 1
                self.regions.append(Region(name, sheet, 0, bottom, 0, names, 1, True))
                continue
            title = ""
            spans = regions(sheet.grid)
            for i, (top, bottom, left, right) in enumerate(spans):
                rows = [r[left : right + 1] for r in sheet.grid[top : bottom + 1]]
                cells = [text_of(v) for r in rows for v in r if text_of(v)]
                if len(cells) <= 2 and bottom - top <= 1 and i + 1 < len(spans):
                    title = " ".join(cells)
                    continue
                width = right - left + 1
                found = header(rows, width)
                first, head = (found[0], found[1]) if found else (0, None)
                names = _names([*found[2]] if found else [], width)
                above = [text_of(v) for r in rows[:first] for v in r if text_of(v)]
                title = title or context(sheet.grid, spans, i)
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


class Joined(Queries):
    """The tables of several files, numbered through, each row with its file.

    Tables with the same columns are also offered as one view. It is never used
    unasked, because files of one kind may repeat rows of each other.
    """

    def __init__(self, files: list[tuple[str, Tables]]) -> None:
        tables: list[Region] = []
        for path, found in files:
            for t in found.regions:
                columns = _names([*t.columns], len(t.columns), file_column())
                name = f"t{len(tables) + 1}"
                tables.append(replace(t, name=name, file=path, columns=columns))
        super().__init__(tables)
        alike: dict[tuple[str, ...], list[Region]] = {}
        for t in tables:
            if t.named:
                alike.setdefault(tuple(t.columns), []).append(t)
        #: Name of each view and its tables.
        groups = [g for g in alike.values() if 1 < len(g) <= MAX_UNION]
        self.views = [(f"u{i}", group) for i, group in enumerate(groups, 1)]
        self.repeated: dict[str, int] = {}

    def _load(self, db: sqlite3.Connection) -> None:
        super()._load(db)
        for name, group in self.views:
            columns = ", ".join(f'"{c}"' for c in group[0].columns)
            parts = [
                f'SELECT "{row_column()}", "{file_column()}", {columns} FROM "{t.name}"'
                for t in group
            ]
            db.execute(f'CREATE VIEW "{name}" AS ' + " UNION ALL ".join(parts))
            found = db.execute(
                f'SELECT COALESCE(SUM(n - 1), 0) FROM (SELECT COUNT(DISTINCT "{file_column()}") n '
                f'FROM "{name}" GROUP BY {columns})'
            ).fetchone()
            self.repeated[name] = int(found[0])

    def overlap(self) -> dict[str, int]:
        """Return for each view how many rows stand in more than one file."""
        with self._lock:
            self._connect()
        return self.repeated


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
