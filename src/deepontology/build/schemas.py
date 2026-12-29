"""Answer formats of the model tasks. Enumerations match the graph model.

Only fields without which an answer is useless are required. A missing remark
must not cost a whole answer.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..model import (
    AttributeType,
    Cardinality,
    EdgeCategory,
    EvidenceRole,
    NodeKind,
    NoteType,
    Relevance,
    SourceRole,
)


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Need(_Answer):
    """A request for more material, fulfilled by the program."""

    kind: Literal["segment", "reference", "search", "table"]
    query: str
    reason: str = ""
    blocks: str = ""


# P1 transcribe


class PageBlock(_Answer):
    type: Literal["heading", "paragraph", "list", "table", "figure"]
    text: str = ""
    level: int = 0
    rows: list[list[str]] = []


class PageText(_Answer):
    blocks: list[PageBlock]
    unreadable: bool = False


# P2 card


class CardEntity(_Answer):
    name: str
    aliases: list[str] = []
    kind: NodeKind = "entity"


class Signal(_Answer):
    kind: Literal["rule", "metric", "procedure", "definition", "caveat", "relation"]
    segment: str
    why: str = ""
    seen: bool = True


class Card(_Answer):
    file: str
    purpose: str = ""
    doc_type: SourceRole = "other"
    authority: Literal["official", "draft", "personal", "external", "unknown"] = "unknown"
    domains: list[str] = Field(default=[], max_length=3)
    entities: list[CardEntity] = Field(default=[], max_length=8)
    signals: list[Signal] = []
    version_hints: list[str] = []


class Cards(_Answer):
    cards: list[Card]


# P3 relation


class FileRelation(_Answer):
    relation: Literal["versions", "series", "excerpt", "same_content", "unrelated", "unclear"]
    order: list[str] = []
    current: str = ""
    main: str = ""
    interchangeable: bool = False
    outliers: list[str] = []
    basis: Literal["effective_date", "repeal_notice", "version_number", "filename", "none"] = "none"
    reason: str = ""


# P4 folder


class Topic(_Answer):
    name: str
    summary: str = ""
    files: list[str] = []


class FolderEntity(CardEntity):
    definition: str = ""
    files: list[str] = []


class FolderSummary(_Answer):
    topics: list[Topic]
    entities: list[FolderEntity] = []
    off_topic: list[str] = []


# P5 skeleton


class SkeletonDomain(_Answer):
    name: str
    summary: str = ""
    labels: list[str] = []
    shared: bool = False


class AmbiguousTerm(_Answer):
    term: str
    meanings: list[str]


class Domains(_Answer):
    workspace_summary: str
    domains: list[SkeletonDomain]
    ambiguous_terms: list[AmbiguousTerm] = []


class DomainEntity(CardEntity):
    definition: str = ""
    relevance: Relevance = "core"


class DomainEntities(_Answer):
    entities: list[DomainEntity]


class SkeletonEntity(DomainEntity):
    domain: str


class Skeleton(Domains):
    """The stored skeleton, joined by the program from both answers."""

    entities: list[SkeletonEntity]


# P2b origin


class Origin(_Answer):
    """Where a document with rules comes from and whom it binds."""

    title: str = ""
    kind: Literal["internal", "external", "reference", "contract", "template", "other"] = "other"
    issuer: str = ""
    applies_to: str = ""
    effective: str = ""


# P6 extract


class Quote(_Answer):
    segment: str
    role: EvidenceRole = "mentions"
    quote: str


class NewAttribute(_Answer):
    name: str
    type: AttributeType = "text"
    unit: str = ""
    values: list[str] = []
    description: str = ""


class NewNode(CardEntity):
    is_new: bool = False
    domain: str = ""
    summary: str = ""
    attributes: list[NewAttribute] = []
    evidence: list[Quote] = []


class NewEdge(_Answer):
    source: str
    target: str
    name: str
    inverse_name: str = ""
    category: EdgeCategory = "other"
    cardinality: Cardinality = ""
    evidence: list[Quote] = Field(min_length=1)


class Owner(_Answer):
    """The node a note belongs to, or the edge given by its three parts."""

    node: str = ""
    edge: list[str] = Field(default=[], description="[source, name, target]")


class NewNote(_Answer):
    owner: Owner
    type: NoteType
    text: str
    condition: str = ""
    value: str = ""
    unit: str = ""
    exceptions: list[str] = []
    evidence: list[Quote] = Field(min_length=1)


class Extraction(_Answer):
    nodes: list[NewNode] = []
    edges: list[NewEdge] = []
    notes: list[NewNote] = []
    needs: list[Need] = Field(default=[], max_length=3)


# P7 table


class TableColumn(_Answer):
    column: str
    attribute: str
    type: AttributeType = "text"
    unit: str = ""
    description: str = ""
    uncertain: bool = False


class TableJoin(_Answer):
    column: str
    target_entity: str
    target_table: str
    target_column: str
    relation: str = ""
    cardinality: Cardinality = ""


class TableFormula(_Answer):
    metric: str
    text: str
    cell: str = ""


class TableCaveat(_Answer):
    text: str
    columns: list[str] = []


class TableMeaning(_Answer):
    grain: str = ""
    entity: str
    is_new: bool = False
    domain: str = ""
    key: list[str] = []
    columns: list[TableColumn]
    joins: list[TableJoin] = []
    formulas: list[TableFormula] = []
    caveats: list[TableCaveat] = []
    needs: list[Need] = Field(default=[], max_length=3)


# P8 verify


class Verdict(_Answer):
    id: str
    verdict: Literal["supported", "partial", "unsupported"]
    problem: str = ""
    suggested_text: str = ""


class Verdicts(_Answer):
    results: list[Verdict]


# P9 merge


class MergeDecision(_Answer):
    group: str
    decision: Literal["same", "subtype", "related", "different", "unclear"]
    canonical: str = ""
    parent: str = ""
    reason: str = ""


class MergeDecisions(_Answer):
    results: list[MergeDecision]


# P11 compare


class Difference(_Answer):
    topic: str = ""
    left: list[str]
    right: list[str]
    relation: Literal["conflict", "scope", "unclear"] = "unclear"
    statement: str


class Comparison(_Answer):
    differences: list[Difference] = Field(default=[], max_length=15)


# P10 conflict


class Scope(_Answer):
    id: str
    condition: str


class Conflict(_Answer):
    cause: Literal["version", "scope", "wording", "conflict", "unclear"]
    current: str = ""
    conditions: list[Scope] = []
    duplicates: list[str] = []
    caveat: str = ""
    reason: str = ""
    needs: list[Need] = Field(default=[], max_length=3)


# P13 review


class ReviewSide(_Answer):
    ids: list[str]
    about: str = ""
    quote: str = ""


class Review(_Answer):
    verdict: Literal["conflict", "apart", "same", "unclear"]
    sides: list[ReviewSide] = []
    statement: str = ""
    reason: str = ""
    needs: list[Need] = Field(default=[], max_length=3)


class Reviewed(_Answer):
    """A review with the result of the program's checks."""

    answer: Review
    #: What was wrong with the evidence; the contradiction then stays as it was.
    flaw: str = ""


# P12 tidy


class Repeats(_Answer):
    keep: str
    drop: list[str]


class Tidy(_Answer):
    groups: list[Repeats] = []
