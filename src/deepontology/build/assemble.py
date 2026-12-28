"""Turn merged knowledge into the graph document that agents navigate."""

from __future__ import annotations

import fnmatch
import hashlib
import re
from collections import Counter, defaultdict

from ..i18n import w
from ..model import (
    DataRef,
    Dispute,
    Domain,
    Edge,
    EvidenceRef,
    EvidenceRole,
    FileRef,
    Graph,
    Node,
    Note,
    Status,
    normalize,
)
from ..text import clip
from .extract import Claim, Ref
from .merge import Disagreement, Entity, Merged, Relation
from .policies import applies
from .schemas import Card, Skeleton
from .state import State
from .work import Work

MAX_FILES = 12
MAX_MEMBERS = 60
MAX_EVIDENCE = 12
_PREFIX = {"rule": "r", "metric": "m", "procedure": "p", "caveat": "c", "definition": "d"}
_MOVED = "id:"


def _hash(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:10]


def node_ids(state: State, entities: list[Entity]) -> dict[Entity, tuple[str, list[str]]]:
    """Give every entity its ID from earlier builds, and list the IDs it replaced."""
    known = state.labels()
    taken: set[str] = set()
    out: dict[Entity, str] = {}
    # A name decides before an alias does, and known objects before new ones.
    for use_alias in (False, True):
        for e in entities:
            if e in out:
                continue
            labels = list(e.aliases) if use_alias else [normalize(e.name)]
            found = next((known[x] for x in labels if known.get(x, "") not in {"", *taken}), "")
            if found:
                out[e] = found
                taken.add(found)
    for e in entities:
        if e not in out:
            salt = 0
            while (ident := "n_" + _hash(normalize(e.name), str(salt or ""))) in taken:
                salt += 1
            out[e] = ident
            taken.add(ident)
    fresh: dict[str, str] = {}
    names = {normalize(e.name) for e in entities}
    for e, ident in out.items():
        fresh[normalize(e.name)] = ident
        for label in e.aliases:
            if label in names:
                continue
            old = known.get(label)
            if old and old != ident and old not in taken:
                fresh[_MOVED + old] = ident
            fresh.setdefault(label, ident)
    state.save_labels(fresh)
    moved = {k.removeprefix(_MOVED): v for k, v in state.labels().items() if k.startswith(_MOVED)}
    former: dict[str, list[str]] = {}
    for old, ident in moved.items():
        # Follow a chain of merges to the node that is alive now.
        for _ in range(10):
            if ident in taken or ident not in moved:
                break
            ident = moved[ident]
        if old not in taken and ident in taken:
            former.setdefault(ident, []).append(old)
    return {e: (ident, sorted(former.get(ident, []))) for e, ident in out.items()}


def _pattern(paths: list[str], everything: list[str]) -> str:
    """Return a glob that matches exactly these paths, if a simple one exists."""
    masked = {re.sub(r"\d+", "*", p.replace("[", "[[]")) for p in paths}
    if len(paths) < 3 or len(masked) != 1:
        return ""
    glob = re.sub(r"\*(?:[-_.]?\*)+", "*", masked.pop())
    found = {p for p in everything if fnmatch.fnmatchcase(p, glob)}
    return glob if found == set(paths) else ""


class Exporter:
    """Write entities, relations and notes with stable IDs and checked evidence."""

    def __init__(self, work: Work, cards: dict[str, Card]) -> None:
        self.work = work
        self.cards = cards
        self.paths = work.all_paths
        self.used: set[str] = set()
        #: IDs of the exported notes by the identity of their claims.
        self.notes: dict[int, str] = {}

    def _refs(self, refs: list[Ref]) -> list[EvidenceRef]:
        out: list[EvidenceRef] = []
        seen: set[tuple[str, str]] = set()
        for r in refs:
            if r.segment in self.work.segs and (r.segment, r.quote) not in seen:
                seen.add((r.segment, r.quote))
                out.append(EvidenceRef.model_validate(r.model_dump()))
        # Quotes first: they are what a reader can check at once.
        return sorted(out, key=lambda r: not r.quote)[:MAX_EVIDENCE]

    def _id(self, prefix: str, *parts: str) -> str:
        ident = f"{prefix}_{_hash(*parts)}"
        n = 1
        while ident in self.used:
            n += 1
            ident = f"{prefix}_{_hash(*parts, str(n))}"
        self.used.add(ident)
        return ident

    def note(self, owner: str, c: Claim) -> Note:
        """Convert one claim about a node or relation."""
        assert c.type is not None
        refs = self._refs(c.evidence)
        status: Status = "proposed"
        if c.verdict == "disputed":
            status = "disputed"
        elif c.verdict == "verified" and c.numbers_ok and any(r.quote for r in refs):
            status = "verified"
        text = c.text.strip()
        self.notes[id(c)] = ident = self._id(_PREFIX[c.type], owner, normalize(text))
        return Note(
            id=ident,
            type=c.type,
            text=text,
            condition=c.condition,
            value=c.value,
            unit=c.unit,
            exceptions=[x for x in c.exceptions if x.strip()],
            status=status,
            evidence=refs,
        )

    def files(self, e: Entity) -> list[FileRef]:
        """List the files about an entity, a uniform series as one entry."""
        roles: dict[str, EvidenceRole] = {
            "policy": "rule",
            "data": "data",
            "template": "template",
        }
        out: list[FileRef] = []
        entries = 0
        covered: set[str] = set()
        ranked = sorted(e.files.items(), key=lambda kv: (-kv[1], self.work.docs[kv[0]].path))
        for uid, _ in ranked:
            if uid in covered or entries == MAX_FILES:
                continue
            entries += 1
            card = self.cards.get(uid)
            role = roles.get(card.doc_type, "mentions") if card else "mentions"
            paths, note = [self.work.docs[uid].path], ""
            for g in self.work.groups:
                if g.kind == "series" and g.uniform and uid in g.members:
                    covered.update(g.members)
                    members = [self.work.docs[m].path for m in g.members]
                    note = w("成套文件，共 {0} 份", len(members))
                    glob = _pattern(members, self.paths)
                    # Without a simple pattern the members are named one by one.
                    paths = [glob] if glob else sorted(members)[:MAX_MEMBERS]
            out += [FileRef(path=p, role=role, note=note) for p in paths]
        return out

    def node(self, e: Entity, ident: str, former: list[str], domain: str, linked: bool) -> Node:
        """Convert one entity; *linked* says it takes part in a verified relation."""
        notes = [self.note(ident, c) for c in e.notes]
        checked = linked or any(n.status == "verified" for n in notes)
        busy = len(e.files) >= 4 and e.weight() >= 5
        return Node(
            id=ident,
            former_ids=former,
            name=e.name,
            kind=e.kind,
            domain=domain,
            aliases=list(e.aliases.values())[:12],
            summary=clip(e.summary, 240),
            relevance="core" if e.relevance == "core" or busy else "support",
            status="verified" if checked else "proposed",
            attributes=list(e.attributes.values()),
            data=[self._data(d) for d in e.data],
            notes=notes,
            files=self.files(e),
            evidence=self._refs(e.evidence)[:6],
        )

    def _data(self, d: DataRef) -> DataRef:
        glob = _pattern(d.files, self.paths)
        return d.model_copy(update={"files": [glob] if glob else d.files[:50]})

    def edge(self, r: Relation, source: str, target: str) -> Edge:
        """Convert one relation."""
        ident = self._id("e", source, target, normalize(r.claim.name))
        refs = self._refs(r.evidence)
        checked = r.verified and any(x.quote for x in refs)
        return Edge(
            id=ident,
            source=source,
            target=target,
            name=r.claim.name,
            inverse_name=r.claim.inverse_name[:80],
            category=r.claim.category,
            cardinality=r.claim.cardinality,
            join=r.claim.join,
            status="verified" if checked else "proposed",
            notes=[self.note(ident, c) for c in r.notes],
            evidence=refs,
        )

    def dispute(self, d: Disagreement) -> Dispute | None:
        """Convert a contradiction, if statements of two sides are in the graph."""
        sides = [[self.notes[id(c)] for c in side if id(c) in self.notes] for side in d.sides]
        sides = [side for side in sides if side]
        if len(sides) < 2:
            return None
        ident = self._id("x", *sorted(i for side in sides for i in side))
        return Dispute(id=ident, topic=d.topic, kind=d.kind, text=d.text, sides=sides)


_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def series_spans(work: Work) -> dict[str, str]:
    """Tell for the members of a series which dates all its tables cover together.

    One member is described for the whole series, and its dates are not those of the rest.
    """
    out: dict[str, str] = {}
    for g in work.groups:
        if g.kind != "series":
            continue
        ranges: dict[str, list[tuple[str, str]]] = defaultdict(list)
        docs = [work.docs[uid] for uid in g.members if uid in work.docs]
        for doc in docs:
            for c in doc.content.tables[0].columns if doc.content.tables else []:
                if c.type == "date" and _DAY.match(c.low) and _DAY.match(c.high):
                    ranges[c.name].append((c.low[:10], c.high[:10]))
        for name, found in ranges.items():
            if len(found) == len(docs) >= 2 and len(set(found)) > 1:
                first, last = min(x for x, _ in found), max(y for _, y in found)
                text = w("全套 {0} 份，{1} {2} 至 {3}", len(docs), name, first, last)
                out.update(dict.fromkeys(g.members, text))
                break
    return out


def assemble(
    work: Work,
    evidence: Graph,
    skeleton: Skeleton,
    cards: dict[str, Card],
    of_file: dict[str, str],
    merged: Merged,
) -> Graph:
    """Join the evidence layer with domains, nodes and relations."""
    linked = {id(x) for r in merged.relations for x in (r.source, r.target)}
    # A name alone tells an agent nothing, even if the skeleton chose it.
    kept = [e for e in merged.entities if e.notes or e.data or e.attributes or id(e) in linked]
    dropped = len(merged.entities) - len(kept)
    if dropped:
        merged.counts[w("没有内容、不放进图谱的名称")] += dropped
    ids = node_ids(work.state, kept)
    domains = {
        d.name: Domain(
            id=f"D_{_hash(normalize(d.name))}", name=d.name, summary=d.summary, shared=d.shared
        )
        for d in skeleton.domains
    }
    verified = {id(x) for r in merged.relations if r.verified for x in (r.source, r.target)}
    out = Exporter(work, cards)
    nodes = [
        out.node(
            e,
            *ids[e],
            domains[e.domain].id if e.domain in domains else "",
            id(e) in verified,
        )
        for e in kept
    ]
    edges = [out.edge(r, ids[r.source][0], ids[r.target][0]) for r in merged.relations]
    excerpts = {
        uid: work.docs[g.current].path
        for g in work.groups
        if g.kind == "excerpt" and g.current
        for uid in g.members
        if uid != g.current
    }
    by_path = {d.path: uid for uid, d in work.docs.items()}
    spans = series_spans(work)
    sources = []
    for s in evidence.sources:
        uid = by_path.get(s.path)
        if uid is None:
            # Kept away from the model: found by search and read, but not described.
            note = work.private_notes.get(s.path, "")
            sources.append(
                s.model_copy(update={"summary": w("用户说明：{0}", note)}) if note else s
            )
            continue
        card = cards.get(uid)
        home = of_file.get(uid, "")
        summary = card.purpose if card else ""
        if uid in spans and summary:
            summary = w("{0}（{1}）", summary, spans[uid])
        if uid in excerpts:
            summary = w("{0}（节选，完整内容见 {1}）", summary, excerpts[uid]).strip()
        if work.docs[uid].treatment.note:
            summary = w("{0}（用户说明：{1}）", summary, work.docs[uid].treatment.note).strip()
        sources.append(
            s.model_copy(
                update={
                    "role": card.doc_type if card else s.role,
                    "domain": domains[home].id if home in domains else "",
                    "summary": summary,
                    "title": merged.origins[uid].title if uid in merged.origins else "",
                    "applies": applies(merged.origins.get(uid)),
                }
            )
        )
    disputes = [x for d in merged.disputes if (x := out.dispute(d)) is not None]
    workspace = evidence.workspace.model_copy(update={"summary": skeleton.workspace_summary})
    return Graph(
        workspace=workspace,
        domains=list(domains.values()),
        nodes=nodes,
        edges=edges,
        sources=sources,
        segments=evidence.segments,
        disputes=disputes,
        uncompared=merged.uncompared,
    )


def quality(graph: Graph) -> dict[str, object]:
    """Return the counts by which two builds of a graph can be compared."""
    notes = [n for _, n in graph.notes()]
    linked = {x for e in graph.edges for x in (e.source, e.target)}
    cited = {r.segment for n in notes for r in n.evidence}
    return {
        "domains": len(graph.domains),
        "nodes": len(graph.nodes),
        "core_nodes": sum(n.relevance == "core" for n in graph.nodes),
        "nodes_by_kind": dict(Counter(n.kind for n in graph.nodes).most_common()),
        "isolated_nodes": sum(n.id not in linked for n in graph.nodes),
        "nodes_without_domain": sum(not n.domain for n in graph.nodes),
        "edges": len(graph.edges),
        "edges_by_status": dict(Counter(e.status for e in graph.edges)),
        "notes": len(notes),
        "notes_by_type": dict(Counter(n.type for n in notes).most_common()),
        "notes_by_status": dict(Counter(n.status for n in notes)),
        "disputes": len(graph.disputes),
        "files_cited": len({s.source for s in graph.segments if s.id in cited}),
    }
