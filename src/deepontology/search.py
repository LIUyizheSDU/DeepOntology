"""Search nodes, edges and segments by name, full text, substring and meaning.

Four channels feed one ranking:

1. exact: a node name or alias contained in the query puts the node first
2. full text: FTS5 BM25 over jieba tokens of names, bodies and segment text
3. substring: query words and code-like identifiers inside names, attribute
   names, column names and file names
4. vector (optional): nearest cards in the sqlite-vec index

Exact name hits form tier 0. Everything else is fused with reciprocal rank
fusion: each channel counts a target once at its best rank, and further
matches in the same channel add only a small bonus, so a node with many
notes does not outrank a node that matches the question better. Small boosts
follow for importance, verified status and authoritative sources. Segment
hits also credit the nodes and edges that cite them.

Beside the ranked targets, the statements of the whole map are ranked by
themselves: the rule asked for may hang on a node that is not among the best.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from .i18n import pick, w
from .model import Note, normalize
from .store import Map, source_line
from .text import clip, fts_query, identifiers

if TYPE_CHECKING:
    from .embed import VectorIndex

#: Small fusion constant: candidate lists are short, so rank differences must count.
RRF_K = 10
#: Nearest cards taken from the vector index; the rest is semantic noise.
VECTOR_K = 12
WEIGHTS = {"exact": 2.0, "attribute": 1.2, "fts": 1.0, "vector": 1.0, "substring": 0.7}
#: Share of a channel's score that each further match of the same target adds.
REPEAT_BONUS = 0.15
MAX_REPEATS = 2
CAPS = {"node": 6, "edge": 4, "segment": 4}
#: Segments shown per file when the map has no nodes yet.
PER_FILE = 3
#: Hits scoring below this share of the best score are dropped after MIN_SHOWN.
CUTOFF = 0.35
MIN_SHOWN = 3
#: A name of two characters counts as asked for if it makes up this part of the question.
SHORT_NAME = 6
#: Share of a question's words, by rarity, that one hit must contain to answer it.
DIRECT = 0.4
#: Statements of the whole map that lead an answer, and the share of a question's words,
#: by rarity, that each must contain itself or in the names of its source and node. Reports
#: and outside documents speak of everything, so they must fit better to lead.
LEADS = 3
LEAD_MIN = 0.5
LEAD_MIN_OUTSIDE = 0.7
OUTSIDE_WEIGHT = 0.65
#: Statements taken from the full text and from the vector index, best first.
LEAD_FTS = 60
LEAD_VECTOR = 40
#: What the words found and the weight of the source add to the fused rank.
LEAD_WORDS = 0.08
LEAD_BINDING = 0.02
#: Factors for caveats nobody has checked, and for statements of a replaced version.
LEAD_UNCHECKED = 0.75
LEAD_REPLACED = 0.75
NOTE_LABELS = {
    "rule": "规则",
    "metric": "口径",
    "procedure": "流程",
    "caveat": "注意",
    "definition": "定义",
}
FIELD_LABELS = {
    "name": "名称",
    "alias": "别名",
    "attribute": "属性",
    "column": "数据列",
    "file": "文件",
}


@dataclass
class Hit:
    """One ranked result: a node, an edge or a segment."""

    target: str
    kind: str
    tier: int = 1
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    ranks: dict[str, list[int]] = field(default_factory=dict, repr=False)

    def fuse(self) -> float:
        """Return the fused score: best rank per channel plus capped repeats."""
        total = 0.0
        for channel, ranks in self.ranks.items():
            best, *rest = sorted(ranks)
            weight = WEIGHTS[channel]
            total += weight / (RRF_K + best)
            total += sum(REPEAT_BONUS * weight / (RRF_K + r) for r in rest[:MAX_REPEATS])
        return total

    def reason(self, text: str) -> None:
        """Record why the hit matched, once per distinct reason."""
        if text not in self.reasons:
            self.reasons.append(text)


@dataclass
class FileHit:
    """One ranked file, or a series of files that belong together."""

    paths: list[str]
    #: The member that matched best.
    best: str
    score: float


@dataclass
class SearchResult:
    """Ranked hits plus the query terms and the state of semantic search."""

    query: str
    terms: list[str]
    hits: list[Hit]
    total: int
    semantic: str
    #: Whether a hit covers a good part of the question, or all are only similar.
    direct: bool = True
    #: Statements of the whole map that fit best, whatever node they belong to.
    leads: list[str] = field(default_factory=list)


class _Collector:
    def __init__(self, m: Map) -> None:
        self.map = m
        self.hits: dict[str, Hit] = {}

    def add(self, target: str, channel: str, rank: int, reason: str, tier: int = 1) -> None:
        kind = self.map.kind_of(target)
        if kind not in {"node", "edge", "segment"}:
            return
        hit = self.hits.setdefault(target, Hit(target, kind))
        hit.tier = min(hit.tier, tier)
        hit.ranks.setdefault(channel, []).append(rank)
        hit.reason(reason)

    def unit(self, rank: int, channel: str, target: str, field_: str, detail: str) -> None:
        m = self.map
        if field_ == "note" and detail in m.notes:
            note = m.notes[detail][1]
            self.add(
                target,
                channel,
                rank,
                w("{0}「{1}」", w(NOTE_LABELS[note.type]), clip(note.text, 40)),
            )
            if target in self.hits and detail not in self.hits[target].notes:
                self.hits[target].notes.append(detail)
        elif field_ == "segment" and target in m.segments:
            seg = m.segments[target]
            label = seg.title or (seg.heading_path[-1] if seg.heading_path else seg.id)
            self.add(target, channel, rank, w("原文") if channel != "vector" else w("语义相近"))
            for owner in dict.fromkeys(m.segment_owners.get(target, [])):
                self.add(owner, channel, rank + 3, w("原文「{0}」（{1}）", clip(label, 24), target))
        elif field_ == "node":
            self.add(
                target, channel, rank, w("语义相近") if channel == "vector" else w("名称或摘要")
            )
        elif field_ == "edge":
            self.add(target, channel, rank, w("语义相近") if channel == "vector" else w("关系描述"))


def _coverage(m: Map, terms: list[str], hit: Hit) -> float:
    """Return which share of a question the words of a hit cover; rare words count more."""
    if hit.kind == "node":
        n = m.nodes[hit.target]
        said = [m.notes[i][1] for i in hit.notes[:4]]
        names = [n.name, *n.aliases, n.summary, *(a.name for a in n.attributes)]
        text = " ".join([*names, *(f"{x.text} {x.condition}" for x in said)])
    elif hit.kind == "edge":
        e = m.edges[hit.target]
        text = f"{m.nodes[e.source].name} {e.name} {m.nodes[e.target].name} {e.summary}"
    else:
        seg = m.segments[hit.target]
        text = " ".join([seg.source, *seg.heading_path, m.indexed_text(seg.id)])
    flat = normalize(text)
    weights = {t: m.rarity(t) for t in terms}
    total = sum(weights.values())
    return (
        sum(rare for t, rare in weights.items() if normalize(t) in flat) / total if total else 1.0
    )


def origin(m: Map, note: Note) -> str:
    """Name where a statement comes from: titles, file names and headings of its sources."""
    parts: list[str] = []
    for ref in note.evidence[:3]:
        seg = m.segments[ref.segment]
        parts += [m.sources[seg.source].title, PurePosixPath(seg.source).stem]
        parts += seg.heading_path[-2:]
    return " ".join(dict.fromkeys(parts))


def passage(m: Map, note: Note, *, scoring: bool = False) -> str:
    """Return the lines a statement was taken from, as far as they say more than it quotes."""
    lines = (
        source_line(
            m.indexed_text(r.segment) if scoring else m.segment_text(r.segment).text, r.quote
        )
        for r in note.evidence[:2]
    )
    return " ".join(x for x in lines if x)


def replaced(m: Map, note: Note) -> bool:
    """Whether a statement comes only from versions that another file has replaced."""
    files = {m.segments[r.segment].source for r in note.evidence}
    return bool(files) and all(
        not m.sources[f].authoritative
        and any(v.authoritative for v in m.versions.get(m.sources[f].version_group, []))
        for f in files
    )


def rank_notes(
    m: Map,
    query: str,
    vector: VectorIndex | None = None,
    count: int = LEADS,
    *,
    terms: list[str] | None = None,
) -> list[str]:
    """Rank the statements of the whole map for a question; return none that is off the point."""
    if terms is None:
        terms = m.tokenizer.query_terms(query)
    asked = {normalize(t): m.rarity(t) for t in terms}
    total = sum(asked.values())
    if not total:
        return []
    scores: dict[str, float] = {}
    for rank, (unit, _, _, _) in enumerate(m.fts(fts_query(list(asked)), LEAD_FTS, ("note",))):
        scores[unit] = scores.get(unit, 0.0) + 1 / (RRF_K + rank)
    if vector is not None and vector.status == "ready":
        for rank, (unit, *_) in enumerate(vector.search(query, LEAD_VECTOR, ("note",))):
            scores[unit] = scores.get(unit, 0.0) + 1 / (RRF_K + rank)
    ranked: list[tuple[float, str]] = []
    for unit, fused in scores.items():
        if unit not in m.notes:
            continue
        owner, note = m.notes[unit]
        name = m.nodes[owner].name if owner in m.nodes else m.edges[owner].name
        line = passage(m, note, scoring=True)
        text = normalize(f"{note.text} {note.condition} {origin(m, note)} {name} {line}")
        share = sum(rare for t, rare in asked.items() if t in text) / total
        weight = m.note_weight(note)
        if share < (LEAD_MIN_OUTSIDE if weight < OUTSIDE_WEIGHT else LEAD_MIN):
            continue
        score = fused + LEAD_WORDS * share + LEAD_BINDING * weight
        if note.type == "caveat" and note.status != "verified":
            score *= LEAD_UNCHECKED
        if replaced(m, note):
            score *= LEAD_REPLACED
        ranked.append((-score, unit))
    out: list[str] = []
    texts: set[str] = set()
    for _, unit in sorted(ranked):
        text = normalize(m.notes[unit][1].text)
        if text not in texts:
            texts.add(text)
            out.append(unit)
        if len(out) >= count:
            break
    for unit in list(out):
        for other in companions(m, unit):
            text = normalize(m.notes[other][1].text)
            if len(out) < count and text not in texts:
                texts.add(text)
                out.append(other)
    return out


_SUBJECT = re.compile(r"[^：:。.]{2,30}(?=[：:])")


def companions(m: Map, ident: str) -> list[str]:
    """Return what other files say on the subject of a statement, such as a later change."""
    owner, note = m.notes[ident]
    held = m.nodes[owner].notes if owner in m.nodes else m.edges[owner].notes
    subject = _SUBJECT.match(note.text)
    files = {m.segments[r.segment].source for r in note.evidence}
    # The other sides of a contradiction are written out with the statement itself.
    against = {i for d in m.disputed.get(ident, []) for side in d.sides for i in side}
    out: list[str] = []
    for other in held:
        same = subject and (found := _SUBJECT.match(other.text)) and found[0] == subject[0]
        elsewhere = {m.segments[r.segment].source for r in other.evidence} - files
        if same and elsewhere and other.id not in {ident, *against} and not replaced(m, other):
            out.append(other.id)
    return out


def search(
    m: Map,
    query: str,
    limit: int = 10,
    *,
    vector: VectorIndex | None = None,
    caps: dict[str, int] | None = None,
) -> SearchResult:
    """Rank nodes, edges and segments for a business question or keyword."""
    query = query.strip()
    terms = m.tokenizer.query_terms(query)
    c = _Collector(m)
    qn = normalize(query)
    names = m.name_rows()

    exact = [r for r in names if r[3] in {"name", "alias"} and len(r[0]) >= 2 and r[0] in qn]
    exact.sort(key=lambda r: (-len(r[0]), r[2]))
    for rank, (norm, display, target, kind, _) in enumerate(exact):
        # In a long task a short name such as 渠道 is an ordinary word.
        if len(norm) >= 3 or len(norm) * SHORT_NAME >= len(qn):
            c.add(target, "exact", rank, w("{0}「{1}」", w(FIELD_LABELS[kind]), display), tier=0)
        else:
            c.add(target, "substring", rank, w("{0}「{1}」", w(FIELD_LABELS[kind]), display))

    inner = [
        r
        for r in names
        if r[3] in {"attribute", "column", "file"} and len(r[0]) >= 2 and r[0] in qn
    ]
    inner.sort(key=lambda r: (-len(r[0]), r[2]))
    for rank, (_, display, target, kind, detail) in enumerate(inner):
        label = w("{0}「{1}」", w(FIELD_LABELS[kind]), display)
        if kind == "file":
            for owner in m.file_nodes.get(detail, []):
                c.add(owner, "attribute", rank, label)
        else:
            c.add(target, "attribute", rank, label)

    if terms:
        for rank, (_, target, field_, detail) in enumerate(m.fts(fts_query(terms))):
            c.unit(rank, "fts", target, field_, detail)

    probes = [p for p in dict.fromkeys([*identifiers(query), *terms]) if len(p) >= 2]
    seen_exact = {(r[2], r[0]) for r in exact + inner}
    partial = []
    for norm, display, target, kind, detail in names:
        if (target, norm) in seen_exact:
            continue
        matched = [p for p in probes if p in norm and p != norm]
        if matched:
            partial.append(
                (-max(len(p) for p in matched), len(norm), norm, display, target, kind, detail)
            )
    partial.sort()
    for rank, (_, _, _, display, target, kind, detail) in enumerate(partial[:40]):
        label = w("{0}「{1}」", w(FIELD_LABELS[kind]), display)
        if kind == "file":
            for owner in m.file_nodes.get(detail, []):
                c.add(owner, "substring", rank, label)
        else:
            c.add(target, "substring", rank, label)

    semantic = w("未启用（地图没有向量索引）")
    if vector is not None:
        if vector.status == "ready":
            for rank, (_, target, field_, detail, _) in enumerate(vector.search(query, k=VECTOR_K)):
                c.unit(rank, "vector", target, field_, detail)
        semantic = w("已启用") if vector.status == "ready" else w("未启用（{0}）", vector.reason)

    for hit in c.hits.values():
        hit.score = hit.fuse()
        if hit.kind == "node":
            node = m.nodes[hit.target]
            hit.score += 0.002 * m.importance[hit.target]
            hit.score += 0.003 if node.status == "verified" else 0.0
        elif hit.kind == "edge":
            hit.score += 0.001 * m.importance[hit.target]
        else:
            source = m.sources[m.segments[hit.target].source]
            versions = m.versions.get(source.version_group, [])
            if not source.authoritative and any(v.authoritative for v in versions):
                hit.score -= 0.004

    ranked = sorted(c.hits.values(), key=lambda h: (h.tier, -h.score, h.target))
    best = max((h.score for h in ranked), default=0.0)
    leads = rank_notes(m, query, vector, terms=terms)
    # The leading statements say what these passages say. A passage is not left out just
    # because its node is shown: the node may not show what the passage is about.
    quoted = {r.segment for i in leads for r in m.notes[i][1].evidence}
    shown: list[Hit] = []
    counts = dict.fromkeys(CAPS, 0)
    # Before nodes exist, segments are the only results: show more, from more files.
    caps = caps or CAPS
    if not m.nodes:
        caps = {**caps, "segment": limit}
    per_file: dict[str, int] = {}
    for hit in ranked:
        if hit.tier > 0 and len(shown) >= MIN_SHOWN and hit.score < CUTOFF * best:
            break
        if hit.target in quoted:
            continue
        if counts[hit.kind] >= caps[hit.kind]:
            continue
        if hit.kind == "segment" and not m.nodes:
            path = m.segments[hit.target].source
            if per_file.get(path, 0) >= PER_FILE:
                continue
            per_file[path] = per_file.get(path, 0) + 1
        counts[hit.kind] += 1
        shown.append(hit)
        if len(shown) >= limit:
            break
    direct = max((_coverage(m, terms, h) for h in shown), default=0.0) >= DIRECT
    return SearchResult(query, terms, shown, len(ranked), semantic, direct, leads)


#: Folders with more files than this say little about any of them.
MAX_FOLDER = 60
#: Matches looked at per channel when files are ranked.
FILE_TOP = 60
FOLDER_TOP = 20
#: Matching files that count for their folder.
FOLDER_REASONS = 5
#: What a match counts: words of the path, what the file is for, its text, a node that
#: cites it, and the meaning of the whole task or of its single sentences.
FILE_WEIGHTS = {
    "name": 1.5,
    "card": 1.0,
    "text": 0.5,
    "node": 0.5,
    "vector": 1.0,
    "sentence": 1.0,
}
#: The same for folders; a folder named in the task and the files found in it count 1 each.
FOLDER_WEIGHTS = {"card": 0.5, "vector": 0.5, "sentence": 0.5}
#: Parts of a long task that are looked up one by one.
MAX_PARTS = 8
PART_CHARS = 140


def _parts(query: str) -> list[str]:
    """Split a task into groups of sentences, since one vector blurs several requests."""
    out: list[str] = []
    current = ""
    for sentence in re.split(pick(r"(?<=[。；！？\n])", r"(?<=[。；！？\n])|(?<=[.!?;])\s"), query):
        if current and len(current) + len(sentence) > PART_CHARS:
            out.append(current)
            current = ""
        current += sentence
    return [x for x in [*out, current] if len(x.strip()) > 8][:MAX_PARTS]


def _by_meaning(
    vector: VectorIndex, query: str, field_: str, top: int
) -> tuple[list[str], list[str]]:
    """Rank files or folders for the whole task, and for its sentences together."""
    rows = vector.search(query, top, (field_,))
    whole = [row[1] for row in rows]
    parts = _parts(query)
    if len(parts) > 1:
        vector.prefetch(parts)
    k = top // 2
    ranked: dict[str, list[str]] = {}
    # Ties within the prefix or across its boundary may be ordered differently at k.
    if query in parts and all(a[4] < b[4] for a, b in zip(rows[:k], rows[1:], strict=False)):
        ranked[query] = whole[:k]
    votes: dict[str, float] = {}
    for part in parts:
        if part not in ranked:
            ranked[part] = [row[1] for row in vector.search(part, k, (field_,))]
        for rank, target in enumerate(ranked[part]):
            votes[target] = votes.get(target, 0.0) + 1 / (RRF_K + rank)
    return whole, sorted(votes, key=lambda t: (-votes[t], t))[:top]


def _name_ranks(m: Map, terms: list[str]) -> list[str]:
    """Rank files by the query words in their path; words in many paths count little."""
    paths = m.path_keys
    scores: dict[str, float] = {}
    for term in terms:
        key = normalize(term)
        if len(key) < 2:
            continue
        found = [p for p, (text, _, _) in paths.items() if key in text]
        if not found:
            continue
        weight = math.log(1 + len(paths) / len(found)) * min(len(key), 6)
        for p in found:
            scores[p] = scores.get(p, 0.0) + weight * (1.0 if key in paths[p][1] else 0.4)
    return sorted(scores, key=lambda p: (-scores[p], p))


def search_files(
    m: Map,
    query: str,
    limit: int = 12,
    *,
    vector: VectorIndex | None = None,
    nodes: list[str] | None = None,
    terms: list[str] | None = None,
) -> list[FileHit]:
    """Rank the files a task probably needs; members of a series form one entry."""
    if terms is None:
        terms = m.tokenizer.query_terms(query)
    channels: dict[str, list[str]] = {"name": _name_ranks(m, terms)}
    if terms:
        words = fts_query(terms)
        channels["card"] = [t for _, t, _, _ in m.fts(words, FILE_TOP, ("file",))]
        rows = m.fts(words, 6 * FILE_TOP, ("segment",))
        channels["text"] = [m.segments[t].source for _, t, _, _ in rows]
    if vector is not None and vector.status == "ready":
        channels["vector"], channels["sentence"] = _by_meaning(vector, query, "file", FILE_TOP)
    if nodes:
        channels["node"] = [p for n in nodes for p in m.node_files.get(n, [])[:3]]

    scores: dict[str, float] = {}
    for channel, paths in channels.items():
        for rank, path in enumerate(list(dict.fromkeys(paths))[:FILE_TOP]):
            scores[path] = scores.get(path, 0.0) + FILE_WEIGHTS[channel] / (RRF_K + rank)
    flat = normalize(query)
    for path, (_, _, name) in m.path_keys.items():
        if len(name) >= 4 and name in flat:  # The task names the file.
            scores[path] = scores.get(path, 0.0) + 1.0

    for path in list(scores):
        # Point to the version in force, unless the task names another one.
        now = next(
            (v.path for v in m.versions.get(m.sources[path].version_group, []) if v.authoritative),
            path,
        )
        if now != path and scores[path] < 1.0:
            scores[now] = max(scores.get(now, 0.0), scores.pop(path))

    out: list[FileHit] = []
    series: set[str] = set()
    for path in sorted(scores, key=lambda p: (-scores[p], p)):
        ident = m.sources[path].series
        if ident in series:
            continue
        if ident:
            series.add(ident)
        out.append(FileHit(sorted(m.series[ident]) if ident else [path], path, scores[path]))
        if len(out) >= limit:
            break
    return out


def _kinds(m: Map, folder: str) -> int:
    """Count the files of a folder, a whole series as one: sixty like files are easy to grasp."""
    return len({s.series or s.path for s in m.folders[folder]})


@dataclass
class FolderHit:
    """A folder whose files probably belong to the task."""

    path: str
    files: list[str]
    score: float


def search_folders(
    m: Map,
    query: str,
    hits: list[FileHit],
    limit: int = 4,
    *,
    vector: VectorIndex | None = None,
    terms: list[str] | None = None,
) -> list[FolderHit]:
    """Rank folders by name, by what they hold, and by the files that matched.

    Files that are used together are mostly kept together, while the text of a table
    often says nothing about its purpose. So the neighbours of good hits are worth naming.
    """
    flat = normalize(query)
    if terms is None:
        terms = m.tokenizer.query_terms(query)
    channels: dict[str, list[str]] = {}
    if terms:
        channels["card"] = [t for _, t, _, _ in m.fts(fts_query(terms), FOLDER_TOP, ("folder",))]
    if vector is not None and vector.status == "ready":
        channels["vector"], channels["sentence"] = _by_meaning(vector, query, "folder", FOLDER_TOP)
    scores: dict[str, float] = {}
    for channel, paths in channels.items():
        for rank, folder in enumerate(paths):
            part = FOLDER_WEIGHTS[channel] * RRF_K / (RRF_K + rank)
            scores[folder] = scores.get(folder, 0.0) + part
    best = max((h.score for h in hits), default=0.0) or 1.0
    # A series is one reason for a folder, not thirty, and so are many weak matches.
    hit_of = {p: i for i, h in enumerate(hits) for p in h.paths}
    leaves = Counter(normalize(f.rpartition("/")[2]) for f in m.folders)
    for folder, members in m.folders.items():
        # Hits come best first.
        inside = sorted({hit_of[s.path] for s in members if s.path in hit_of})[:FOLDER_REASONS]
        gain = sum(min(hits[i].score / best, 1.0) for i in inside)
        *parents, leaf = [normalize(x) for x in folder.split("/")]
        if len(leaf) >= 2 and leaf in flat:
            named = 1.0 + 0.5 * sum(len(p) >= 2 and p in flat for p in parents)
            gain += named / leaves[leaf] ** 0.5
        if gain:
            scores[folder] = scores.get(folder, 0.0) + gain
    ranked = [
        FolderHit(f, [s.path for s in m.folders[f]], v / max(1.0, _kinds(m, f) / 10) ** 0.5)
        for f, v in scores.items()
        if len(m.folders.get(f, [])) >= 2 and _kinds(m, f) <= MAX_FOLDER
    ]
    ranked.sort(key=lambda x: (-x.score, x.path))
    out: list[FolderHit] = []
    shown: set[str] = set()
    for hit in ranked:
        # Of nested folders, show only what the better one has not listed.
        if len(set(hit.files) - shown) * 2 < len(hit.files):
            continue
        shown.update(hit.files)
        out.append(hit)
        if len(out) >= limit:
            break
    return out
