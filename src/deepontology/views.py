"""Render overview, search, node and segment views as bounded text for agents.

Every view is deterministic for the same map and arguments, names the IDs an
agent can pass to the next call, and stops at a token budget with a note on
what was left out.
"""

from __future__ import annotations

import fnmatch
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from .model import (
    ROLE_PRIORITY,
    DataRef,
    Edge,
    EvidenceRef,
    Node,
    Note,
    NoteType,
    Source,
    normalize,
)
from .search import (
    NOTE_LABELS,
    FileHit,
    FolderHit,
    SearchResult,
    origin,
    passage,
    search,
    search_files,
    search_folders,
)
from .store import KNOWLEDGE, Map
from .text import clip, estimate_tokens, fts_query

if TYPE_CHECKING:
    from .embed import VectorIndex

KIND_LABELS = {
    "entity": "实体",
    "process": "流程",
    "metric": "指标",
    "role": "角色",
    "event": "事件",
    "document": "单据",
    "concept": "概念",
}
STATUS_LABELS = {"proposed": "待确认", "verified": "已核实", "disputed": "有争议"}
ROLE_LABELS = {
    "defines": "定义",
    "rule": "规定",
    "data": "数据",
    "template": "模板",
    "mentions": "提及",
}
SOURCE_LABELS = {
    "policy": "制度",
    "template": "模板",
    "record": "记录",
    "report": "报告",
    "minutes": "纪要",
    "example": "示例",
    "draft": "草稿",
    "code": "代码",
    "data": "数据",
    "other": "其他",
}
CATEGORY_LABELS = {
    "part_of": "组成",
    "references": "引用",
    "participates": "参与",
    "precedes": "先后",
    "subtype_of": "分类",
    "same_as": "同一",
    "depends_on": "依赖",
    "other": "其他",
}
#: Caveats come first: they say when the rules below must not be mixed.
NOTE_ORDER: list[NoteType] = ["caveat", "rule", "metric", "procedure", "definition"]
#: Relations, files and attributes listed for one node.
MAX_EDGES = 8
MAX_FILES = 6
MAX_ATTRIBUTES = 16
MAX_ORIGINS = 4
MAX_LOOSE = 15
#: Nodes shown by one call.
MAX_IDS = 6
#: Room for one search, for one node and for the overview of one task.
SEARCH_TOKENS = 1000
NODE_TOKENS = 1500
TASK_TOKENS = 1500
#: Results of one search, by kind.
SEARCH_LIMIT = 7
SEARCH_CAPS = {"node": 4, "edge": 1, "segment": 3}
#: Statements shown for the first, second, … node of a search.
FACTS = (2, 1, 1, 1)
#: Share of a question's words, by rarity, that a statement must contain. A word that only
#: its source is named by counts less.
FACT_MIN = 0.2
SOURCE_WORD = 0.6
#: Files named by a search, and the share of the best score they must reach.
SEARCH_FILES = 3
FILE_CUTOFF = 0.4
#: Every kind of unit in the search index.
ALL_UNITS = (*KNOWLEDGE, "file", "folder")
#: Extra room for source passages, shared by the nodes of one call.
TEXT_TOKENS = 2000
USAGE = (
    '用法：search("一个具体问题") 查规定、口径和数据位置；get_node("ID1,ID2") 看节点详情；'
    'read("路径或段落ID") 读原文，表格可加 sql 取数；'
    'read("文件夹/") 列出其中全部文件，包括空文件和没有收录的，盘点、归档时用它核对。'
)


@dataclass
class Session:
    """What one conversation has seen, so that later answers do not repeat it.

    Only the last few answers count: older ones may have left the reader's context.
    """

    task: str = ""
    turn: int = 0
    #: Turn in which a statement was last shown.
    notes: dict[str, int] = field(default_factory=dict)
    #: Questions with their words and the turn they were asked in.
    queries: list[tuple[str, frozenset[str], int]] = field(default_factory=list)

    def start(self, task: str) -> None:
        """Begin again, for instance after the conversation was compacted."""
        self.task, self.turn = task, 0
        self.notes.clear()
        self.queries.clear()

    def seen(self, ident: str) -> bool:
        """Whether a statement was in one of the last answers."""
        return ident in self.notes and self.turn - self.notes[ident] <= SESSION_TURNS

    def show(self, idents: list[str]) -> None:
        """Remember statements as shown now."""
        self.notes.update(dict.fromkeys(idents, self.turn))

    def ask(self, query: str, terms: list[str]) -> str:
        """Remember a question and return an earlier one with nearly the same words."""
        self.turn += 1
        words = frozenset(terms)
        near = ""
        for old, known, turn in reversed(self.queries):
            if self.turn - turn <= SESSION_TURNS and len(words & known) >= 0.5 * len(words | known):
                near = old
                break
        self.queries.append((query, words, self.turn))
        return near

    def about(self) -> str:
        """Return what the reader is looking for: the last question, else the task."""
        return self.queries[-1][0] if self.queries else self.task


#: Answers after which a statement may be shown again.
SESSION_TURNS = 8


class Budget:
    """Collect lines until an estimated token budget is spent."""

    def __init__(self, tokens: int) -> None:
        self.tokens = tokens
        self.used = 0
        self.lines: list[str] = []
        self.dropped = 0

    def add(self, line: str = "") -> bool:
        """Append a line if it fits; count it as dropped otherwise."""
        cost = estimate_tokens(line) + 1
        if self.used + cost > self.tokens:
            self.dropped += 1
            return False
        self.used += cost
        self.lines.append(line)
        return True

    def text(self, hint: str = "") -> str:
        """Join the lines and mention what did not fit."""
        lines = list(self.lines)
        if self.dropped:
            lines.append(f"……（篇幅所限省略 {self.dropped} 行{hint}）")
        return "\n".join(lines).rstrip() + "\n"


def _node_label(n: Node) -> str:
    return f"{n.name}（{n.id}）"


def _owner_label(m: Map, ident: str) -> str:
    if ident in m.nodes:
        return _node_label(m.nodes[ident])
    e = m.edges[ident]
    return f"{m.nodes[e.source].name} → {e.name} → {m.nodes[e.target].name}（{e.id}）"


def _domain_name(m: Map, domain: str) -> str:
    return m.domains[domain].name if domain in m.domains else "未分域"


#: Groups made by the build for files with the same text; they are copies, not versions.
SAME_TEXT = "cg_"
#: Names of groups made by the build say nothing to a reader.
GENERATED = re.compile(r"[a-z]g_[0-9a-f]{10}")


def _source_tag(m: Map, s: Source) -> str:
    tags = [SOURCE_LABELS[s.role]]
    if s.version_group.startswith(SAME_TEXT):
        tags.append("另有正文相同的文件")
    elif s.version_group:
        group = m.versions[s.version_group]
        if len(group) > 1 and not any(g.authoritative for g in group):
            tags.append("有多个版本，现行版未确认")
        elif len(group) > 1:
            tags.append("权威版本" if s.authoritative else "非权威版本")
    if not s.parsed:
        tags.append("未解析")
    return "·".join(tags)


def _segment_label(m: Map, seg_id: str) -> str:
    seg = m.segments[seg_id]
    title = seg.title or (seg.heading_path[-1] if seg.heading_path else "")
    return f"{seg_id}「{clip(title, 30)}」" if title else seg_id


def _version_notes(m: Map, paths: list[str]) -> list[str]:
    notes = []
    for group in dict.fromkeys(m.sources[p].version_group for p in paths if p in m.sources):
        members = m.versions.get(group, []) if group else []
        if len(members) < 2:
            continue
        chosen = [s.path for s in members if s.authoritative]
        if group.startswith(SAME_TEXT):
            more = f" 等 {len(members)} 份" if len(members) > 4 else ""
            names = "、".join(s.path for s in members[:4])
            notes.append(f"正文几乎相同，只有标题或编号不同，看一份即可：{names}{more}")
            continue
        name = "" if GENERATED.fullmatch(group) else f"「{group}」"
        head = f"版本提醒：{len(members)} 份文件属于同一版本组{name}"
        notes.append(head + (f"，权威版本是 {chosen[0]}" if chosen else "，未标注权威版本"))
    return notes


def _evidence_paths(m: Map, refs: list[EvidenceRef]) -> list[str]:
    return list(dict.fromkeys(m.segments[r.segment].source for r in refs))


def _best_evidence(m: Map, refs: list[EvidenceRef], count: int) -> list[EvidenceRef]:
    ordered = sorted(
        {r.segment: r for r in refs}.values(),
        key=lambda r: (
            ROLE_PRIORITY[r.role],
            not m.sources[m.segments[r.segment].source].authoritative,
            r.segment,
        ),
    )
    return ordered[:count]


def _edge_line(m: Map, e: Edge, node_id: str, compact: bool = False) -> str:
    if e.source == node_id:
        other = m.nodes[e.target]
        head = f"→ {e.name} → {_node_label(other)}"
    else:
        other = m.nodes[e.source]
        head = f"← {_node_label(other)} {e.name} 本节点"
    if compact:
        return head
    extra = f" [{e.cardinality}]" if e.cardinality else ""
    summary = f" — {clip(e.summary, 50)}" if e.summary else ""
    return f"{head}{extra}{summary}（关系 {e.id}）"


def _edges_of(m: Map, node_id: str) -> list[Edge]:
    edges = m.out_edges.get(node_id, []) + m.in_edges.get(node_id, [])
    return sorted(edges, key=lambda e: (-m.importance[e.id], e.id))


def _data_line(d: DataRef) -> str:
    parts = ["、".join(d.files)]
    if d.table:
        parts.append(f"表 {d.table}")
    if d.header_row:
        parts.append(f"表头第 {d.header_row} 行")
    if d.rows is not None:
        parts.append(f"有效 {d.rows} 行")
    line = "；".join(parts)
    return line + (f"。{d.note}" if d.note else "")


# ---------------------------------------------------------------- search view


def _pairs(text: str) -> set[str]:
    flat = normalize(text)
    return {flat[i : i + 2] for i in range(len(flat) - 1)}


def _facts(m: Map, n: Node, query: str, matched: list[str]) -> list[Note]:
    """Rank the statements of a node that bear on a query, best first.

    The node's own name is left out: every statement is about that already.
    """
    own = normalize(n.name)
    terms = m.tokenizer.query_terms(query)
    asked = {normalize(t): m.rarity(t) for t in terms}
    asked = {t: w for t, w in asked.items() if t not in own} or asked
    total = sum(asked.values()) or 1.0
    order = {ident: i for i, ident in enumerate(matched)}
    scored = []
    for i, note in enumerate(n.notes):
        flat = normalize(f"{note.text} {note.condition}")
        around = normalize(origin(m, note))
        score = sum(
            w * (1 if t in flat else SOURCE_WORD if t in around else 0) for t, w in asked.items()
        )
        score /= total
        if score >= FACT_MIN or note.id in order:
            place = order.get(note.id, 999)
            scored.append((-round(score + 0.1 * m.note_weight(note), 2), place, i, note))
    return [x[3] for x in sorted(scored, key=lambda x: x[:3])]


def _snippet(text: str, terms: list[str], size: int = 110) -> str:
    """Return the part of a passage that holds most of the words asked for."""
    flat = re.sub(r"(\|\s*:?-{3,}:?\s*)+\|?|\s+", " ", text).strip()
    if len(flat) <= size:
        return flat
    low = flat.lower()
    words = [re.escape(t) for t in terms if len(t) >= 2]
    places = sorted({x.start() for t in words for x in re.finditer(t, low)})
    if not places:
        return clip(flat, size)

    def gain(start: int) -> int:
        return len({t for t in terms if len(t) >= 2 and t in low[start : start + size]})

    start = max(places, key=lambda p: (gain(max(0, p - 15)), -p))
    start = max(0, start - 15)
    part = flat[start : start + size]
    return ("…" if start else "") + part + ("…" if start + size < len(flat) else "")


def _absent(m: Map, terms: list[str]) -> list[str]:
    """Return the words of a question that occur nowhere in the workspace."""
    return [t for t in terms if len(t) >= 2 and not m.fts(fts_query([t]), 1, ALL_UNITS)]


def render_search(
    m: Map,
    result: SearchResult,
    files: list[FileHit] | None = None,
    session: Session | None = None,
) -> str:
    """Render ranked hits: statements first, then passages and files."""
    out = Budget(SEARCH_TOKENS)
    near = session.ask(result.query, result.terms) if session else ""
    out.add(f"搜索「{clip(result.query, 40)}」")
    absent = _absent(m, result.terms)
    if absent and len(absent) * 2 >= len(result.terms):
        out.add(f"工作区里没有出现过：{'、'.join(absent[:6])}。换说法再搜多半也没有。")
    if near:
        out.add(f"与前面搜过的「{clip(near, 40)}」几乎相同，只列新内容；没有新内容就不必再搜。")
    if not result.hits and not files:
        out.add("没有找到相关内容。可以直接查看文件，或换更短的关键词。")
        unparsed = sum(1 for s in m.sources.values() if not s.parsed)
        if unparsed:
            out.add(f"注意：有 {unparsed} 份文件未解析，图谱里没有它们的内容。")
        return out.text()
    if not result.direct and result.hits:
        out.add("没有直接对应的内容，下面只是相近的。工作区里可能没有规定，可按任务要求自行处理。")
    shown: list[str] = []
    texts: set[str] = set()
    named: set[str] = set()

    def fresh(note: Note) -> bool:
        # One statement may sit on several nodes.
        return normalize(note.text) not in texts and not (session and session.seen(note.id))

    def state(note: Note, indent: str = "", tail: str = "") -> None:
        texts.add(normalize(note.text))
        line = _note_line(m, note, NOTE_LABELS[note.type], cites=1, named=named)
        if tail:
            line += _row(m, note, result.query)
        if out.add(indent + line + tail):
            shown.append(note.id)

    leads = [m.notes[i] for i in result.leads]
    first = [(owner, note) for owner, note in leads if fresh(note)]
    if first:
        out.add("最相关的条目：")
        for owner, note in first:
            state(note, tail=f"｜属于 {_owner_label(m, owner)}")
    given = [note for _, note in leads if session and session.seen(note.id)]
    if given:
        texts.update(normalize(x.text) for x in given)
        out.add("前面已给出、与此仍相关：" + "；".join(f"「{clip(x.text, 40)}」" for x in given))
    led = {owner for owner, _ in leads}
    rank = 0
    number = 0
    for hit in result.hits:
        if hit.kind == "node":
            n = m.nodes[hit.target]
            facts = _facts(m, n, result.query, hit.notes)
            if not facts and not n.data and hit.tier > 0:
                continue  # A name and a summary would not answer anything.
            # What is known already must not take the place of what is not.
            new: list[Note] = []
            for note in facts:
                if fresh(note) and all(normalize(note.text) != normalize(x.text) for x in new):
                    new.append(note)
            new = new[: FACTS[min(rank, len(FACTS) - 1)]]
            if not new and not n.data and n.id in led:
                continue  # Its statements lead the answer.
            rank += 1
            number += 1
            about = "" if new else f" — {clip(n.summary, 60)}" if n.summary else ""
            if not out.add(f"{number}. {_node_label(n)}{about}"):
                break
            for note in new:
                state(note, "   ")
            if rank <= 2:
                for d in n.data[:1]:
                    out.add("   - 数据：" + clip(_data_line(d), 160))
        elif hit.kind == "edge":
            e = m.edges[hit.target]
            src, dst = m.nodes[e.source], m.nodes[e.target]
            tail = f" — {clip(e.summary, 60)}" if e.summary else ""
            number += 1
            out.add(f"{number}. {_node_label(src)} → {e.name} → {_node_label(dst)}{tail}")
        else:
            seg = m.segments[hit.target]
            text = _snippet(m.segment_text(seg.id).text, result.terms)
            number += 1
            out.add(f"{number}. 原文 {_segment_label(m, seg.id)}（{seg.source}）：{text}")
    if files:
        out.add("文件：")
        for f in files:
            out.add(_file_hit_line(m, f, 40))
    old = [p for i in shown for p in _evidence_paths(m, m.notes[i][1].evidence)]
    old = [p for p in old if not m.sources[p].authoritative]
    for line in _version_notes(m, [*(f.best for f in files or []), *old]):
        out.add(line)
    if session:
        session.show(shown)
    return out.text()


def run_search(
    m: Map,
    query: str,
    limit: int = SEARCH_LIMIT,
    vector: VectorIndex | None = None,
    session: Session | None = None,
) -> str:
    """Search and render in one call."""
    result = search(m, query, limit, vector=vector, caps=SEARCH_CAPS)
    nodes = [h.target for h in result.hits if h.kind == "node"][:3]
    files = search_files(m, query, SEARCH_FILES, vector=vector, nodes=nodes)
    files = [f for f in files if f.score >= FILE_CUTOFF * files[0].score]
    return render_search(m, result, files, session)


# -------------------------------------------------------------- overview view


def _domain_rules(m: Map, ids: list[str]) -> list[tuple[Node, Note]]:
    """Return rules of the given nodes, nodes in the given order, notes as written."""
    return [(m.nodes[i], note) for i in ids for note in m.nodes[i].notes if note.type == "rule"]


def _domain_files(m: Map, ids: list[str], count: int) -> list[str]:
    files: list[str] = []
    for i in sorted(ids, key=lambda x: -m.importance[x]):
        for d in m.nodes[i].data:
            files.extend(d.files)
    return list(dict.fromkeys(files))[:count]


def _file_hit_line(m: Map, hit: FileHit, size: int = 60) -> str:
    """Describe a ranked file, or a whole series with its best member."""
    src = m.sources[hit.best]
    if len(hit.paths) == 1:
        about = clip(m.purpose(hit.best) or src.issue, size)
        tail = f" — {about}" if about else ""
        return f"- {hit.best} [{_source_tag(m, src)}]{tail}"
    tail = _sample_text(m, hit.best, size)
    if len(hit.paths) <= 6:
        names = _family_label(hit.paths)
    else:
        folder = os.path.commonpath([str(PurePosixPath(p).parent) for p in hit.paths])
        inside = [p.removeprefix(folder + "/") for p in hit.paths]
        names = (f"{folder}/ 下的 " if folder else "") + _member_names(inside, 4, big=True)
        if not any(hit.best.endswith(x) and x in names for x in inside):
            names += f"；最相关 {PurePosixPath(hit.best).name}"
    return f"- {names}（成套，共 {len(hit.paths)} 份）[{_source_tag(m, src)}]{tail}"


def _sample_text(m: Map, path: str, size: int) -> str:
    """Tell what a series holds by the one member that was described, and say which."""
    about = clip(m.purpose(path), size)
    return f" — 以 {PurePosixPath(m.described_by(path)).name} 为例：{about}" if about else ""


def _natural(name: str) -> list[tuple[int, str]]:
    """Order names as people do: 9 before 10."""
    return [(int(x), "") if x.isdigit() else (0, x) for x in re.split(r"([0-9]+)", name)]


def _member_names(paths: list[str], count: int = 14, big: bool = False) -> str:
    """Name the files of a folder, those that differ only by numbers once.

    With *big*, the largest groups come first.
    """
    kinds: dict[str, list[str]] = {}
    for name in paths:
        kinds.setdefault(re.sub(r"\d+", "#", name), []).append(name)
    shown = []
    for names in sorted(kinds.values(), key=lambda x: -len(x)) if big else kinds.values():
        names.sort(key=_natural)
        last = names[-1].rsplit("/", 1)[-1]
        shown.append(f"{names[0]} … {last} 共 {len(names)} 份" if len(names) > 1 else names[0])
    return "、".join(shown[:count]) + ("、……" if len(shown) > count else "")


#: Caveats of files further down the list are more often noise than help.
CAVEAT_FILES = 6
#: Character pairs a caveat must share with the task.
CAVEAT_WORDS = 3


def _file_caveats(
    m: Map, files: list[FileHit], task: str, limit: int = 3
) -> list[tuple[str, Note]]:
    """Pick what to watch out for in the files most likely to be used, best file first."""
    rank = {p: i for i, h in enumerate(files) for p in h.paths}
    asked = _pairs(task)
    found: dict[str, tuple[int, float, str, Note]] = {}
    for _, note in m.graph.notes():
        if note.type != "caveat":
            continue
        near = [p for p in _evidence_paths(m, note.evidence) if p in rank]
        if near and len(asked & _pairs(note.text)) >= CAVEAT_WORDS:
            path = min(near, key=lambda p: (rank[p], p))
            found.setdefault(note.text, (rank[path], -m.note_weight(note), path, note))
    taken: Counter[int] = Counter()
    out: list[tuple[str, Note]] = []
    for place, _, path, note in sorted(found.values(), key=lambda x: (x[0], x[1], x[3].id)):
        taken[place] += 1
        if taken[place] <= 2 and len(out) < limit:
            out.append((path, note))
    return out


#: Files and folders of a task, and the share of the best score a folder must reach.
TASK_FILES = 8
TASK_FOLDERS = 4
FOLDER_CUTOFF = 0.2
#: Files of one folder described in a line of their own.
DESCRIBED = 5


def _folder_block(
    m: Map, folder: FolderHit, hits: list[FileHit], out: Budget, listed: set[str]
) -> set[str]:
    """Write a folder with its matching files first; return the files named.

    Files *listed* before, in a folder inside or around this one, are left out.
    """
    inside = set(folder.files)
    best = [h for h in hits if h.best in inside and h.best not in listed][:DESCRIBED]
    out.add(f"### {folder.path}/（{len(folder.files)} 份）")
    done: set[str] = set()
    for h in best:
        mine = [p for p in h.paths if p in inside]
        name = h.best.removeprefix(folder.path + "/")
        tag = _source_tag(m, m.sources[h.best])
        about = clip(m.purpose(h.best), 50)
        tail = f" — {about}" if about else ""
        if len(mine) > 1:
            names = _member_names([p.removeprefix(folder.path + "/") for p in mine], 4, big=True)
            one = names.endswith(f" 共 {len(mine)} 份")
            name = f"成套：{names}" if one else f"成套 {len(mine)} 份：{names}"
            tail = _sample_text(m, h.best, 50)
        if out.add(f"- {name} [{tag}]{tail}"):
            done.update(mine)
            if len(mine) < len(h.paths):
                done.add(h.best)
    rest = [p for p in folder.files if p not in done and p not in listed]
    if rest:
        label = "- 还有：" if best else "- "
        out.add(label + _member_names([p.removeprefix(folder.path + "/") for p in rest]))
    return done | set(folder.files)


@dataclass
class Material:
    """What the map proposes for one task."""

    nodes: list[str]
    files: list[FileHit]
    folders: list[FolderHit]


def find_material(m: Map, task: str, vector: VectorIndex | None = None) -> Material:
    """Match a task with nodes, files and folders, best first."""
    found = search(m, task, limit=20, vector=vector)
    ids = [h.target for h in found.hits if h.kind == "node"][:5]
    files = search_files(m, task, 12, vector=vector, nodes=ids)
    folders = search_folders(m, task, files, TASK_FOLDERS, vector=vector)
    folders = [f for f in folders if f.score >= FOLDER_CUTOFF * folders[0].score]
    return Material(ids, files[:TASK_FILES], folders)


def _unsure(note: Note) -> str:
    """Mark a statement that was not checked against its source."""
    return "" if note.status == "verified" else f"[{STATUS_LABELS[note.status]}] "


def _task_overview(m: Map, task: str, budget: int, vector: VectorIndex | None) -> str:
    """Point to the files and nodes of one task; the rest of the map stays in the background."""
    out = Budget(budget)
    found = find_material(m, task, vector)
    ids, files, folders = found.nodes, found.files, found.folders
    out.add(f"按任务从 {len(m.sources)} 份文件中匹配出的材料，可能有遗漏或多余，请结合任务判断。")
    out.add()
    out.add("## 相关文件夹")
    listed: set[str] = set()
    for f in folders:
        listed |= _folder_block(m, f, files, out, listed)
    others = [h for h in files if h.best not in listed]
    if others:
        out.add()
        out.add("## 其他文件夹里的文件" if folders else "## 文件")
        for h in others:
            out.add(_file_hit_line(m, h, 50))
    if not files and not folders:
        out.add("没有找到直接相关的文件，可直接查看目录。")
    for line in _version_notes(m, [h.best for h in files]):
        out.add(line)
    caveats = _file_caveats(m, files[:CAVEAT_FILES], task)
    if caveats:
        out.add()
        out.add("## 使用时注意")
        for path, note in caveats:
            out.add(f"- {_unsure(note)}{clip(note.text, 90)}（{PurePosixPath(path).name}）")
    if ids:
        out.add()
        out.add("## 相关节点")
        for i in ids:
            n = m.nodes[i]
            out.add(f"- {_node_label(n)} — {clip(n.summary, 40)}")
    out.add()
    out.add(USAGE)
    return out.text()


def overview(
    m: Map,
    task: str = "",
    budget: int = 2500,
    vector: VectorIndex | None = None,
    session: Session | None = None,
) -> str:
    """Summarize the workspace, or point to what one task needs."""
    if session:
        session.start(task.strip())
    if task.strip():
        return _task_overview(m, task, min(budget, TASK_TOKENS), vector)
    g = m.graph
    out = Budget(budget)
    out.add(f"# 工作区：{g.workspace.name}")
    if g.workspace.summary:
        out.add(g.workspace.summary)
    notes = [note for _, note in g.notes()]
    by_type = Counter(note.type for note in notes)
    core = sum(1 for n in g.nodes if n.relevance == "core")
    unparsed = [s for s in g.sources if not s.parsed]
    out.add(
        f"规模：节点 {len(g.nodes)}（核心 {core}）、关系 {len(g.edges)}、规则 {by_type['rule']}、"
        f"口径 {by_type['metric']}；文件 {len(g.sources)}（未解析 {len(unparsed)}）"
    )

    expanded = list(dict.fromkeys(n.domain for n in g.nodes)) if len(g.nodes) <= 20 else []

    out.add("")
    out.add("## 业务域")
    order = [d.id for d in g.domains] + ([""] if m.domain_nodes.get("") else [])
    order = sorted(order, key=lambda d: (d not in expanded, order.index(d)))
    for domain in order:
        ids = sorted(m.domain_nodes.get(domain, []), key=lambda i: (-m.importance[i], i))
        if not ids and domain:
            continue
        head = f"### [{domain}] " if domain else "### "
        d = m.domains.get(domain)
        summary = f" — {d.summary}" if d and d.summary else ""
        shared = "（共享）" if d and d.shared else ""
        out.add(f"{head}{_domain_name(m, domain)}{shared}{summary}")
        rules = _domain_rules(m, ids)
        files = _domain_files(m, ids, 3)
        if domain in expanded:
            for i in ids[:25]:
                n = m.nodes[i]
                out.add(f"- {_node_label(n)} [{KIND_LABELS[n.kind]}] — {clip(n.summary, 60)}")
            if len(ids) > 25:
                out.add(f'- ……另有 {len(ids) - 25} 个节点，用 get_node("{domain}") 查看')
            for node, note in rules[:6]:
                out.add(f"- 规则：{clip(note.text, 60)}（{node.name}）")
        else:
            names = "、".join(m.nodes[i].name for i in ids[:6])
            more = f" 等 {len(ids)} 个" if len(ids) > 6 else ""
            out.add(f"核心节点：{names}{more}；规则 {len(rules)} 条")
        if files:
            out.add("主要数据：" + "、".join(files))

    cross = [e for e in g.edges if m.nodes[e.source].domain != m.nodes[e.target].domain]
    if cross:
        out.add("")
        out.add("## 跨域关系")
        for e in sorted(cross, key=lambda x: (-m.importance[x.id], x.id))[:6]:
            src, dst = m.nodes[e.source], m.nodes[e.target]
            out.add(
                f"- {src.name}（{_domain_name(m, src.domain)}）→ {e.name} → "
                f"{dst.name}（{_domain_name(m, dst.domain)}）"
            )

    caveats = sorted(
        ((m.nodes[o], note) for o, note in g.notes() if note.type == "caveat" and o in m.nodes),
        key=lambda p: (-m.importance[p[0].id], p[1].id),
    )
    if caveats:
        out.add("")
        out.add("## 注意事项")
        for node, note in caveats[:5]:
            out.add(f"- {_unsure(note)}{clip(note.text, 80)}（{node.name}）")

    roles = Counter(SOURCE_LABELS[s.role] for s in g.sources)
    out.add("")
    out.add("## 文件")
    out.add("、".join(f"{k} {v}" for k, v in sorted(roles.items(), key=lambda p: (-p[1], p[0]))))
    for s in unparsed[:5]:
        out.add(f"- 未解析：{s.path}" + (f"（{s.issue}）" if s.issue else ""))
    out.add("")
    out.add(USAGE)
    return out.text("，用 search 或 get_node 查看")


# ------------------------------------------------------------------ get view


def _family_label(paths: list[str], count: int = 12) -> str:
    """Name the members of a file series that no simple pattern describes."""
    folder = os.path.commonpath([str(Path(p).parent) for p in paths])
    shown = [str(Path(p).relative_to(folder)) if folder else p for p in paths[:count]]
    more = "、……" if len(paths) > count else ""
    return f"{folder}/ 下的 {'、'.join(shown)}{more}"


def _file_entries(m: Map, n: Node) -> list[tuple[str, str, list[EvidenceRef], int]]:
    """Group a node's files: (path or glob, role, segment refs, file count)."""
    entries: dict[str, tuple[str, list[EvidenceRef], int]] = {}
    members: dict[str, str] = {}
    sets: dict[tuple[str, str], list[str]] = {}
    for ref in n.files:
        src = m.sources.get(ref.path)
        if src and src.series:
            sets.setdefault((src.series, ref.role), []).append(ref.path)
    for (_, role), paths in sets.items():
        if len(paths) > 3:
            label = _family_label(paths)
            entries[label] = (role, [], len(paths))
            members.update(dict.fromkeys(paths, label))
    for ref in n.files:
        if ref.path in members:
            continue
        matched = m.graph.matches_source(ref.path)
        if len(matched) > 3:
            entries[ref.path] = (ref.role, [], len(matched))
        else:
            for p in matched:
                entries.setdefault(p, (ref.role, [], 1))
    for d in n.data:
        for f in d.files:
            matched = m.graph.matches_source(f)
            if len(matched) > 3:
                entries.setdefault(f, ("data", [], len(matched)))
            else:
                for p in matched:
                    if p not in members:
                        entries.setdefault(p, ("data", [], 1))
    for ref in m.node_evidence(n.id):
        path = m.segments[ref.segment].source
        family = next(
            (k for k, v in entries.items() if v[2] > 1 and fnmatch.fnmatchcase(path, k)), None
        )
        key = family or members.get(path, path)
        role, refs, count = entries.get(key, (ref.role, [], 1))
        if ROLE_PRIORITY[ref.role] < ROLE_PRIORITY[role]:
            role = ref.role
        if all(r.segment != ref.segment for r in refs):
            refs.append(ref)
        entries[key] = (role, refs, count)

    def order(item: tuple[str, tuple[str, list[EvidenceRef], int]]) -> tuple[int, bool, str]:
        path, (role, _, _) = item
        src = m.sources.get(path)
        return (ROLE_PRIORITY[role], not (src.authoritative if src else False), path)

    return [(p, r, refs, c) for p, (r, refs, c) in sorted(entries.items(), key=order)]


def _file_name(m: Map, path: str) -> str:
    """Return the title of a document, or its file name."""
    src = m.sources[path]
    return f"《{src.title.strip('《》')}》" if src.title else path.rsplit("/", 1)[-1]


def _origins(m: Map, notes: list[Note]) -> list[str]:
    """Describe the documents that a node's notes come from."""
    paths = Counter(
        p for n in notes for p in {m.segments[r.segment].source for r in n.evidence if r.quote}
    )
    lines = []
    for path, count in paths.most_common(8):
        src = m.sources[path]
        about = f" — {src.applies}" if src.applies else ""
        lines.append(f"- {_file_name(m, path)}：{count} 条{about}")
    return lines


#: Kinds of sources that do not bind the people of the workspace.
OUTSIDE = ("参考资料", "外部法规或政府文件")


def _scope(source: Source) -> str:
    """Tell for whom and when a source holds, as far as it says so itself."""
    kind, *rest = source.applies.split("；") if source.applies else [""]
    said = dict(x.split("：", 1) for x in [kind, *rest] if "：" in x)
    parts = [] if "：" in kind or kind == "内部制度" else [kind]
    if said.get("发布") and (kind in OUTSIDE or "：" in kind):
        parts.append(clip(said["发布"], 16))
    if said.get("适用"):
        parts.append("适用：" + clip(said["适用"].removeprefix("适用于"), 24))
    if said.get("时间"):
        parts.append(clip(said["时间"], 20))
    return "，".join(x for x in parts if x)


def _note_line(
    m: Map, note: Note, label: str = "", cites: int = 1, named: set[str] | None = None
) -> str:
    """Render a statement; what the text already says is not repeated.

    With *named*, the scope of a source is told once, where the source appears first.
    """
    parts = [f"{label}：{note.text}" if label else note.text]
    if note.condition and note.condition not in note.text:
        parts.append(f"条件：{note.condition}")
    if note.value and note.value not in note.text:
        parts.append(f"值：{note.value}{note.unit}")
    if note.exceptions:
        parts.append("例外：" + "；".join(note.exceptions))
    if note.status != "verified":
        parts.append(STATUS_LABELS[note.status])
    if note.evidence:
        places: list[str] = []
        # The source that counts most is the one the statement was ranked by.
        refs = sorted(note.evidence, key=lambda r: -m.binding[m.segments[r.segment].source])
        for ref in refs[:cites]:
            path = m.segments[ref.segment].source
            kind = m.sources[path].applies.split("；")[0]
            mark = kind if kind in OUTSIDE else ""
            if named is not None and path not in named:
                named.add(path)
                mark = _scope(m.sources[path])
            mark = f"（{mark}）" if mark else ""
            cite = f"{_file_name(m, path)}{mark} {ref.segment}"
            if cite not in places:
                places.append(cite)
        files = {m.segments[r.segment].source for r in note.evidence}
        more = f" 等 {len(files)} 份文件" if len(files) > cites else ""
        parts.append("来源 " + "；".join(places) + more)
    return "- " + "｜".join(parts)


def _row(m: Map, note: Note, query: str) -> str:
    """Quote the source line of a statement if words of the question stand only there."""
    said = normalize(f"{note.text} {note.condition}")
    line = passage(m, note)
    found = normalize(line)
    asked = (normalize(t) for t in m.tokenizer.query_terms(query))
    if not any(len(t) > 1 and t in found and t not in said for t in asked):
        return ""
    return f"｜原文：{clip(' '.join(line.split()), 120)}"


def _append_texts(m: Map, out: Budget, refs: list[EvidenceRef], limit: int) -> None:
    out.add("")
    out.add("## 原文")
    spent = 0
    for ref in _best_evidence(m, refs, 8):
        seg = m.segment_text(ref.segment)
        if spent and spent + seg.tokens > limit:
            out.add(f'（其余段落未展开，用 read 读取，例如 read("{ref.segment}")）')
            break
        out.add(f"### {_segment_label(m, ref.segment)}（{seg.segment.source}，{seg.tokens} token）")
        if seg.stale:
            out.add("提醒：文件在建图后已修改，内容可能过期。")
        for line in seg.text.splitlines():
            if line.strip():
                out.add(line)
        spent += seg.tokens


def _attributes(m: Map, n: Node, about: str) -> list[str]:
    """Describe attributes in short lines, the ones asked for first when there are many."""
    chosen = list(n.attributes)
    if len(chosen) > MAX_ATTRIBUTES:
        asked = _pairs(about)
        score = {
            id(a): len(asked & _pairs(f"{a.name}{a.column}{a.description}")) + 3 * a.key
            for a in chosen
        }
        best = sorted(chosen, key=lambda a: -score[id(a)])[:MAX_ATTRIBUTES]
        chosen = [a for a in chosen if any(a is b for b in best)]
    lines = []
    for a in chosen:
        facts = [f"列 {a.column}"] if a.column and a.column != a.name else []
        facts += ["主键"] if a.key else []
        facts += [a.unit] if a.unit else []
        head = a.name + (f"（{'，'.join(facts)}）" if facts else "")
        about_ = clip(a.description, 40)
        if a.values:
            about_ += ("；" if about_ else "") + "取值 " + clip("、".join(a.values), 60)
        lines.append(f"- {head}" + (f"：{about_}" if about_ else ""))
    left = [a.name for a in n.attributes if not any(a is b for b in chosen)]
    if left:
        lines.append("- 还有：" + clip("、".join(left), 160))
    return lines


def _choose_notes(m: Map, n: Node, about: str, room: int) -> list[Note]:
    """Pick the statements that fit, those on the question first, then the binding ones."""
    asked = _pairs(about) - _pairs(n.name)

    def rank(note: Note) -> tuple[float, int, float]:
        text = _pairs(note.text + note.condition)
        near = len(asked & text) / max(6, len(asked)) if asked else 0.0
        place = NOTE_ORDER.index(note.type) if note.type != "caveat" else 1
        return -round(near + 0.3 * m.note_weight(note), 3), place, -len(note.evidence)

    out: list[Note] = []
    texts: set[str] = set()
    for note in sorted(n.notes, key=rank):
        cost = estimate_tokens(_note_line(m, note)) + 1
        if normalize(note.text) in texts or (out and cost > room):
            continue
        texts.add(normalize(note.text))
        room -= cost
        out.append(note)
        if room < 40:
            break
    return out


def node_view(
    m: Map, node_id: str, text_tokens: int = 0, budget: int = NODE_TOKENS, about: str = ""
) -> str:
    """Render one node: attributes, data, the statements that matter, relations and files."""
    n = m.nodes[node_id]
    out = Budget(budget + text_tokens)
    out.add(f"# {_node_label(n)}")
    status = "" if n.status == "verified" else f"｜{STATUS_LABELS[n.status]}"
    out.add(f"{KIND_LABELS[n.kind]}｜业务域：{_domain_name(m, n.domain)}{status}")
    if n.aliases:
        out.add("别名：" + "、".join(n.aliases[:6]))
    if n.summary:
        out.add(n.summary)
    if n.description:
        out.add(n.description)
    if n.data:
        out.add("")
        out.add("## 数据")
        for d in n.data[:6]:
            out.add("- " + clip(_data_line(d), 300))
        if len(n.data) > 6:
            out.add(f"- ……另有 {len(n.data) - 6} 张表")
    if n.attributes:
        out.add("")
        out.add(f"## 属性（{len(n.attributes)}）")
        for line in _attributes(m, n, about):
            out.add(line)
    if n.notes:
        # Relations and files keep a fifth of the room.
        chosen = _choose_notes(m, n, about, max(200, int(0.8 * budget) - out.used))
        origins = _origins(m, chosen)
        if len(origins) > 1:
            out.add("")
            out.add("## 条目出自（来源不同，适用范围可能不同）")
            for line in origins[:MAX_ORIGINS]:
                out.add(line)
        for note_type in NOTE_ORDER:
            group = [x for x in chosen if x.type == note_type]
            if group:
                out.add("")
                total = sum(x.type == note_type for x in n.notes)
                out.add(f"## {NOTE_LABELS[note_type]}（{total}）")
                for note in group:
                    out.add(_note_line(m, note))
        left = Counter(x.type for x in n.notes) - Counter(x.type for x in chosen)
        if left:
            kinds = "、".join(f"{NOTE_LABELS[t]} {left[t]} 条" for t in NOTE_ORDER if left[t])
            out.add(f'另有{kinds}没有列出。想看某一方面，用 get_node("{n.id}", about="具体问题")。')
    edges = _edges_of(m, n.id)
    if edges:
        out.add("")
        out.add(f"## 关系（{len(edges)}）")
        for e in edges[:MAX_EDGES]:
            line = "- " + _edge_line(m, e, n.id, compact=True)
            if e.join:
                line += f"｜关联：{e.join}"
            out.add(line)
    entries = _file_entries(m, n)
    if entries:
        out.add("")
        out.add(f"## 相关文件（{len(entries)}）")
        for path, role, refs, count in entries[:MAX_FILES]:
            if count > 1:
                out.add(f"- {path}（{count} 份）[{ROLE_LABELS[role]}]")
                continue
            src = m.sources[path]
            # Statements name their passages; without statements the evidence does.
            place = "" if n.notes or not refs else f"，段落 {_segment_label(m, refs[0].segment)}"
            out.add(f"- {path} [{_source_tag(m, src)}]{place}")
        if len(entries) > MAX_FILES:
            out.add(f"- ……另有 {len(entries) - MAX_FILES} 份")
        for line in _version_notes(m, [p for p, _, _, c in entries[:MAX_FILES] if c == 1]):
            out.add(line)
    if text_tokens:
        _append_texts(m, out, m.node_evidence(n.id), text_tokens)
    return out.text()


def edge_view(m: Map, edge_id: str, text_tokens: int = 0) -> str:
    """Render one relation with both endpoints, notes and evidence."""
    e = m.edges[edge_id]
    src, dst = m.nodes[e.source], m.nodes[e.target]
    out = Budget(NODE_TOKENS + text_tokens)
    out.add(f"# {src.name} → {e.name} → {dst.name}（关系 {e.id}）")
    facts = [f"类别：{CATEGORY_LABELS[e.category]}"]
    if e.cardinality:
        facts.append(f"数量关系：{e.cardinality}")
    if e.inverse_name:
        facts.append(f"反向名称：{e.inverse_name}")
    facts.append(STATUS_LABELS[e.status])
    out.add("｜".join(facts))
    if e.summary:
        out.add(e.summary)
    if e.join:
        out.add(f"关联方式：{e.join}")
    out.add(f"起点：{_node_label(src)} — {clip(src.summary, 60)}")
    out.add(f"终点：{_node_label(dst)} — {clip(dst.summary, 60)}")
    for note_type in NOTE_ORDER:
        group = [x for x in e.notes if x.type == note_type]
        if group:
            out.add("")
            out.add(f"## {NOTE_LABELS[note_type]}（{len(group)}）")
            for note in group:
                out.add(_note_line(m, note))
    refs = list(e.evidence) + [r for note in e.notes for r in note.evidence]
    if refs:
        out.add("")
        out.add("## 证据")
        for ref in _best_evidence(m, refs, 6):
            seg = m.segments[ref.segment]
            quote = f"：“{clip(ref.quote, 60)}”" if ref.quote else ""
            out.add(
                f"- {_segment_label(m, ref.segment)}（{seg.source}，"
                f"{m.segment_tokens(ref.segment)} token，{ROLE_LABELS[ref.role]}）{quote}"
            )
    if text_tokens:
        _append_texts(m, out, refs, text_tokens)
    return out.text()


def domain_view(m: Map, domain_id: str) -> str:
    """Render one domain with all its nodes, rules, data files and bridges."""
    d = m.domains[domain_id]
    ids = sorted(m.domain_nodes.get(domain_id, []), key=lambda i: (-m.importance[i], i))
    out = Budget(NODE_TOKENS)
    out.add(f"# 业务域 {d.name}（{d.id}）" + ("（共享）" if d.shared else ""))
    if d.summary:
        out.add(d.summary)
    out.add("")
    out.add(f"## 节点（{len(ids)}）")
    for i in ids:
        n = m.nodes[i]
        out.add(f"- {_node_label(n)} [{KIND_LABELS[n.kind]}] — {clip(n.summary, 60)}")
    rules = _domain_rules(m, ids)
    if rules:
        out.add("")
        out.add(f"## 规则（{len(rules)}）")
        for node, note in rules:
            out.add(f"- [{note.id}] {clip(note.text, 70)}（{node.name}）")
    files = _domain_files(m, ids, 10)
    if files:
        out.add("")
        out.add("## 数据文件")
        for f in files:
            out.add(f"- {f}")
    loose = [s for s in m.graph.sources if s.domain == domain_id and not m.file_nodes.get(s.path)]
    if loose:
        out.add("")
        out.add(f"## 没有节点提到的文件（{len(loose)}）")
        for s in loose[:MAX_LOOSE]:
            about = s.summary or s.issue
            out.add(f"- {s.path}" + (f" — {clip(about, 80)}" if about else ""))
        if len(loose) > MAX_LOOSE:
            out.add(f"- ……另有 {len(loose) - MAX_LOOSE} 份，可用 search 查找")
    bridges = [
        e
        for e in m.graph.edges
        if (m.nodes[e.source].domain == domain_id) != (m.nodes[e.target].domain == domain_id)
    ]
    if bridges:
        out.add("")
        out.add("## 与其他业务域的关系")
        for e in bridges:
            src, dst = m.nodes[e.source], m.nodes[e.target]
            out.add(
                f"- {src.name}（{_domain_name(m, src.domain)}）→ {e.name} → "
                f"{dst.name}（{_domain_name(m, dst.domain)}）"
            )
    return out.text()


def get_view(
    m: Map,
    ident: str,
    with_text: bool = False,
    about: str = "",
    session: Session | None = None,
) -> str:
    """Render nodes, edges, notes, domains or segments by ID, several separated by commas.

    A long node shows the statements on *about* first, by default on the last question.
    """
    about = about.strip() or (session.about() if session else "")
    idents = list(dict.fromkeys(x for x in re.split(r"[,，、;；\s]+", ident) if x))
    if len(idents) > 1 and any(m.kind_of(m.former.get(x, x)) for x in idents):
        shown = idents[:MAX_IDS]
        # Together they may take one and a half times the room of one.
        size = 3 * NODE_TOKENS // 2 // len(shown)
        room = TEXT_TOKENS // len(shown) if with_text else 0
        parts = [_one_view(m, x, room, size, about) for x in shown]
        if len(idents) > MAX_IDS:
            parts.append(f"一次最多查看 {MAX_IDS} 项，未显示：{'、'.join(idents[MAX_IDS:])}\n")
        return "\n".join(parts)
    return _one_view(m, ident.strip(), TEXT_TOKENS if with_text else 0, NODE_TOKENS, about)


def _one_view(m: Map, ident: str, text_tokens: int, budget: int, about: str = "") -> str:
    ident = m.former.get(ident, ident)
    kind = m.kind_of(ident)
    if kind == "node":
        return node_view(m, ident, text_tokens, budget, about)
    if kind == "edge":
        return edge_view(m, ident, text_tokens)
    if kind == "domain":
        return domain_view(m, ident)
    if kind == "note":
        owner, note = m.notes[ident]
        head = f"{NOTE_LABELS[note.type]} {note.id}，属于 "
        label = _node_label(m.nodes[owner]) if owner in m.nodes else f"关系 {owner}"
        return f'{head}{label}\n{_note_line(m, note)}\n用 get_node("{owner}") 查看所属对象。\n'
    if kind == "segment":
        seg = m.segments[ident]
        return (
            f"{ident} 是 {seg.source} 中的段落（{m.segment_tokens(ident)} token）。"
            f'用 read("{ident}") 读取原文。\n'
        )
    hits = search(m, ident, limit=3).hits
    lines = [f"未找到 ID「{ident}」。"]
    if hits:
        lines.append("可能是：" + "；".join(f"{h.target}" for h in hits))
    lines.append('用 search("关键词") 查找。')
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------- read view


def _pages(text: str, size: int) -> list[str]:
    pages: list[str] = []
    current: list[str] = []
    used = 0
    for line in text.splitlines() or [""]:
        pieces = [line]
        if estimate_tokens(line) > size:
            step = max(1, size)
            pieces = [line[i : i + step] for i in range(0, len(line), step)]
        for piece in pieces:
            cost = estimate_tokens(piece) + 1
            if current and used + cost > size:
                pages.append("\n".join(current))
                current, used = [], 0
            current.append(piece)
            used += cost
    pages.append("\n".join(current))
    return pages


def read_view(m: Map, seg_id: str, page: int = 1, page_tokens: int = 2000) -> str:
    """Return one page of a segment with its location and neighbours."""
    seg_id = seg_id.strip()
    if seg_id not in m.segments:
        if m.kind_of(seg_id):
            return (
                f'{seg_id} 不是段落 ID。用 get_node("{seg_id}") 查看，再从“相关文件”中选择段落。\n'
            )
        return f"未找到段落「{seg_id}」。用 search 或 get_node 获取段落 ID。\n"
    cached = m.segment_text(seg_id)
    seg = cached.segment
    src = m.sources[seg.source]
    pages = _pages(cached.text, page_tokens)
    if page < 1 or page > len(pages):
        return f"{seg_id} 共 {len(pages)} 页，请求的第 {page} 页不存在。\n"
    title = " / ".join([*seg.heading_path, seg.title] if seg.title else seg.heading_path)
    lines = [f"# 段落 {seg_id}" + (f"：{title}" if title else "")]
    lines.append(
        f"文件：{seg.source}（{_source_tag(m, src)}）｜位置：{seg.locator}｜"
        f"第 {page}/{len(pages)} 页｜约 {cached.tokens} token"
    )
    if cached.stale:
        lines.append("提醒：文件在建图后已修改，以下内容可能过期。")
    if cached.error:
        lines.append(f"解析失败：{cached.error}")
    lines += _version_notes(m, [seg.source])
    lines += ["---", pages[page - 1], "---"]
    same = [s.id for s in m.graph.segments if s.source == seg.source]
    index = same.index(seg_id)
    nav = []
    if index > 0:
        nav.append("上一段：" + _segment_label(m, same[index - 1]))
    if index + 1 < len(same):
        nav.append("下一段：" + _segment_label(m, same[index + 1]))
    if seg.parent:
        nav.append("上级：" + _segment_label(m, seg.parent))
    if nav:
        lines.append("｜".join(nav))
    if page < len(pages):
        lines.append(f'下一页：read("{seg_id}", page={page + 1})')
    owners = list(dict.fromkeys(m.segment_owners.get(seg_id, [])))
    if owners:
        labels = [_node_label(m.nodes[o]) if o in m.nodes else f"关系 {o}" for o in owners[:6]]
        lines.append("引用本段：" + "、".join(labels))
    return "\n".join(lines) + "\n"
