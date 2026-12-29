"""Graph document model: domains, nodes, edges, notes, sources and segments.

The graph describes a workspace for agents. Nodes are business entities and
edges are relations between them. Rules, metric definitions, procedures and
caveats are notes attached to a node or an edge. Files and their bounded
segments form a separate evidence layer that nodes, edges and notes cite.
"""

from __future__ import annotations

import fnmatch
import unicodedata
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ID_PATTERN = r"^[A-Za-z0-9_][A-Za-z0-9_.:\-]{0,119}$"

NodeKind = Literal["entity", "process", "metric", "role", "event", "document", "concept"]
NoteType = Literal["rule", "metric", "procedure", "caveat", "definition"]
Status = Literal["proposed", "verified", "disputed"]
Relevance = Literal["core", "support"]
EvidenceRole = Literal["defines", "rule", "data", "template", "mentions"]
SourceRole = Literal[
    "policy",
    "template",
    "record",
    "report",
    "minutes",
    "example",
    "draft",
    "code",
    "data",
    "other",
]
Cardinality = Literal["1:1", "1:N", "N:1", "N:M", ""]
EdgeCategory = Literal[
    "part_of",
    "references",
    "participates",
    "precedes",
    "subtype_of",
    "same_as",
    "depends_on",
    "other",
]
AttributeType = Literal[
    "text", "number", "money", "date", "datetime", "enum", "bool", "id", "ref", "other"
]

#: Evidence roles in the order an agent should usually read them.
ROLE_PRIORITY: dict[str, int] = {
    "defines": 0,
    "rule": 1,
    "data": 2,
    "template": 3,
    "mentions": 4,
}


def normalize(text: str) -> str:
    """Fold width and case and drop whitespace for name comparison."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in folded if not ch.isspace())


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EvidenceRef(_Strict):
    """Point to one segment and say what it contributes."""

    segment: str = Field(pattern=ID_PATTERN)
    role: EvidenceRole = "mentions"
    quote: str = ""


class FileRef(_Strict):
    """Associate a whole file, or a glob over a file family, with a node."""

    path: str = Field(min_length=1)
    role: EvidenceRole = "mentions"
    note: str = ""


class Attribute(_Strict):
    """A property of a node, optionally mapped to a data column."""

    name: str = Field(min_length=1)
    type: AttributeType = "text"
    unit: str = ""
    values: list[str] = []
    column: str = ""
    key: bool = False
    description: str = ""


class DataRef(_Strict):
    """Tell an agent where the rows of a node live and how to read them."""

    files: list[str] = Field(min_length=1)
    table: str = ""
    header_row: int | None = Field(default=None, ge=1)
    rows: int | None = Field(default=None, ge=0)
    note: str = ""


class Note(_Strict):
    """A rule, metric definition, procedure, caveat or definition on an owner."""

    id: str = Field(pattern=ID_PATTERN)
    type: NoteType
    text: str = Field(min_length=1)
    condition: str = ""
    value: str = ""
    unit: str = ""
    exceptions: list[str] = []
    status: Status = "proposed"
    evidence: list[EvidenceRef] = []

    @model_validator(mode="after")
    def _verified_needs_quote(self) -> Note:
        if self.status == "verified" and not any(e.quote for e in self.evidence):
            raise ValueError(f"note {self.id}: verified notes need a quoted evidence")
        return self


class Node(_Strict):
    """A business entity, process, metric, role, event or concept."""

    id: str = Field(pattern=ID_PATTERN)
    #: IDs of nodes that were merged into this one; they still find it.
    former_ids: list[str] = []
    name: str = Field(min_length=1, max_length=120)
    kind: NodeKind = "entity"
    domain: str = ""
    aliases: list[str] = []
    summary: str = ""
    description: str = ""
    relevance: Relevance = "core"
    status: Status = "proposed"
    attributes: list[Attribute] = []
    data: list[DataRef] = []
    notes: list[Note] = []
    files: list[FileRef] = []
    evidence: list[EvidenceRef] = []


class Edge(_Strict):
    """A directed relation between two nodes."""

    id: str = Field(pattern=ID_PATTERN)
    source: str = Field(pattern=ID_PATTERN)
    target: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1, max_length=80)
    inverse_name: str = ""
    category: EdgeCategory = "other"
    cardinality: Cardinality = ""
    summary: str = ""
    join: str = ""
    status: Status = "proposed"
    notes: list[Note] = []
    evidence: list[EvidenceRef] = []


class Source(_Strict):
    """One workspace file, relative to the workspace root."""

    path: str = Field(min_length=1)
    role: SourceRole = "other"
    domain: str = ""
    summary: str = ""
    #: Title in the text, when the file name may mislead.
    title: str = ""
    #: Who issued a document with rules, whom it binds and since when.
    applies: str = ""
    version_group: str = ""
    authoritative: bool = False
    parsed: bool = True
    issue: str = ""
    #: The user's operator that read the file; its tables are kept in the map.
    operator: str = ""
    sha256: str = ""
    #: Other paths holding exactly the same bytes.
    copies: list[str] = []
    #: Shared by files with one structure that record different things.
    series: str = ""


class Segment(_Strict):
    """A bounded part of a source that an agent can read in one call."""

    id: str = Field(pattern=ID_PATTERN)
    source: str = Field(min_length=1)
    locator: str = "all"
    title: str = ""
    heading_path: list[str] = []
    summary: str = ""
    parent: str = ""
    text: str | None = None


class Dispute(_Strict):
    """Statements that contradict each other, or that nobody could tell apart yet."""

    id: str = Field(pattern=ID_PATTERN)
    topic: str = ""
    #: ``conflict``: they cannot both hold. ``unclear``: the sources do not say why they differ.
    kind: Literal["conflict", "unclear"] = "conflict"
    text: str = ""
    #: IDs of the notes on each side; notes on one side agree.
    sides: list[list[str]] = Field(min_length=2)


class Domain(_Strict):
    """A business area that groups nodes for navigation only."""

    id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1)
    summary: str = ""
    shared: bool = False


class Workspace(_Strict):
    """Describe the workspace as a whole."""

    name: str = Field(min_length=1)
    summary: str = ""
    language: str = "zh"


class Graph(_Strict):
    """A complete knowledge map for one workspace."""

    version: Literal[1] = 1
    workspace: Workspace
    domains: list[Domain] = []
    nodes: list[Node] = []
    edges: list[Edge] = []
    sources: list[Source] = []
    segments: list[Segment] = []
    #: What a person still has to decide.
    disputes: list[Dispute] = []
    #: Groups of similar statements that a build left uncompared.
    uncompared: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _references(self) -> Graph:
        problems = self.problems()
        if problems:
            raise ValueError("invalid graph:\n" + "\n".join(problems))
        return self

    def notes(self) -> list[tuple[str, Note]]:
        """Return every note with the ID of its owner node or edge."""
        owned = [(n.id, note) for n in self.nodes for note in n.notes]
        return owned + [(e.id, note) for e in self.edges for note in e.notes]

    def matches_source(self, pattern: str) -> list[str]:
        """Return source paths equal to, or matched by, a path or glob."""
        if any(s.path == pattern for s in self.sources):
            return [pattern]
        if not any(c in pattern for c in "*?["):
            return []
        paths = [s.path for s in self.sources]
        return [p for p in paths if fnmatch.fnmatchcase(p, pattern)]

    def problems(self) -> list[str]:
        """List referential errors that make the graph unusable."""
        problems: list[str] = []
        seen: dict[str, str] = {}

        def claim(kind: str, ident: str) -> None:
            if ident in seen:
                problems.append(f"duplicate id {ident} ({seen[ident]} and {kind})")
            else:
                seen[ident] = kind

        for d in self.domains:
            claim("domain", d.id)
        for n in self.nodes:
            claim("node", n.id)
        for e in self.edges:
            claim("edge", e.id)
        for _, note in self.notes():
            claim("note", note.id)
        for s in self.segments:
            claim("segment", s.id)
        for x in self.disputes:
            claim("dispute", x.id)

        domains = {d.id for d in self.domains}
        nodes = {n.id for n in self.nodes}
        segments = {s.id for s in self.segments}
        paths: set[str] = set()
        for src in self.sources:
            if src.path in paths:
                problems.append(f"duplicate source {src.path}")
            paths.add(src.path)
            if src.path.startswith("/") or ".." in src.path.split("/"):
                problems.append(f"source {src.path}: use a path inside the workspace")
            if src.domain and src.domain not in domains:
                problems.append(f"source {src.path}: unknown domain {src.domain}")

        for n in self.nodes:
            if n.domain and n.domain not in domains:
                problems.append(f"node {n.id}: unknown domain {n.domain}")
            for fref in n.files:
                if not self.matches_source(fref.path):
                    problems.append(f"node {n.id}: file {fref.path} matches no source")
            for data in n.data:
                for path in data.files:
                    if not self.matches_source(path):
                        problems.append(f"node {n.id}: data file {path} matches no source")
        for e in self.edges:
            for end in (e.source, e.target):
                if end not in nodes:
                    problems.append(f"edge {e.id}: unknown node {end}")
        owners: list[tuple[str, list[EvidenceRef]]] = [(n.id, n.evidence) for n in self.nodes]
        owners += [(e.id, e.evidence) for e in self.edges]
        owners += [(note.id, note.evidence) for _, note in self.notes()]
        for owner, refs in owners:
            for ref in refs:
                if ref.segment not in segments:
                    problems.append(f"{owner}: unknown segment {ref.segment}")
        notes = {note.id for _, note in self.notes()}
        for x in self.disputes:
            for ident in (i for side in x.sides for i in side):
                if ident not in notes:
                    problems.append(f"dispute {x.id}: unknown note {ident}")
        for s in self.segments:
            if s.source not in paths:
                problems.append(f"segment {s.id}: unknown source {s.source}")
            if s.parent and s.parent not in segments:
                problems.append(f"segment {s.id}: unknown parent {s.parent}")
        return problems

    def warnings(self) -> list[str]:
        """List quality issues that do not block compilation."""
        warnings: list[str] = []
        names: dict[str, set[str]] = defaultdict(set)
        for n in self.nodes:
            for label in (n.name, *n.aliases):
                names[normalize(label)].add(n.id)
            if not n.summary:
                warnings.append(f"node {n.id}: missing summary")
        for label, owners in sorted(names.items()):
            if len(owners) > 1:
                warnings.append(f"name {label} used by {', '.join(sorted(owners))}")
        for owner, note in self.notes():
            if note.type in {"rule", "metric"} and not note.evidence:
                warnings.append(f"note {note.id} on {owner}: {note.type} without evidence")
        cited = {s.source for s in self.segments}
        for n in self.nodes:
            for fref in n.files:
                cited.update(self.matches_source(fref.path))
            for data in n.data:
                for path in data.files:
                    cited.update(self.matches_source(path))
        for src in self.sources:
            if src.parsed and src.path not in cited:
                warnings.append(f"source {src.path}: not referenced")
        groups: dict[str, list[Source]] = defaultdict(list)
        for src in self.sources:
            if src.version_group:
                groups[src.version_group].append(src)
        for group, members in sorted(groups.items()):
            chosen = [m for m in members if m.authoritative]
            if len(members) > 1 and len(chosen) != 1:
                warnings.append(
                    f"version group {group}: {len(chosen)} authoritative of {len(members)}"
                )
        return warnings
