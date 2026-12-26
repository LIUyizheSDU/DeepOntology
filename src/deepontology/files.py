"""Show workspace files by path: text, tables that can be queried, or what a folder holds."""

from __future__ import annotations

import difflib
import re
import time
from pathlib import Path, PurePosixPath
from typing import Any

from .build.formulas import filled
from .build.inventory import scan
from .build.parsers import Sheet
from .build.tables import text_of
from .listing import Listing, clean, is_pattern
from .locate import LocatorError, markdown_table, safe_path
from .model import normalize
from .store import Map
from .tabular import (
    FILE,
    MAX_BYTES,
    MAX_FILES,
    RECORDS,
    ROW,
    SECONDS,
    SUFFIXES,
    Joined,
    Queries,
    Region,
    TableError,
    Tables,
    open_tables,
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
        lines.append(f"## 工作表「{s.name}」{'（隐藏）' if s.hidden else ''}")
        for number, row in enumerate(s.grid, 1):
            cells = [_result(s, number - 1, c, v) for c, v in enumerate(row)]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                lines.append(f"{number} | " + " | ".join(cells))
        rules = filled(s.formulas)
        if rules:
            lines.append(f"公式（{len(s.formulas)} 个单元格）：")
            lines += [f"- {str(x)[:_CELL]}" for x in rules[:MAX_FORMULAS]]
            if len(rules) > MAX_FORMULAS:
                lines.append(f"- ……另有 {len(rules) - MAX_FORMULAS} 种没有列出")
    return lines


def _result(sheet: Sheet, row: int, column: int, value: Any) -> str:
    """Show a cell, with its formula if the formula gave an error or nothing."""
    text = _cell(value)
    formula = sheet.formulas.get((row, column))
    if formula and formula != value and (not text or _ERROR.fullmatch(text)):
        return f"{text or '空'}（公式 {_cell(formula)}）"
    return text


def _outline(tables: Tables) -> list[str]:
    lines: list[str] = []
    for t in tables.regions[:MAX_TABLES]:
        title = f"，{t.title}" if t.title else ""
        count = len(t.formulas)
        title += f"；其中 {count} 个单元格是公式，传 sheet 可以看到" if count else ""
        lines.append(
            f"## {t.name}：工作表「{t.sheet.name}」第 {t.top + 1}–{t.bottom + 1} 行，"
            f"{t.rows} 行数据{title}"
        )
        if not t.named:
            lines.append("没有识别出表头，列名为“第N列”。")
        lines.append("列：" + "、".join(t.columns[:60]) + ("……" if len(t.columns) > 60 else ""))
        lines += _sample(t)
        lines.append("")
    if len(tables.regions) > MAX_TABLES:
        lines.append(f"……另有 {len(tables.regions) - MAX_TABLES} 个表")
    return lines


def _sample(t: Region) -> list[str]:
    out = []
    for r in range(t.first, min(t.first + 2, t.bottom + 1)):
        cells = [_cell(v)[:40] for v in t.sheet.grid[r][t.left : t.left + min(len(t.columns), 20)]]
        out.append(f"例（{ROW} {r + 1}）：" + " | ".join(cells))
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
        return [f"共 {pages} 页，请求的第 {page} 页不存在。"]
    if page < pages:
        return [f"第 {page}/{pages} 页，继续读取传 page={page + 1}{hint}"]
    return [f"第 {page}/{pages} 页，已到末尾"] if pages > 1 else []


def _answers(tables: Queries, sql: str, page: int) -> list[str]:
    """Run one or several statements; they share the time and the room of one answer."""
    asked = statements(sql)
    if len(asked) <= 1:
        head, rows = _answer(tables, sql, 0.0)
        shown, pages = _page(rows, page)
        return [*head, *shown, *_turn(page, pages, "；也可以用条件或聚合缩小结果")]
    end = time.monotonic() + SECONDS
    body: list[str] = []
    failed = 0
    for i, one in enumerate(asked, 1):
        body.append(f"### 第 {i} 条：{' '.join(one.split())[:80]}")
        try:
            head, rows = _answer(tables, one, end)
            body += [*head, *rows]
        except TableError as error:
            failed += 1
            body.append(f"出错：{error}")
    shown, pages = _page(body, page)
    note = f"，其中 {failed} 条出错" if failed else ""
    return [f"共 {len(asked)} 条查询{note}。", *shown, *_turn(page, pages)]


def _answer(tables: Queries, sql: str, end: float) -> tuple[list[str], list[str]]:
    names, rows, more = tables.query(sql, end)
    table = markdown_table([names, *[[_cell(v) for v in r] for r in rows]]).splitlines()
    head = f"查询结果：{len(rows)} 行{'（只取前面部分，请加条件或聚合）' if more else ''}"
    return [head, *table[:2]], table[2:]


def _tables_view(tables: Tables, path: str, sheet: str, sql: str, page: int) -> list[str]:
    quoted = f'read("{path}"'
    if sql.strip():
        return _answers(tables, sql, page)
    if sheet and sheet not in {s.name for s in tables.sheets}:
        raise TableError(f"没有工作表「{sheet}」，有：" + "、".join(s.name for s in tables.sheets))
    raw = _raw(tables, sheet)
    whole = sum(estimate_tokens(x) + 1 for x in raw) <= SMALL
    if sheet or whole or not tables.regions:
        shown, pages = _page(raw, page)
        out = ["行首数字是原文件的行号。", *shown, *_turn(page, pages)]
    else:
        shown, pages = _page(_outline(tables), page)
        out = [f"共 {len(tables.sheets)} 个工作表，{len(tables.regions)} 个表。", *shown]
        out += _turn(page, pages)
        out.append(f'按行查看原样：{quoted}, sheet="{tables.sheets[0].name}")')
    if tables.regions:
        first = tables.regions[0]
        out.append(
            f'取数或汇总：{quoted}, sql=\'SELECT "{first.columns[0]}", COUNT(*) '
            f"FROM {first.name} GROUP BY 1')（SQLite 语法，{ROW} 是原文件行号）"
        )
    return out


def file_view(m: Map, target: str, page: int = 1, sheet: str = "", sql: str = "") -> str:
    """Render one page of a file, or the result of a query on its tables."""
    path, similar = find_file(m, target)
    if not path:
        hint = "可能是：" + "；".join(similar) if similar else "可用 search 查找"
        return _unlisted(m, target) or f"没有「{target}」这个文件。{hint}。\n"
    src = m.sources[path]
    lines = [f"# {path}"]
    if src.summary:
        lines.append(src.summary)
    page = max(1, page)
    real = _on_disk(m, path)
    if real is not None and m.source_stale(path):
        lines.append("提醒：文件在建图后已修改。表格读取的是现在的内容，其他格式是建图时的内容。")
    suffix = PurePosixPath(path).suffix.casefold()
    problem = ""
    if suffix in SUFFIXES or suffix in RECORDS and sql.strip():
        if real is not None:
            try:
                tables = open_tables(real)
                if tables.issue:
                    lines.append(f"说明：{tables.issue}")
                if tables.sheets:
                    return "\n".join([*lines, *_tables_view(tables, path, sheet, sql, page)]) + "\n"
            except TableError as error:
                return f"{path}：{error}\n不带 sql 和 sheet 调用可以查看有哪些表和列。\n"
            except Exception as error:  # noqa: BLE001 - damaged files fail in many ways
                missing = isinstance(error, ModuleNotFoundError)
                why = (
                    f"服务缺少 Python 包 {getattr(error, 'name', '')}"
                    if missing
                    else type(error).__name__
                )
                problem = f"无法按表格读取（{why}），以下是建图时提取的内容"
        else:
            problem = "找不到原文件，以下是建图时提取的摘要，不含全部行"
    if sql.strip() or sheet:
        reason = problem.split("，")[0] if problem else "这不是表格文件"
        return f"{path}：{reason}，不能用 sql 或 sheet。\n"
    if problem:
        lines.append(f"说明：{problem}。")
    if src.issue:
        lines.append(f"说明：{src.issue}")
    body: list[str] = []
    heading: list[str] = []
    ids = {s.id for s in m.graph.segments if s.source == path}
    for seg in m.graph.segments:
        # A parent already holds the text of its parts.
        if seg.source != path or seg.parent in ids:
            continue
        if seg.heading_path and seg.heading_path != heading:
            heading = seg.heading_path
            body.append(f"［{' / '.join(heading)}］")
        body += m.segment_text(seg.id).text.splitlines()
    if not body:
        return "\n".join([*lines, "没有可读的文字。"]) + "\n"
    shown, pages = _page(body, page)
    if not shown:
        return f"{path} 共 {pages} 页，请求的第 {page} 页不存在。\n"
    lines += [f"第 {page}/{pages} 页", "---", *shown, "---"]
    if page < pages:
        lines.append(f'下一页：read("{path}", page={page + 1})')
    if suffix in RECORDS and real is not None:
        lines += _records_hint(real, path)
    return "\n".join(lines) + "\n"


def _records_hint(real: Path, path: str) -> list[str]:
    try:
        tables = open_tables(real)
    except Exception:  # noqa: BLE001 - the text above stands without it
        return []
    return [
        f'{t.name}：「{t.sheet.name}」{t.rows} 条记录，可以取数或汇总：read("{path}", '
        f'sql="SELECT COUNT(*) FROM {t.name}")（{ROW} 是第几条记录）'
        for t in tables.regions[:3]
    ]


def _unlisted(m: Map, target: str) -> str:
    """Tell about a file that is on disk but not in the map: empty, unreadable or new."""
    path = clean(target)
    real = _on_disk(m, path)
    if real is None or m.root is None:
        return ""
    if not real.stat().st_size:
        return f"{path} 是空文件（0 字节），没有内容。\n"
    found = next((f for f in scan(m.root) if f.path == path), None)
    why = found.reason if found and found.reason else "按规则忽略，或是建图后新增的文件"
    return f"{path} 在磁盘上，但图谱没有收录：{why}。需要时请直接打开。\n"


def folder_view(m: Map, target: str, page: int = 1) -> str:
    """List the files of a folder, or those a pattern matches, as they are on disk now."""
    found = Listing(m, target)
    if not found.found:
        near = "可能是：" + "；".join(f"{x}/" for x in found.similar)
        hint = near if found.similar else 'read("/") 可以列出整个工作区'
        return f"没有文件夹「{target}」。{hint}。\n"
    head, body = found.lines()
    shown, pages = _page(body, max(1, page))
    out = [*head, *shown, *_turn(max(1, page), pages)]
    if pages > 1 and page <= pages:
        out.append("清单分多页，看完全部页才完整。")
    elif found.live:
        out.append("清单完整。")
    tables = sum(map(_is_table, found.paths()))
    if 1 < tables <= MAX_FILES:
        out.append(f'一起查询其中 {tables} 个表格文件：先传 sql="{TABLES}" 看表名和列。')
    return "\n".join(out) + "\n"


def _is_table(path: str) -> bool:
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
            hint = "，可能是：" + "；".join(similar) if similar else ""
            problems.append(f"没有找到「{target}」{hint}")
        paths += [p for p in found.paths() if _is_table(p)]
        left = [p for p in found.paths(listed=False) if _is_table(p)]
        if left:
            more = f" 等 {len(left)} 个" if len(left) > 5 else ""
            problems.append(f"图谱没有收录，没有查询：{'、'.join(left[:5])}{more}")
    files: list[tuple[str, Path]] = []
    size = 0
    for path in dict.fromkeys(paths):
        real = _on_disk(m, path)
        if real is None or not _is_table(path):
            problems.append(f"{path} {'不在磁盘上' if real is None else '不是表格文件'}")
            continue
        size += real.stat().st_size
        files.append((path, real))
    if len(files) > MAX_FILES or size > MAX_BYTES:
        raise TableError(
            f"共 {len(files)} 个表格文件、{size / 1024**2:.0f} MB，一次最多 {MAX_FILES} 个、"
            f"{MAX_BYTES / 1024**2:.0f} MB。请缩小范围"
        )
    key = tuple((str(r), r.stat().st_mtime_ns, r.stat().st_size) for _, r in files)
    if key not in _joined:
        opened: list[tuple[str, Tables]] = []
        for path, real in files:
            try:
                tables = open_tables(real)
                if tables.regions:
                    opened.append((path, tables))
                else:
                    problems.append(f"{path} 里没有表格，没有查询")
            except Exception as error:  # noqa: BLE001 - damaged files fail in many ways
                problems.append(f"{path} 无法读取（{type(error).__name__}）")
        joined = Joined(opened)
        if len(opened) < len(files):
            return joined, problems  # Not kept, so that the problem is told again.
        _joined.clear()
        _joined[key] = joined
    return _joined[key], problems


def tables_view(m: Map, targets: list[str], page: int = 1, sql: str = "") -> str:
    """Query the tables of several files together, or list these tables."""
    page = max(1, page)
    try:
        joined, problems = _join(m, targets)
        if not joined.regions:
            raise TableError("；".join([*problems, "没有可以查询的表格"]))
        files = len({t.file for t in joined.regions})
        out = [f"{files} 个文件，{len(joined.regions)} 个表。", *(f"注意：{p}" for p in problems)]
        if sql.strip() and sql.strip().casefold() != TABLES:
            out += _answers(joined, sql, page)
            used = {t.name: t.file for t in joined.regions if re.search(rf"\b{t.name}\b", sql)}
            out += [f"{name} = {path}" for name, path in list(used.items())[:12]]
            for name, count in joined.overlap().items() if joined.views else ():
                if count and re.search(rf"\b{name}\b", sql):
                    out.append(
                        f"注意：{name} 有 {count} 行在不止一个文件里出现，直接相加会重复计算。"
                    )
            return "\n".join(out) + "\n"
        repeated = joined.overlap()
        for name, group in joined.views:
            line = f"{name} = {group[0].name}–{group[-1].name} 中列相同的 {len(group)} 个表首尾相接"
            if repeated[name]:
                line += f"。注意有 {repeated[name]} 行在不止一个文件里出现，直接相加会重复计算"
            out.append(line)
        shown, pages = _page(_brief(joined), page)
        out += [*shown, *_turn(page, pages)]
        out.append(f"每行带有「{FILE}」和「{ROW}」两列。需要合并时用 UNION ALL 或上面的 u 表。")
        return "\n".join(out) + "\n"
    except TableError as error:
        return f'{error}\n传 sql="{TABLES}" 可以查看有哪些表和列。\n'


def _brief(joined: Joined) -> list[str]:
    """Name every table; columns are written once for tables that share them."""
    lines: list[str] = []
    known: dict[tuple[str, ...], str] = {}
    for t in joined.regions:
        same = known.get(tuple(t.columns))
        columns = f"列与 {same} 相同" if same else "列：" + "、".join(t.columns[:60])
        known.setdefault(tuple(t.columns), t.name)
        lines.append(f"- {t.name}：{t.file}「{t.sheet.name}」{t.rows} 行；{columns}")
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
