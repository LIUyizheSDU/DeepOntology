"""Show a workspace file by its path: text, or tables that can be queried."""

from __future__ import annotations

import difflib
import re
from pathlib import Path, PurePosixPath
from typing import Any

from .build.tables import text_of
from .locate import LocatorError, markdown_table, safe_path
from .model import normalize
from .store import Map
from .tabular import ROW, SUFFIXES, Region, TableError, Tables, open_tables
from .text import estimate_tokens
from .views import read_view

PAGE_TOKENS = 3000
#: A workbook up to this size is shown whole at once.
SMALL = 2500
MAX_TABLES = 30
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
            cells = [_cell(v) for v in row]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                lines.append(f"{number} | " + " | ".join(cells))
    return lines


def _outline(tables: Tables) -> list[str]:
    lines: list[str] = []
    for t in tables.regions[:MAX_TABLES]:
        title = f"，{t.title}" if t.title else ""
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


def _tables_view(tables: Tables, path: str, sheet: str, sql: str, page: int) -> list[str]:
    quoted = f'read("{path}"'
    if sql.strip():
        names, rows, more = tables.query(sql)
        table = markdown_table([names, *[[_cell(v) for v in r] for r in rows]]).splitlines()
        shown, pages = _page(table[2:], page)
        out = [f"查询结果：{len(rows)} 行{'（只取前面部分，请加条件或聚合）' if more else ''}"]
        out += [*table[:2], *shown, *_turn(page, pages, "；也可以用条件或聚合缩小结果")]
        return out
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
        return f"图谱里没有「{target}」。{hint}。也可能是建图后新增的文件，请直接打开。\n"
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
    if suffix in SUFFIXES:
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
    return "\n".join(lines) + "\n"


def read_target(m: Map, target: str, page: int = 1, sheet: str = "", sql: str = "") -> str:
    """Read a workspace file by path, or one segment by ID."""
    if is_path(m, target):
        return file_view(m, target, page, sheet, sql)
    return read_view(m, target, page)
