"""Show workspace files by path: text, tables that can be queried, or what a folder holds."""

from __future__ import annotations

import difflib
import re
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any

from .build.formulas import filled
from .build.inventory import scan
from .build.parsers import Sheet
from .build.tables import text_of
from .i18n import w
from .listing import Listing, clean, is_pattern
from .locate import LocatorError, markdown_table, safe_path
from .model import normalize
from .store import Map
from .tabular import (
    MAX_BYTES,
    MAX_FILES,
    RECORDS,
    SECONDS,
    SUFFIXES,
    Joined,
    Queries,
    Region,
    TableError,
    Tables,
    file_column,
    open_tables,
    row_column,
    statements,
)
from .text import estimate_tokens
from .views import read_view

PAGE_TOKENS = 3000
#: A workbook up to this size is shown whole at once.
SMALL = 2500
MAX_TABLES = 30
#: Rules of a sheet that are written out; the rest is counted.
MAX_FORMULAS = 20
#: Instead of a query: list the tables of several files.
TABLES = "tables"
#: What a cell shows when its formula failed.
_ERROR = re.compile(r"#(DIV/0!|N/A|NAME\?|NULL!|NUM!|REF!|VALUE!|SPILL!|CALC!)")
_CELL = 300


def find_file(m: Map, target: str) -> tuple[str, list[str]]:
    """Return the graph path a target means, or similar paths when it is not clear."""
    text = target.strip().strip("\"'").replace("\\", "/")
    text = re.sub(r"^(\./)+", "", text).rstrip("/")
    if text in m.sources:
        return text, []
    for src in m.sources.values():
        if text in src.copies:
            return src.path, []
    everything = {p: s.path for s in m.sources.values() for p in [s.path, *s.copies]}
    # An absolute path, or only the last parts of one.
    ends = {o for p, o in everything.items() if text.endswith("/" + p) or p.endswith("/" + text)}
    if len(ends) == 1:
        return ends.pop(), []
    if ends:
        return "", sorted(ends)[:8]
    name = PurePosixPath(text).name
    key = normalize(name)
    same = {o for p, o in everything.items() if normalize(PurePosixPath(p).name) == key}
    if len(same) == 1:
        return same.pop(), []
    if same:
        return "", sorted(same)[:8]
    names = {PurePosixPath(p).name: o for p, o in everything.items()}
    return "", [names[n] for n in difflib.get_close_matches(name, names, 5, 0.6)]


def is_path(m: Map, target: str) -> bool:
    """Whether a target looks like a file and not like the ID of something."""
    return m.kind_of(target.strip()) is None and bool(
        "/" in target or re.search(r"\.[A-Za-z]{2,8}[\"']?\s*$", target)
    )


def _on_disk(m: Map, path: str) -> Path | None:
    if m.root is None:
        return None
    try:
        real = safe_path(m.root, path)
    except LocatorError:
        return None
    return real if real.is_file() else None


def _cell(value: Any) -> str:
    text = text_of(value).replace("|", "\\|")
    return text if len(text) <= _CELL else text[: _CELL - 1] + "…"


def _raw(tables: Tables, sheet: str = "") -> list[str]:
    """Render rows as they are, each with its number in the file."""
    lines: list[str] = []
    for s in tables.sheets:
        if sheet and s.name != sheet:
            continue
        lines.append(w("## 工作表「{0}」{1}", s.name, w("（隐藏）") if s.hidden else ""))
        for number, row in enumerate(s.grid, 1):
            cells = [_result(s, number - 1, c, v) for c, v in enumerate(row)]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                lines.append(f"{number} | " + " | ".join(cells))
        rules = filled(s.formulas)
        if rules:
            lines.append(w("公式（{0} 个单元格）：", len(s.formulas)))
            lines += [f"- {str(x)[:_CELL]}" for x in rules[:MAX_FORMULAS]]
            if len(rules) > MAX_FORMULAS:
                lines.append(w("- ……另有 {0} 种没有列出", len(rules) - MAX_FORMULAS))
    return lines


def _result(sheet: Sheet, row: int, column: int, value: Any) -> str:
    """Show a cell, with its formula if the formula gave an error or nothing."""
    text = _cell(value)
    formula = sheet.formulas.get((row, column))
    if formula and formula != value and (not text or _ERROR.fullmatch(text)):
        return w("{0}（公式 {1}）", text or w("空"), _cell(formula))
    return text


def _outline(tables: Tables) -> list[str]:
    lines: list[str] = []
    for t in tables.regions[:MAX_TABLES]:
        title = w("，{0}", t.title) if t.title else ""
        count = len(t.formulas)
        title += w("；其中 {0} 个单元格是公式，传 sheet 可以看到", count) if count else ""
        lines.append(
            w(
                "## {0}：工作表「{1}」第 {2}–{3} 行，{4} 行数据{5}",
                t.name,
                t.sheet.name,
                t.top + 1,
                t.bottom + 1,
                t.rows,
                title,
            )
        )
        if not t.named:
            lines.append(w("没有识别出表头，列名为“第N列”。"))
        lines.append(
            w("列：") + w("、").join(t.columns[:60]) + ("……" if len(t.columns) > 60 else "")
        )
        lines += _sample(t)
        lines.append("")
    if len(tables.regions) > MAX_TABLES:
        lines.append(w("……另有 {0} 个表", len(tables.regions) - MAX_TABLES))
    return lines


def _sample(t: Region) -> list[str]:
    out = []
    for r in range(t.first, min(t.first + 2, t.bottom + 1)):
        cells = [_cell(v)[:40] for v in t.sheet.grid[r][t.left : t.left + min(len(t.columns), 20)]]
        out.append(w("例（{0} {1}）：", row_column(), r + 1) + " | ".join(cells))
    return out


def _page(lines: list[str], page: int) -> tuple[list[str], int]:
    """Cut lines into pages; the first line is always shown."""
    pages: list[list[str]] = [[]]
    used = 0
    for line in lines:
        cost = estimate_tokens(line) + 1
        if pages[-1] and used + cost > PAGE_TOKENS:
            pages.append([])
            used = 0
        pages[-1].append(line)
        used += cost
    return (pages[page - 1] if 1 <= page <= len(pages) else []), len(pages)


def _turn(page: int, pages: int, hint: str = "") -> list[str]:
    """Say which page this is and how to go on."""
    if page > pages:
        return [w("共 {0} 页，请求的第 {1} 页不存在。", pages, page)]
    if page < pages:
        return [w("第 {0}/{1} 页，继续读取传 page={2}{3}", page, pages, page + 1, hint)]
    return [w("第 {0}/{1} 页，已到末尾", page, pages)] if pages > 1 else []


def _answers(tables: Queries, sql: str, page: int) -> list[str]:
    """Run one or several statements; they share the time and the room of one answer."""
    asked = statements(sql)
    if len(asked) <= 1:
        head, rows = _answer(tables, sql, 0.0)
        shown, pages = _page(rows, page)
        return [*head, *shown, *_turn(page, pages, w("；也可以用条件或聚合缩小结果"))]
    end = time.monotonic() + SECONDS
    body: list[str] = []
    failed = 0
    for i, one in enumerate(asked, 1):
        body.append(w("### 第 {0} 条：{1}", i, " ".join(one.split())[:80]))
        try:
            head, rows = _answer(tables, one, end)
            body += [*head, *rows]
        except TableError as error:
            failed += 1
            body.append(w("出错：{0}", error))
    shown, pages = _page(body, page)
    note = w("，其中 {0} 条出错", failed) if failed else ""
    return [w("共 {0} 条查询{1}。", len(asked), note), *shown, *_turn(page, pages)]


def _answer(tables: Queries, sql: str, end: float) -> tuple[list[str], list[str]]:
    names, rows, more = tables.query(sql, end)
    table = markdown_table([names, *[[_cell(v) for v in r] for r in rows]]).splitlines()
    head = w(
        "查询结果：{0} 行{1}", len(rows), w("（只取前面部分，请加条件或聚合）") if more else ""
    )
    return [head, *table[:2]], table[2:]


def _kept_tables(m: Map, path: str) -> Tables:
    """Return the tables an operator found; the map holds all their rows."""
    key = (m.serial, path)
    with _lock:
        if key in _kept:
            return _kept[key]
    tables = Tables(None, m.sheets(path))
    with _lock:
        _kept[key] = tables
        while len(_kept) > MAX_KEPT:
            _kept.pop(next(iter(_kept)))
    return tables


#: Tables from the map that were used last.
_kept: dict[tuple[int, str], Tables] = {}
MAX_KEPT = 6
_lock = threading.Lock()


def _tables_view(
    tables: Tables, path: str, sheet: str, sql: str, page: int, kept: bool = False
) -> list[str]:
    quoted = f'read("{path}"'
    if sql.strip():
        return _answers(tables, sql, page)
    if sheet and sheet not in {s.name for s in tables.sheets}:
        raise TableError(
            w("没有工作表「{0}」，有：", sheet) + w("、").join(s.name for s in tables.sheets)
        )
    raw = _raw(tables, sheet)
    whole = sum(estimate_tokens(x) + 1 for x in raw) <= SMALL
    if sheet or whole or not tables.regions:
        shown, pages = _page(raw, page)
        numbers = (
            w("行首数字是表里的行号，表头是第 1 行。") if kept else w("行首数字是原文件的行号。")
        )
        out = [numbers, *shown, *_turn(page, pages)]
    else:
        shown, pages = _page(_outline(tables), page)
        out = [w("共 {0} 个工作表，{1} 个表。", len(tables.sheets), len(tables.regions)), *shown]
        out += _turn(page, pages)
        out.append(w('按行查看原样：{0}, sheet="{1}")', quoted, tables.sheets[0].name))
    if tables.regions:
        first = tables.regions[0]
        out.append(
            w(
                "取数或汇总：{0}, sql='SELECT \"{1}\", COUNT(*) FROM {2} GROUP BY 1')（SQLite "
                "语法，{3} 是{4}）",
                quoted,
                first.columns[0],
                first.name,
                row_column(),
                w("表里的行号") if kept else w("原文件行号"),
            )
        )
    return out


def file_view(m: Map, target: str, page: int = 1, sheet: str = "", sql: str = "") -> str:
    """Render one page of a file, or the result of a query on its tables."""
    path, similar = find_file(m, target)
    if not path:
        hint = w("可能是：") + w("；").join(similar) if similar else w("可用 search 查找")
        return _unlisted(m, target) or w("没有「{0}」这个文件。{1}。\n", target, hint)
    src = m.sources[path]
    lines = [f"# {path}"]
    if src.summary:
        lines.append(src.summary)
    page = max(1, page)
    real = _on_disk(m, path)
    stale = real is not None and m.source_stale(path)
    if stale and src.operator:
        lines.append(w("提醒：文件在建图后已修改，以下是建图时的内容。"))
    elif stale:
        lines.append(
            w("提醒：文件在建图后已修改。表格读取的是现在的内容，其他格式是建图时的内容。")
        )
    suffix = PurePosixPath(path).suffix.casefold()
    problem = ""
    if src.operator:
        # The usual readers cannot open the file, or were replaced on purpose.
        suffix = ""
        lines.append(w("说明：内容由用户的算子「{0}」在建图时提取。", src.operator))
        kept = _kept_tables(m, path)
        if kept.regions and (sql.strip() or sheet):
            if src.issue:
                lines.append(w("说明：{0}", src.issue))
            try:
                view = _tables_view(kept, path, sheet, sql, page, kept=True)
                return "\n".join([*lines, *view]) + "\n"
            except TableError as error:
                return w("{0}：{1}\n不带 sql 和 sheet 调用可以查看有哪些表和列。\n", path, error)
    elif suffix in SUFFIXES or suffix in RECORDS and sql.strip():
        if real is not None:
            try:
                tables = open_tables(real)
                if tables.issue:
                    lines.append(w("说明：{0}", tables.issue))
                if tables.sheets:
                    return "\n".join([*lines, *_tables_view(tables, path, sheet, sql, page)]) + "\n"
            except TableError as error:
                return w("{0}：{1}\n不带 sql 和 sheet 调用可以查看有哪些表和列。\n", path, error)
            except Exception as error:  # noqa: BLE001 - damaged files fail in many ways
                missing = isinstance(error, ModuleNotFoundError)
                why = (
                    w("服务缺少 Python 包 {0}", getattr(error, "name", ""))
                    if missing
                    else type(error).__name__
                )
                problem = w("无法按表格读取（{0}），以下是建图时提取的内容", why)
        else:
            problem = w("找不到原文件，以下是建图时提取的摘要，不含全部行")
    if sql.strip() or sheet:
        reason = re.split("，|, ", problem)[0] if problem else w("这不是表格文件")
        return w("{0}：{1}，不能用 sql 或 sheet。\n", path, reason)
    if problem:
        lines.append(w("说明：{0}。", problem))
    if src.issue:
        lines.append(w("说明：{0}", src.issue))
    body: list[str] = []
    heading: list[str] = []
    ids = {s.id for s in m.graph.segments if s.source == path}
    for seg in m.graph.segments:
        # A parent already holds the text of its parts.
        if seg.source != path or seg.parent in ids:
            continue
        if seg.heading_path and seg.heading_path != heading:
            heading = seg.heading_path
            body.append(w("［{0}］", " / ".join(heading)))
        body += m.segment_text(seg.id).text.splitlines()
    if not body:
        return "\n".join([*lines, w("没有可读的文字。")]) + "\n"
    shown, pages = _page(body, page)
    if not shown:
        return w("{0} 共 {1} 页，请求的第 {2} 页不存在。\n", path, pages, page)
    lines += [w("第 {0}/{1} 页", page, pages), "---", *shown, "---"]
    if page < pages:
        lines.append(w('下一页：read("{0}", page={1})', path, page + 1))
    if suffix in RECORDS and real is not None:
        lines += _records_hint(real, path)
    if src.operator:
        lines += _kept_hint(_kept_tables(m, path), path)
    return "\n".join(lines) + "\n"


def _kept_hint(tables: Tables, path: str) -> list[str]:
    """Tell which tables of a mixed document can be queried."""
    return [
        w(
            '{0}：表「{1}」{2} 行，列 {3}。取数：read("{4}", sql="SELECT COUNT(*) FROM {0}")',
            t.name,
            t.sheet.name,
            t.rows,
            w("、").join(t.columns[:20]),
            path,
        )
        for t in tables.regions[:MAX_TABLES]
    ]


def _records_hint(real: Path, path: str) -> list[str]:
    try:
        tables = open_tables(real)
    except Exception:  # noqa: BLE001 - the text above stands without it
        return []
    return [
        w(
            '{0}：「{1}」{2} 条记录，可以取数或汇总：read("{3}", sql="SELECT COUNT(*) '
            'FROM {0}")（{4} 是第几条记录）',
            t.name,
            t.sheet.name,
            t.rows,
            path,
            row_column(),
        )
        for t in tables.regions[:3]
    ]


def _unlisted(m: Map, target: str) -> str:
    """Tell about a file that is on disk but not in the map: empty, unreadable or new."""
    path = clean(target)
    real = _on_disk(m, path)
    if real is None or m.root is None:
        return ""
    if not real.stat().st_size:
        return w("{0} 是空文件（0 字节），没有内容。\n", path)
    found = next((f for f in scan(m.root) if f.path == path), None)
    why = found.reason if found and found.reason else w("按规则忽略，或是建图后新增的文件")
    return w("{0} 在磁盘上，但图谱没有收录：{1}。需要时请直接打开。\n", path, why)


def folder_view(m: Map, target: str, page: int = 1) -> str:
    """List the files of a folder, or those a pattern matches, as they are on disk now."""
    found = Listing(m, target)
    if not found.found:
        near = w("可能是：") + w("；").join(f"{x}/" for x in found.similar)
        hint = near if found.similar else w('read("/") 可以列出整个工作区')
        return w("没有文件夹「{0}」。{1}。\n", target, hint)
    head, body = found.lines()
    shown, pages = _page(body, max(1, page))
    out = [*head, *shown, *_turn(max(1, page), pages)]
    if pages > 1 and page <= pages:
        out.append(w("清单分多页，看完全部页才完整。"))
    elif found.live:
        out.append(w("清单完整。"))
    tables = sum(_is_table(m, p) for p in found.paths())
    if 1 < tables <= MAX_FILES:
        out.append(w('一起查询其中 {0} 个表格文件：先传 sql="{1}" 看表名和列。', tables, TABLES))
    return "\n".join(out) + "\n"


def _by_operator(m: Map, path: str) -> bool:
    return path in m.sources and bool(m.sources[path].operator)


def _is_table(m: Map, path: str) -> bool:
    if _by_operator(m, path):
        return m.has_sheets(path)
    return PurePosixPath(path).suffix.casefold() in SUFFIXES | RECORDS


#: The last tables that were queried together.
_joined: dict[tuple[tuple[str, int, int], ...], Joined] = {}


def _join(m: Map, targets: list[str]) -> tuple[Joined, list[str]]:
    """Load the tables of several files; return them and what could not be used."""
    paths: list[str] = []
    problems: list[str] = []
    for target in targets:
        exact, similar = find_file(m, target) if not is_pattern(target) else ("", [])
        if exact:
            paths.append(exact)
            continue
        found = Listing(m, target)
        if not found.found or not found.files:
            hint = w("，可能是：") + w("；").join(similar) if similar else ""
            problems.append(w("没有找到「{0}」{1}", target, hint))
        paths += [p for p in found.paths() if _is_table(m, p)]
        left = [p for p in found.paths(listed=False) if _is_table(m, p)]
        if left:
            more = w(" 等 {0} 个", len(left)) if len(left) > 5 else ""
            problems.append(w("图谱没有收录，没有查询：{0}{1}", w("、").join(left[:5]), more))
    files: list[tuple[str, Path]] = []
    kept: list[str] = []
    size = 0
    for path in dict.fromkeys(paths):
        real = _on_disk(m, path)
        if _by_operator(m, path) and _is_table(m, path):
            kept.append(path)
            continue
        if real is None or not _is_table(m, path):
            problems.append(f"{path} {w('不在磁盘上') if real is None else w('不是表格文件')}")
            continue
        size += real.stat().st_size
        files.append((path, real))
    if len(files) + len(kept) > MAX_FILES or size > MAX_BYTES:
        raise TableError(
            w(
                "共 {0} 个表格文件、{1:.0f} MB，一次最多 {2} 个、{3:.0f} MB。请缩小范围",
                len(files) + len(kept),
                size / 1024**2,
                MAX_FILES,
                MAX_BYTES / 1024**2,
            )
        )
    key = tuple((str(r), r.stat().st_mtime_ns, r.stat().st_size) for _, r in files)
    key += tuple((p, m.serial, 0) for p in kept)
    with _lock:
        joined = _joined.get(key)
    if joined is None:
        opened: list[tuple[str, Tables]] = []
        for path, real in files:
            try:
                tables = open_tables(real)
                if tables.regions:
                    opened.append((path, tables))
                else:
                    problems.append(w("{0} 里没有表格，没有查询", path))
            except Exception as error:  # noqa: BLE001 - damaged files fail in many ways
                problems.append(w("{0} 无法读取（{1}）", path, type(error).__name__))
        opened += [(path, _kept_tables(m, path)) for path in kept]
        joined = Joined(opened)
        if len(opened) < len(files) + len(kept):
            return joined, problems  # Not kept, so that the problem is told again.
        with _lock:
            _joined.clear()
            _joined[key] = joined
    return joined, problems


def tables_view(m: Map, targets: list[str], page: int = 1, sql: str = "") -> str:
    """Query the tables of several files together, or list these tables."""
    page = max(1, page)
    try:
        joined, problems = _join(m, targets)
        if not joined.regions:
            raise TableError(w("；").join([*problems, w("没有可以查询的表格")]))
        files = len({t.file for t in joined.regions})
        out = [
            w("{0} 个文件，{1} 个表。", files, len(joined.regions)),
            *(w("注意：{0}", p) for p in problems),
        ]
        if sql.strip() and sql.strip().casefold() != TABLES:
            out += _answers(joined, sql, page)
            used = {t.name: t.file for t in joined.regions if re.search(rf"\b{t.name}\b", sql)}
            out += [f"{name} = {path}" for name, path in list(used.items())[:12]]
            for name, count in joined.overlap().items() if joined.views else ():
                if count and re.search(rf"\b{name}\b", sql):
                    out.append(
                        w(
                            "注意：{0} 有 {1} 行在不止一个文件里出现，直接相加会重复计算。",
                            name,
                            count,
                        )
                    )
            return "\n".join(out) + "\n"
        repeated = joined.overlap()
        for name, group in joined.views:
            line = w(
                "{0} = {1}–{2} 中列相同的 {3} 个表首尾相接",
                name,
                group[0].name,
                group[-1].name,
                len(group),
            )
            if repeated[name]:
                line += w("。注意有 {0} 行在不止一个文件里出现，直接相加会重复计算", repeated[name])
            out.append(line)
        shown, pages = _page(_brief(joined), page)
        out += [*shown, *_turn(page, pages)]
        out.append(
            w(
                "每行带有「{0}」和「{1}」两列。需要合并时用 UNION ALL 或上面的 u 表。",
                file_column(),
                row_column(),
            )
        )
        return "\n".join(out) + "\n"
    except TableError as error:
        return w('{0}\n传 sql="{1}" 可以查看有哪些表和列。\n', error, TABLES)


def _brief(joined: Joined) -> list[str]:
    """Name every table; columns are written once for tables that share them."""
    lines: list[str] = []
    known: dict[tuple[str, ...], str] = {}
    for t in joined.regions:
        same = known.get(tuple(t.columns))
        columns = w("列与 {0} 相同", same) if same else w("列：") + w("、").join(t.columns[:60])
        known.setdefault(tuple(t.columns), t.name)
        lines.append(
            w("- {0}：{1}「{2}」{3} 行；{4}", t.name, t.file, t.sheet.name, t.rows, columns)
        )
    return lines


def read_target(m: Map, target: str, page: int = 1, sheet: str = "", sql: str = "") -> str:
    """Read a file by path, a segment by ID, list a folder, or query several files.

    An exact path always comes first, since names may contain commas or brackets.
    Several targets stand on lines of their own.
    """
    targets = [x.strip() for x in target.splitlines() if x.strip()]
    if len(targets) > 1:
        return tables_view(m, targets, page, sql)
    exact = clean(target)
    known = exact in m.sources or m.kind_of(exact) is not None
    if not known and _on_disk(m, exact) is None:
        if is_pattern(exact) or exact.endswith("/") or Listing(m, exact).found:
            return (
                tables_view(m, [exact], page, sql) if sql.strip() else folder_view(m, exact, page)
            )
    if is_path(m, target):
        return file_view(m, target, page, sheet, sql)
    return read_view(m, target, page)
