"""Compile a graph document into one SQLite file and read it back.

The compiled map keeps the validated graph as JSON, the resolved text of every
segment, file fingerprints, a name table and an FTS5 index. Optional vectors
are added later by :mod:`deepontology.embed`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import time
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .i18n import w, work_in
from .locate import LocatorError, resolve, safe_path
from .model import Dispute, Edge, Graph, Node, Note, Segment, Source, normalize
from .text import Tokenizer, estimate_tokens, is_local_name

if TYPE_CHECKING:
    from .build.content import StoredSheet
    from .build.parsers import Sheet

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE sources(
  path TEXT PRIMARY KEY, present INTEGER, size INTEGER, mtime_ns INTEGER, sha256 TEXT
);
CREATE TABLE segments(
  id TEXT PRIMARY KEY, ord INTEGER, text TEXT, tokens INTEGER, error TEXT
);
CREATE TABLE sheets(source TEXT, ord INTEGER, body BLOB, PRIMARY KEY(source, ord));
CREATE TABLE names(
  norm TEXT NOT NULL, display TEXT NOT NULL, target TEXT NOT NULL,
  field TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE INDEX names_norm ON names(norm);
CREATE VIRTUAL TABLE fts USING fts5(
  unit UNINDEXED, target UNINDEXED, field UNINDEXED, detail UNINDEXED,
  name, body, text, tokenize = 'unicode61'
);
"""

#: Weights for the FTS5 columns unit, target, field, detail, name, body, text.
BM25_WEIGHTS = (0.0, 0.0, 0.0, 0.0, 8.0, 3.0, 1.0)
FORMAT_VERSION = "1"


@dataclass
class CompileReport:
    """Summarize a compilation for the CLI and tests."""

    output: Path
    counts: dict[str, int]
    warnings: list[str] = field(default_factory=list)
    segment_errors: list[str] = field(default_factory=list)
    missing_sources: list[str] = field(default_factory=list)


@dataclass
class Unit:
    """One searchable unit shared by the FTS and vector indexes."""

    unit: str
    target: str
    field: str
    detail: str
    name: str
    body: str
    text: str = ""

    def card(self) -> str:
        """Return a compact natural-language text for embedding."""
        # The passage of a statement helps to find its words, but would blur its meaning.
        text = "" if self.field == "note" else self.text[:400]
        parts = [p for p in (self.name, self.body, text) if p]
        return w("。").join(parts)


def _digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def _words(graph: Graph) -> list[str]:
    words = {n.name for n in graph.nodes}
    words |= {a for n in graph.nodes for a in n.aliases if not is_local_name(a)}
    words |= {a.name for n in graph.nodes for a in n.attributes}
    words |= {e.name for e in graph.edges}
    return sorted(w for w in words if len(w) >= 2)


#: Kinds of units that hold knowledge; "file" and "folder" only help to find files.
KNOWLEDGE = ("node", "note", "edge", "segment")
#: Text from the start of a file that stands for the file in the search index.
FILE_OPENING = 600


#: The longest piece of a passage that is shown or indexed with a statement.
LINE_CHARS = 240


def source_line(text: str, quote: str) -> str:
    """Return the line or table row a quote stands in, or "" if it adds nothing.

    A statement such as "Tier 2: solved within 4 hours" comes from a row that also
    says which cases Tier 2 is about, and people ask about the case.
    """
    quote = quote.strip()
    at = text.find(quote) if quote else -1
    if at < 0:
        return ""
    start = text.rfind("\n", 0, at) + 1
    end = text.find("\n", at + len(quote))
    end = len(text) if end < 0 else end
    room = max(0, LINE_CHARS - len(quote)) // 2
    line = text[max(start, at - room) : min(end, at + len(quote) + room)].strip(" |\t\r")
    return line if len(line) > len(quote) else ""


def series_samples(graph: Graph) -> dict[str, Source]:
    """Return the member of each file series that the description of the series is about."""
    out: dict[str, Source] = {}
    for s in graph.sources:
        if s.series and s.summary:
            out.setdefault(s.series, s)
    return out


def series_summaries(graph: Graph) -> dict[str, str]:
    """Return one purpose per file series; members other than the first have none."""
    return {series: s.summary for series, s in series_samples(graph).items()}


#: A folder with at most this many files below it is one place, subfolders included.
FOLDER_FILES = 40


def folders(graph: Graph) -> dict[str, list[Source]]:
    """Return the files of each folder; the top level is not a folder.

    A small folder stands for everything below it, a large one only for the files
    directly inside. Of nested folders that hold the same files the deepest is kept.
    """
    direct: dict[str, list[Source]] = defaultdict(list)
    below: dict[str, list[Source]] = defaultdict(list)
    for s in graph.sources:
        folder = s.path.rpartition("/")[0]
        if folder:
            direct[folder].append(s)
        while folder:
            below[folder].append(s)
            folder = folder.rpartition("/")[0]
    out: dict[str, list[Source]] = {}
    seen: set[tuple[str, ...]] = set()
    for folder in sorted(below, key=lambda f: (-f.count("/"), f)):
        members = below[folder] if len(below[folder]) <= FOLDER_FILES else direct[folder]
        key = tuple(sorted(s.path for s in members))
        if key and key not in seen:
            seen.add(key)
            out[folder] = sorted(members, key=lambda s: s.path)
    return dict(sorted(out.items()))


def units(graph: Graph, texts: dict[str, str]) -> list[Unit]:
    """Build the searchable units of a graph, given resolved segment texts."""
    names = {n.id: n.name for n in graph.nodes}
    kind_label = {
        "entity": w("实体"),
        "process": w("流程"),
        "metric": w("指标"),
        "role": w("角色"),
        "event": w("事件"),
        "document": w("单据"),
        "concept": w("概念"),
    }
    out: list[Unit] = []
    for n in graph.nodes:
        attrs = " ".join(
            f"{a.name} {a.column} {a.description} {a.unit}".strip() for a in n.attributes
        )
        out.append(
            Unit(
                unit=n.id,
                target=n.id,
                field="node",
                detail="",
                name=" ".join([n.name, *(a for a in n.aliases if not is_local_name(a))]),
                body=f"{kind_label[n.kind]} {n.summary} {n.description} {attrs}".strip(),
            )
        )
    for owner, note in graph.notes():
        body = " ".join(
            p for p in (note.text, note.condition, note.value, note.unit, *note.exceptions) if p
        )
        lines = (source_line(texts.get(r.segment, ""), r.quote) for r in note.evidence[:2])
        out.append(Unit(note.id, owner, "note", note.id, "", body, " ".join(filter(None, lines))))
    for e in graph.edges:
        body = f"{names[e.source]} {e.name} {names[e.target]} {e.summary} {e.join}"
        out.append(Unit(e.id, e.id, "edge", "", f"{e.name} {e.inverse_name}".strip(), body))
    about = {s.path: s.summary for s in graph.sources}
    opening: dict[str, str] = {}
    for s in graph.segments:
        if len(opening.get(s.source, "")) < FILE_OPENING:
            opening[s.source] = f"{opening.get(s.source, '')} {texts.get(s.id, '')}".strip()
    shared = series_summaries(graph)
    for src in graph.sources:
        # What a file is for, apart from what single passages of it say.
        place = src.path.rsplit(".", 1)[0].replace("/", " ")
        purpose = src.summary or shared.get(src.series, "")
        out.append(
            Unit(
                unit=f"file:{src.path}",
                target=src.path,
                field="file",
                detail="",
                name=f"{Path(src.path).stem} {src.title}".strip(),
                body=f"{place} {purpose} {src.applies}".strip(),
                text=opening.get(src.path, "")[:FILE_OPENING],
            )
        )
    for folder, members in folders(graph).items():
        # Tasks often name a place ("the reports on my desktop") and not its files.
        stems = dict.fromkeys(re.sub(r"\d+", "", Path(s.path).stem) for s in members)
        purposes = dict.fromkeys(s.summary or shared.get(s.series, "") for s in members)
        out.append(
            Unit(
                unit=f"folder:{folder}",
                target=folder,
                field="folder",
                detail="",
                name=folder.replace("/", " "),
                body=" ".join(list(stems)[:20]),
                text=" ".join(p for p in list(purposes)[:8] if p)[:FILE_OPENING],
            )
        )
    for s in graph.segments:
        # The first segment also answers for what the whole file is about.
        summary = f"{s.summary} {about.pop(s.source, '')}".strip()
        title = " ".join([Path(s.source).stem, *s.heading_path, s.title])
        out.append(Unit(s.id, s.id, "segment", "", title, summary, texts.get(s.id, "")[:20000]))
    return out


def compile_graph(
    graph: Graph,
    root: Path | None,
    output: Path,
    sheets: Mapping[str, Sequence[StoredSheet]] | None = None,
) -> CompileReport:
    """Validate references, resolve segments and write the map to *output*.

    *sheets* holds the tables of files that only a user's operator can read.
    """
    work_in(graph.workspace.language)
    tokenizer = Tokenizer()
    tokenizer.add_words(_words(graph))
    report = CompileReport(
        output=output,
        counts={
            "domains": len(graph.domains),
            "nodes": len(graph.nodes),
            "edges": len(graph.edges),
            "notes": len(graph.notes()),
            "sources": len(graph.sources),
            "segments": len(graph.segments),
        },
        warnings=graph.warnings(),
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_name(output.name + f".{os.getpid()}.tmp")
    temp.unlink(missing_ok=True)
    db = sqlite3.connect(temp)
    try:
        db.executescript(SCHEMA)
        for src in graph.sources:
            row: tuple[Any, ...] = (src.path, 0, None, None, None)
            if root is not None:
                try:
                    path = safe_path(root, src.path)
                except LocatorError:
                    path = None
                if path is not None and path.is_file():
                    stat = path.stat()
                    row = (src.path, 1, stat.st_size, stat.st_mtime_ns, _digest(path))
            if not row[1] and src.parsed:
                report.missing_sources.append(src.path)
            db.execute("INSERT INTO sources VALUES (?,?,?,?,?)", row)

        for path_, found in (sheets or {}).items():
            db.executemany(
                "INSERT INTO sheets VALUES (?,?,?)",
                [
                    (path_, i, zlib.compress(s.model_dump_json(exclude_defaults=True).encode()))
                    for i, s in enumerate(found)
                ],
            )

        texts: dict[str, str] = {}
        for order, seg in enumerate(graph.segments):
            error = ""
            text = seg.text
            if text is None and root is None:
                error = "no workspace root given"
            elif text is None and root is not None:
                try:
                    text = resolve(root, seg.source, seg.locator)
                except Exception as exc:  # noqa: BLE001 - damaged files fail in many ways
                    error = str(exc) or type(exc).__name__
            if error:
                report.segment_errors.append(f"{seg.id}: {error}")
            texts[seg.id] = text or ""
            db.execute(
                "INSERT INTO segments VALUES (?,?,?,?,?)",
                (seg.id, order, text or "", estimate_tokens(text or ""), error),
            )

        for n in graph.nodes:
            rows = [(n.name, "name", "")]
            rows += [(a, "alias", "") for a in n.aliases if not is_local_name(a)]
            for attr in n.attributes:
                rows.append((attr.name, "attribute", attr.name))
                if attr.column:
                    rows.append((attr.column, "column", attr.name))
            for display, kind, detail in rows:
                db.execute(
                    "INSERT INTO names VALUES (?,?,?,?,?)",
                    (normalize(display), display, n.id, kind, detail),
                )
        for src in graph.sources:
            stem = Path(src.path).stem
            db.execute(
                "INSERT INTO names VALUES (?,?,?,?,?)",
                (normalize(stem), stem, src.path, "file", src.path),
            )

        for u in units(graph, texts):
            db.execute(
                "INSERT INTO fts VALUES (?,?,?,?,?,?,?)",
                (
                    u.unit,
                    u.target,
                    u.field,
                    u.detail,
                    tokenizer.index_text(u.name),
                    tokenizer.index_text(u.body),
                    tokenizer.index_text(u.text),
                ),
            )
        meta = {
            "format": FORMAT_VERSION,
            # Segment text lives in its own table; do not store it twice.
            "graph": graph.model_dump_json(
                exclude_defaults=True, exclude={"segments": {"__all__": {"text"}}}
            ),
            "words": json.dumps(_words(graph), ensure_ascii=False),
            "root": str(root.resolve()) if root is not None else "",
            "compiled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        db.executemany("INSERT INTO meta VALUES (?,?)", meta.items())
        db.commit()
    finally:
        db.close()
    os.replace(temp, output)
    return report


#: How much a statement counts for people of this workspace, by where it comes from.
_ORIGIN = {
    "内部制度": 1.0,
    "合同或协议": 0.7,
    "模板": 0.7,
    "外部法规或政府文件": 0.6,
    "参考资料": 0.3,
}
_ROLE = {"policy": 0.8, "minutes": 0.8, "data": 0.7, "template": 0.7, "report": 0.3}


def binding(source: Source) -> float:
    """Return how much a file binds or informs the people of the workspace, 0 to 1."""
    kind = source.applies.split("；")[0]
    return _ORIGIN.get(kind, _ROLE.get(source.role, 0.5))


@dataclass
class SegmentText:
    """The cached text of a segment with freshness information."""

    segment: Segment
    text: str
    tokens: int
    error: str
    stale: bool


_serials = count()
FTS_CACHE = 64
FTSHit = tuple[str, str, str, str]


def _field_bounds(db: sqlite3.Connection, _revision: int) -> dict[str, tuple[int, int]]:
    # units() writes each kind together. Keep the field filter for overlapping ranges.
    sql = "SELECT field, min(rowid), max(rowid) FROM fts GROUP BY field"
    return {field: (lo, hi) for field, lo, hi in db.execute(sql)}


def _ranked_rows(
    db: sqlite3.Connection, sql: str, params: tuple[str | int, ...], _revision: int
) -> tuple[FTSHit, ...]:
    """Cache immutable index rows only. Live file state and rendered text stay outside."""
    return tuple(db.execute(sql, params))


class Map:
    """Read-only access to a compiled map."""

    def __init__(self, path: str | Path, root: str | Path | None = None) -> None:
        path = Path(path)
        root = Path(root) if root is not None else None
        if not path.is_file():
            raise FileNotFoundError(path)
        self.path = path
        #: Tells maps apart that were opened one after the other at the same place.
        self.serial = next(_serials)
        self.db = sqlite3.connect(
            f"file:{path.resolve()}?mode=ro", uri=True, check_same_thread=False
        )
        self.meta = dict(self.db.execute("SELECT key, value FROM meta").fetchall())
        if self.meta.get("format") != FORMAT_VERSION:
            raise ValueError(f"unsupported map format {self.meta.get('format')}")
        self.graph = Graph.model_validate_json(self.meta["graph"])
        work_in(self.graph.workspace.language)
        stored_root = self.meta.get("root") or ""
        self.root = root if root is not None else (Path(stored_root) if stored_root else None)
        self.tokenizer = Tokenizer()
        self.tokenizer.add_words(json.loads(self.meta.get("words", "[]")))
        self._checked: dict[tuple[str, int], bool] = {}
        self._checks: ContextVar[dict[str, bool] | None] = ContextVar("checks", default=None)
        self._rarity: dict[str, float] = {}
        self._bounds = lru_cache(maxsize=1)(_field_bounds)
        self._ranked = lru_cache(maxsize=FTS_CACHE)(_ranked_rows)
        self._index()

    def _index(self) -> None:
        g = self.graph
        self.domains = {d.id: d for d in g.domains}
        self.nodes: dict[str, Node] = {n.id: n for n in g.nodes}
        self.former = {old: n.id for n in g.nodes for old in n.former_ids}
        self.edges: dict[str, Edge] = {e.id: e for e in g.edges}
        self.notes: dict[str, tuple[str, Note]] = {note.id: (o, note) for o, note in g.notes()}
        self.segments: dict[str, Segment] = {s.id: s for s in g.segments}
        self.sources: dict[str, Source] = {s.path: s for s in g.sources}
        self.out_edges: dict[str, list[Edge]] = defaultdict(list)
        self.in_edges: dict[str, list[Edge]] = defaultdict(list)
        for e in g.edges:
            self.out_edges[e.source].append(e)
            self.in_edges[e.target].append(e)
        self.disputes = {d.id: d for d in g.disputes}
        self.disputed: dict[str, list[Dispute]] = defaultdict(list)
        for d in g.disputes:
            for ident in (i for side in d.sides for i in side):
                self.disputed[ident].append(d)
        #: Caveats that only tell about a contradiction.
        self.remarks: dict[str, Dispute] = {}
        about = {normalize(d.text): d for d in g.disputes if d.text}
        for _, note in g.notes():
            if note.type == "caveat" and note.id not in self.disputed:
                if found := about.get(normalize(note.text)):
                    self.remarks[note.id] = found
        self.segment_owners: dict[str, list[str]] = defaultdict(list)
        for n in g.nodes:
            for ref in n.evidence:
                self.segment_owners[ref.segment].append(n.id)
        for e in g.edges:
            for ref in e.evidence:
                self.segment_owners[ref.segment].append(e.id)
        for owner, note in g.notes():
            for ref in note.evidence:
                self.segment_owners[ref.segment].append(owner)
        self.file_nodes: dict[str, list[str]] = defaultdict(list)
        self.node_files: dict[str, list[str]] = {}
        for n in g.nodes:
            paths: set[str] = set()
            for fref in n.files:
                paths.update(g.matches_source(fref.path))
            for data in n.data:
                for p in data.files:
                    paths.update(g.matches_source(p))
            for ref in self.node_evidence(n.id):
                paths.add(self.segments[ref.segment].source)
            for p in sorted(paths):
                self.file_nodes[p].append(n.id)
            #: Files of each node, the ones its statements cite most first.
            cited = Counter(self.segments[r.segment].source for r in self.node_evidence(n.id))
            self.node_files[n.id] = sorted(paths, key=lambda p: (-cited[p], p))
        self.domain_nodes: dict[str, list[str]] = defaultdict(list)
        for n in g.nodes:
            self.domain_nodes[n.domain].append(n.id)
        self.versions: dict[str, list[Source]] = defaultdict(list)
        for s in g.sources:
            if s.version_group:
                self.versions[s.version_group].append(s)
        self.folders = folders(g)
        self.series: dict[str, list[str]] = defaultdict(list)
        for s in g.sources:
            if s.series:
                self.series[s.series].append(s.path)
        self._samples = series_samples(g)
        self.binding = {s.path: binding(s) for s in g.sources}
        self.importance: dict[str, float] = {}
        for n in g.nodes:
            degree = len(self.out_edges[n.id]) + len(self.in_edges[n.id])
            score = 1.0 if n.relevance == "core" else 0.5
            score += 0.1 * min(degree, 10) + 0.05 * min(len(self.node_evidence(n.id)), 10)
            # A long annual report must not make its terms look important.
            score += 0.05 * min(sum(self.note_weight(x) for x in n.notes), 10)
            score += 0.1 if n.status == "verified" else 0.0
            self.importance[n.id] = round(score, 4)
        for e in g.edges:
            mean = (self.importance[e.source] + self.importance[e.target]) / 2
            self.importance[e.id] = round(mean, 4)

    def close(self) -> None:
        """Close the database connection."""
        self.db.close()

    def purpose(self, path: str) -> str:
        """Return what a file is for; members of a series share the purpose of the set."""
        return self.sources[self.described_by(path)].summary or self.sources[path].title

    def described_by(self, path: str) -> str:
        """Return the file whose description :meth:`purpose` gives for a path."""
        source = self.sources[path]
        sample = self._samples.get(source.series)
        return sample.path if sample and not source.summary else path

    def node_evidence(self, node_id: str) -> list[Any]:
        """Return evidence of a node and of its notes, node evidence first."""
        node = self.nodes[node_id]
        refs = list(node.evidence)
        for note in node.notes:
            refs.extend(note.evidence)
        return refs

    def note_weight(self, note: Note) -> float:
        """Return how much a statement binds the people of the workspace."""
        files = {self.segments[r.segment].source for r in note.evidence}
        return max((self.binding[f] for f in files), default=0.5)

    def kind_of(self, ident: str) -> str | None:
        """Return node, edge, note, segment, domain or dispute for an ID."""
        for kind, table in (
            ("node", self.nodes),
            ("edge", self.edges),
            ("note", self.notes),
            ("segment", self.segments),
            ("domain", self.domains),
            ("dispute", self.disputes),
        ):
            if ident in table:
                return kind
        return None

    def sheets(self, path: str) -> list[Sheet]:
        """Return the tables an operator found in a file during the build."""
        from .build.content import StoredSheet

        if path not in self.sources or not self.sources[path].operator:
            return []
        rows = self.db.execute("SELECT body FROM sheets WHERE source = ? ORDER BY ord", (path,))
        return [StoredSheet.model_validate_json(zlib.decompress(r[0])).sheet() for r in rows]

    def has_sheets(self, path: str) -> bool:
        """Whether an operator found tables in a file."""
        if path not in self.sources or not self.sources[path].operator:
            return False
        row = self.db.execute("SELECT 1 FROM sheets WHERE source = ? LIMIT 1", (path,)).fetchone()
        return row is not None

    @contextmanager
    def check_sources(self) -> Iterator[None]:
        """Reuse the first check of each file only while answering one request."""
        token = self._checks.set({})
        try:
            yield
        finally:
            self._checks.reset(token)

    def source_stale(self, path: str) -> bool:
        """Whether a source file changed or disappeared after compilation."""
        checks = self._checks.get()
        if checks is None:
            return self._source_stale(path)
        if path not in checks:
            checks[path] = self._source_stale(path)
        return checks[path]

    def _source_stale(self, path: str) -> bool:
        row = self.db.execute(
            "SELECT present, size, mtime_ns, sha256 FROM sources WHERE path = ?", (path,)
        ).fetchone()
        if row is None or not row[0] or self.root is None:
            return False
        try:
            real = safe_path(self.root, path)
            stat = real.stat()
            if stat.st_size != row[1]:
                return True
            # A copied workspace has new times but the same content.
            key = (path, stat.st_mtime_ns)
            if stat.st_mtime_ns != row[2] and key not in self._checked:
                self._checked[key] = _digest(real) != row[3]
        except (OSError, LocatorError):
            return True
        return self._checked.get(key, False)

    def indexed_text(self, seg_id: str) -> str:
        """Read the indexed snapshot for scoring without touching the source file."""
        row = self.db.execute("SELECT text FROM segments WHERE id = ?", (seg_id,)).fetchone()
        return str(row[0])

    def segment_text(self, seg_id: str) -> SegmentText:
        """Return cached segment text and whether its file has changed."""
        seg = self.segments[seg_id]
        text, tokens, error = self.db.execute(
            "SELECT text, tokens, error FROM segments WHERE id = ?", (seg_id,)
        ).fetchone()
        return SegmentText(seg, text, tokens, error, self.source_stale(seg.source))

    def segment_tokens(self, seg_id: str) -> int:
        """Return the estimated token count of a segment."""
        row = self.db.execute("SELECT tokens FROM segments WHERE id = ?", (seg_id,)).fetchone()
        return int(row[0]) if row else 0

    def rarity(self, term: str) -> float:
        """Return how much a word tells: high for words that few passages contain."""
        if term not in self._rarity:
            query = '"' + term.replace('"', '""') + '"'
            sql = "SELECT COUNT(*) FROM (SELECT 1 FROM fts WHERE fts MATCH ? LIMIT 5000)"
            try:
                found = int(self.db.execute(sql, (query,)).fetchone()[0])
            except sqlite3.OperationalError:
                found = 0
            self._rarity[term] = math.log(1 + 20000 / (1 + found))
        return self._rarity[term]

    @cached_property
    def _names(self) -> tuple[tuple[str, str, str, str, str], ...]:
        return tuple(self.db.execute("SELECT norm, display, target, field, detail FROM names"))

    def name_rows(self) -> tuple[tuple[str, str, str, str, str], ...]:
        """Return all name-table rows as (norm, display, target, field, detail)."""
        return self._names

    def has_match(self, expression: str) -> bool:
        """Stop at the first match across all searchable units, without ranking."""
        try:
            sql = "SELECT 1 FROM fts WHERE fts MATCH ? LIMIT 1"
            return self.db.execute(sql, (expression,)).fetchone() is not None
        except sqlite3.OperationalError:
            return False

    @cached_property
    def path_keys(self) -> dict[str, tuple[str, str, str]]:
        """Normalized full path, filename and stem for this map's file ranking."""
        keys = {}
        for path in self.sources:
            name = path.rsplit("/", 1)[-1]
            keys[path] = normalize(path), normalize(name), normalize(name.rsplit(".", 1)[0])
        return keys

    def fts(
        self, expression: str, limit: int = 60, fields: Sequence[str] = KNOWLEDGE
    ) -> list[FTSHit]:
        """Run an FTS5 query and return (unit, target, field, detail), best first."""
        weights = ", ".join(str(w) for w in BM25_WEIGHTS)
        marks = ",".join("?" * len(fields))
        try:
            revision = self.db.execute("PRAGMA data_version").fetchone()[0]
            bounds = self._bounds(self.db, revision).get(fields[0]) if len(fields) == 1 else None
            if len(fields) == 1 and bounds is None:
                return []
            span = "AND rowid BETWEEN ? AND ? " if bounds else ""
            sql = (
                "SELECT unit, target, field, detail FROM fts WHERE fts MATCH ? "
                f"{span}AND field IN ({marks}) ORDER BY bm25(fts, {weights}), unit LIMIT ?"
            )
            params = (expression, *(bounds or ()), *fields, limit)
            # The largest normal channel asks for 360 segments.
            if not 0 < limit <= 360 or len(expression) > 4096:
                return list(self.db.execute(sql, params))
            return list(self._ranked(self.db, sql, params, revision))
        except sqlite3.OperationalError:
            return []
