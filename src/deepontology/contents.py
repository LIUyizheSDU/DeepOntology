"""What the likely files of a task hold and how their figures are defined.

A result is often incomplete because a section or a sheet of the source was passed over, and
wrong because a rate was calculated in another way than the workspace does.
"""

from __future__ import annotations

import re

from .i18n import pick, w
from .model import Note, normalize
from .search import FileHit
from .store import Map
from .text import clip, pairs

#: Files whose parts are named, and the room for one of them.
CONTENT_FILES = 4
MAX_ITEMS = 12
#: Lengths in Chinese and in English, where a word takes more characters.
ITEM_CHARS = (26, 50)
COLUMN_CHARS = (14, 28)
LINE_CHARS = (240, 440)
MAX_COLUMNS = 10
#: Tables named of one sheet; forms fall into many small ones.
PER_SHEET = 2
#: Files whose definitions are shown, how many, and the words they share with the task.
METRIC_FILES = 5
METRICS = 3
METRIC_WORDS = 3

_SECTION = re.compile(
    r"(?:第[一二三四五六七八九十百\d]+[章节篇部]|[一二三四五六七八九十]{1,3}[、.．]|\d+\.\d+(?:\.\d+)*\s)"
    r"\s*\S.{0,40}"
)
_ITEM = re.compile(r"\d{1,2}[.、．]\s*[^：:]{1,24}")
#: Counting numbers and the names pandas makes up; years are real names.
_NO_NAME = re.compile(r"(?!(?:19|20)\d\d$)\d+|Unnamed.*")
#: Slides without content, and the numbers of the pieces of a long sheet.
_EMPTY = re.compile(r"目\s*录|contents|agenda|thanks?( you)?|谢谢.{0,6}", re.IGNORECASE)
_PIECE = re.compile(r"\s*[（(]\d+/\d+[）)]$")
_ENDS = "。；;，,：:？?！!|"
#: A definition says how a figure is made, a mere value does not.
_DEFINES = re.compile(
    r"[÷×]|=\s*[^\d\s]|除以|之和|之差|之比|减去|乘以|不含|不包括|包含|口径[^。]{0,4}[为是按]|为基数|按.{1,20}计算"
    r"|\b(?:divided by|sum of|minus|multiplied by|calculated|excluding|excludes)\b",
    re.IGNORECASE,
)


def _columns(text: str) -> list[str]:
    """Return the header cells of the first table in a passage."""
    lines = text.splitlines()
    for line, rule in zip(lines, lines[1:], strict=False):
        if line.lstrip().startswith("|") and re.fullmatch(r"[|\s:-]*-[|\s:-]*", rule):
            cells = [
                " ".join(c.replace("\\|", "|").split())
                for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))
            ]
            names = dict.fromkeys(c for c in cells if c and not _NO_NAME.fullmatch(c))
            if len(names) > 1:
                return list(names)
    return []


def parts_of(m: Map, path: str) -> tuple[list[str], int]:
    """Name the sections and tables of a file in reading order, and count the tables."""
    out: list[str] = []
    steps: list[str] = []
    tables: dict[str, int] = {}
    for seg in m.graph.segments:
        if seg.source != path or seg.parent:
            continue
        text = m.segment_text(seg.id).text
        columns = _columns(text)
        title = _PIECE.sub("", " ".join(seg.title.split()))
        if title.startswith("|") or _EMPTY.fullmatch(title):
            title = ""
        if columns:
            shown = w("、").join(clip(c, pick(*COLUMN_CHARS)) for c in columns[:MAX_COLUMNS])
            more = w("等 {0} 列", len(columns)) if len(columns) > MAX_COLUMNS else ""
            name = clip(title, pick(*ITEM_CHARS))
            tables[name] = tables.get(name, 0) + 1
            if tables[name] <= PER_SHEET:
                out.append(
                    w("表「{0}」（{1}{2}）", name, shown, more)
                    if name
                    else w("（{0}{1}）", shown, more)
                )
        elif title and title not in tables:
            out.append(clip(title, pick(*ITEM_CHARS)))
        for line in (x.strip() for x in text.splitlines()):
            if line and line[-1] not in _ENDS:
                if _SECTION.fullmatch(line):
                    out.append(clip(line, pick(*ITEM_CHARS)))
                elif _ITEM.fullmatch(line):
                    steps.append(clip(line, pick(*ITEM_CHARS)))
    out = list(dict.fromkeys(out))
    if len(out) <= 2:
        out = list(dict.fromkeys(out + steps))
    return out, len(tables)


def content_lines(m: Map, files: list[FileHit]) -> list[str]:
    """Write one line for each of the first files that has parts worth naming."""
    lines = []
    for hit in files[:CONTENT_FILES]:
        if m.sources[hit.best].role == "code":
            continue
        parts, tables = parts_of(m, hit.best)
        # A single title repeats the file name; a table always tells its columns.
        if len(parts) < 2 and not tables:
            continue
        text = w("；").join(parts[:MAX_ITEMS])
        more = w("……共 {0} 项", len(parts)) if len(parts) > MAX_ITEMS else ""
        name = hit.best.rsplit("/", 1)[-1]
        if len(hit.paths) > 1:
            name = w("{0}（同类 {1} 份）", name, len(hit.paths))
        if m.source_stale(hit.best):
            name += w("（建图后已修改）")
        lines.append(w("- {0}：{1}{2}", name, clip(text, pick(*LINE_CHARS)), more))
    return lines


def definitions(m: Map, files: list[FileHit], task: str) -> list[tuple[str, Note]]:
    """Pick checked statements on how a figure is calculated, from the likely files only."""
    rank = {p: i for i, h in enumerate(files[:METRIC_FILES]) for p in h.paths}
    asked, flat = pairs(task), normalize(task)
    found: dict[str, tuple[int, int, str, Note, str]] = {}
    for owner, note in m.notes.values():
        if note.type != "metric" or note.status != "verified" or not _DEFINES.search(note.text):
            continue
        # Another file may only mention the figure.
        near = [
            s
            for r in note.evidence
            if (r.quote or r.role == "defines") and (s := m.segments[r.segment].source) in rank
        ]
        name = m.nodes[owner].name if owner in m.nodes else m.edges[owner].name
        shared = len(asked & pairs(f"{name} {note.text}"))
        if len(key := normalize(name)) >= 2 and key in flat:  # The task names the figure.
            shared += METRIC_WORDS
        if near and shared >= METRIC_WORDS:
            path = min(near, key=lambda p: (rank[p], p))
            found.setdefault(note.text, (rank[path], -shared, note.id, note, path))
    ranked = sorted(found.values(), key=lambda x: (x[1], x[0], x[2]))
    return [(path, note) for _, _, _, note, path in ranked[:METRICS]]
