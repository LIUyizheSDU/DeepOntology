"""Step 9: one entity per business object (P9) and contradictions (P10).

Nothing here changes stored extractions. Every build merges them again, so a
better decision or a correction by a person never needs a new extraction.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from ..model import Attribute, DataRef, NodeKind, Relevance, normalize
from ..text import clip, is_local_name
from .alike import add_evidence, bigrams, similarity, values
from .columns import TableResult
from .config import ConfigError
from .extract import Claim, Found, Ref
from .grouping import connected
from .lookup import Lookup
from .policies import compare_documents
from .quotes import missing_numbers
from .schemas import Card, Conflict, MergeDecision, MergeDecisions, Origin, Skeleton
from .tidy import tidy
from .work import Work

PAIRS_PER_CALL = 12
MAX_PAIRS = 2400
MAX_CONFLICTS = 300
#: Name overlap that makes two entities worth comparing.
ALIKE = 0.5
#: Text overlap for notes that say the same, and for notes worth comparing.
SAME_NOTE = 0.8
CLOSE_NOTE = 0.4
CORRECTIONS = "corrections.json"
#: Text overlap of one statement that was put on two related nodes.
SPREAD_NOTE = 0.7
_FILE = re.compile(r"\.(xlsx?|docx?|pdf|txt|csv|pptx?|md|json|py|html?|eml)$", re.IGNORECASE)
_SELF = re.compile(
    r"^本\W?(制度|办法|规定|细则|规程|协议|合同|指引|条例|方案|标准|规范|通知|预案)\W?$"
)


class Corrections(BaseModel):
    """Decisions by a person, applied to every build."""

    model_config = ConfigDict(extra="forbid")

    #: [name to keep, name to absorb]
    merge: list[tuple[str, str]] = []
    separate: list[tuple[str, str]] = []
    rename: dict[str, str] = {}
    #: Names of nodes to leave out.
    drop: list[str] = []
    #: Paths of files that are the current version of their group.
    current: list[str] = []

    @classmethod
    def load(cls, folder: Path) -> Corrections:
        """Read the corrections of a build directory, if there are any."""
        path = folder / CORRECTIONS
        if not path.is_file():
            return cls()
        try:
            return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, ValidationError) as error:
            raise ConfigError(f"{path} 格式有误：{error}") from error


@dataclass(eq=False)
class Entity:
    """A business object collected from all sources."""

    name: str
    kind: NodeKind = "entity"
    domain: str = ""
    summary: str = ""
    core: bool = False
    relevance: Relevance = "support"
    aliases: dict[str, str] = field(default_factory=dict)
    attributes: dict[str, Attribute] = field(default_factory=dict)
    data: list[DataRef] = field(default_factory=list)
    evidence: list[Ref] = field(default_factory=list)
    notes: list[Claim] = field(default_factory=list)
    files: Counter[str] = field(default_factory=Counter)
    degree: int = 0

    def labels(self) -> set[str]:
        """Return the normalized name and aliases."""
        return {normalize(self.name), *self.aliases}

    def alias(self, text: str) -> None:
        """Remember another name."""
        key = normalize(text)
        if not key or is_local_name(text):
            return
        if key != normalize(self.name) and len(text) <= 60:
            self.aliases.setdefault(key, text.strip())

    def weight(self) -> int:
        """Return how much is known about the entity."""
        return len(self.notes) + self.degree + len(self.attributes) + len(self.data)

    def absorb(self, other: Entity) -> None:
        """Take over everything known about *other*."""
        self.alias(other.name)
        for text in other.aliases.values():
            self.alias(text)
        for key, attribute in other.attributes.items():
            self.attributes.setdefault(key, attribute)
        self.summary = self.summary or other.summary
        self.domain = self.domain or other.domain
        self.data += other.data
        self.evidence += other.evidence
        self.notes += other.notes
        self.files += other.files
        self.degree += other.degree
        self.core = self.core or other.core
        if other.relevance == "core":
            self.relevance = "core"


@dataclass(eq=False)
class Relation:
    """A relation between two entities with everything said about it."""

    source: Entity
    target: Entity
    claim: Claim
    evidence: list[Ref]
    verified: bool
    notes: list[Claim] = field(default_factory=list)


@dataclass
class Merged:
    """The knowledge of the whole workspace before export."""

    entities: list[Entity] = field(default_factory=list)
    relations: list[Relation] = field(default_factory=list)
    counts: Counter[str] = field(default_factory=Counter)
    #: Old statements replaced by a newer version, for the report.
    superseded: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    #: What two documents regulate differently.
    differences: list[str] = field(default_factory=list)
    #: Origin of every document with rules, by uid.
    origins: dict[str, Origin] = field(default_factory=dict)


class Pool:
    """All entities by name."""

    def __init__(self) -> None:
        self.by_name: dict[str, Entity] = {}
        self.known_alias: dict[str, Entity | None] = {}

    def find(self, name: str) -> Entity | None:
        """Return the entity with this name, or with this name as a fixed alias."""
        key = normalize(name)
        return self.by_name.get(key) or self.known_alias.get(key)

    def add(self, name: str, **facts: object) -> Entity:
        """Return the entity with this name, creating it when it is new."""
        found = self.find(name)
        if found is None:
            found = Entity(name.strip()[:120], **facts)  # type: ignore[arg-type]
            self.by_name[normalize(found.name)] = found
        return found

    def entities(self) -> list[Entity]:
        """Return each entity once, in order of appearance."""
        return list(dict.fromkeys(self.by_name.values()))


def collect(
    skeleton: Skeleton,
    cards: dict[str, Card],
    of_file: dict[str, str],
    found: Sequence[Found],
    tables: Sequence[TableResult],
    titles: dict[str, str],
) -> tuple[Pool, list[tuple[Entity, Entity, Claim]], Counter[str]]:
    """Gather entities, relations and notes under their exact names."""
    pool = Pool()
    counts: Counter[str] = Counter()
    for e in skeleton.entities:
        name = e.name
        if normalize(name) in pool.by_name:
            name = f"{e.name}（{e.domain}）"
        entity = pool.add(name, kind=e.kind, domain=e.domain, summary=e.definition, core=True)
        entity.relevance = e.relevance
        for alias in e.aliases:
            entity.alias(alias)
    for entity in pool.entities():
        for key in entity.aliases:
            # An alias that two entities claim identifies neither.
            taken = key in pool.known_alias or key in pool.by_name
            pool.known_alias[key] = None if taken else entity

    domains = {d.name for d in skeleton.domains}
    edges: list[tuple[Entity, Entity, Claim]] = []
    for f in found:
        home = of_file.get(f.uid, "")
        local: dict[str, str] = {}
        for n in f.nodes:
            if not n.name.strip() or _FILE.search(n.name.strip()) or _SELF.match(n.name.strip()):
                continue
            entity = pool.add(n.name, kind=n.kind)
            if not entity.domain:
                entity.domain = n.domain if n.domain in domains else home
            if len(n.summary) > len(entity.summary) and not entity.core:
                entity.summary = n.summary
            for alias in n.aliases:
                entity.alias(alias)
                local[normalize(alias)] = n.name
            for a in n.attributes:
                if a.name.strip():
                    entity.attributes.setdefault(
                        normalize(a.name),
                        Attribute(
                            name=a.name,
                            type=a.type,
                            unit=a.unit,
                            values=a.values[:20],
                            description=a.description,
                        ),
                    )
            entity.evidence += [Ref(**q.model_dump()) for q in n.evidence]
            entity.files[f.uid] += 1

        def owner(
            name: str, names: dict[str, str] = local, home: str = home, uid: str = f.uid
        ) -> Entity:
            if _SELF.match(name):
                name = titles.get(uid) or name
            name = _FILE.sub("", name)
            known = pool.find(name) or pool.find(names.get(normalize(name), name))
            entity = known or pool.add(name)
            entity.domain = entity.domain or home
            return entity

        for c in f.claims:
            if c.verdict == "unsupported":
                counts["核验不通过"] += 1
                continue
            if c.type is None and (_FILE.search(c.source) or _FILE.search(c.target)):
                counts["两端是文件名的关系"] += 1
                continue
            source = owner(c.source)
            source.files[f.uid] += 1
            if c.target:
                target = owner(c.target)
                target.files[f.uid] += 1
                if target is source:
                    if c.type is not None:
                        source.notes.append(c)
                    continue
                edges.append((source, target, c))
            else:
                source.notes.append(c)

    for t in tables:
        m = t.meaning
        if not m.entity.strip():
            continue
        home = m.domain if m.domain in domains else of_file.get(t.uid, "")
        entity = pool.add(m.entity)
        entity.domain = entity.domain or home
        entity.summary = entity.summary or m.grain
        entity.files[t.uid] += 1
        for col in m.columns:
            name = col.attribute.strip() or col.column
            described = col.description + ("（含义不确定）" if col.uncertain else "")
            attribute = Attribute(
                name=name,
                type=col.type,
                unit=col.unit,
                column=col.column,
                key=col.column in m.key,
                description=described,
            )
            old = entity.attributes.get(normalize(name))
            if old is None or not old.column:
                entity.attributes[normalize(name)] = attribute
        entity.data.append(
            DataRef(
                files=t.files, table=t.table, header_row=t.header_row, rows=t.rows, note=m.grain
            )
        )
        proof = [Ref(segment=t.segment, role="data")] if t.segment else []
        entity.evidence += proof
        for formula in m.formulas:
            text = f"{formula.text}（{formula.cell}）" if formula.cell else formula.text
            entity.notes.append(
                Claim(
                    source=entity.name,
                    type="metric",
                    text=f"{formula.metric}：{text}",
                    evidence=proof,
                )
            )
        for caveat in m.caveats:
            entity.notes.append(
                Claim(source=entity.name, type="caveat", text=caveat.text, evidence=proof)
            )
        for j in m.joins:
            target = pool.add(j.target_entity)
            target.domain = target.domain or home
            if target is entity:
                continue
            join = f"{t.table}.{j.column} = {j.target_table}.{j.target_column}"
            claim = Claim(
                source=entity.name,
                target=target.name,
                name=j.relation[:80] or "关联",
                category="references",
                cardinality=j.cardinality,
                evidence=proof,
                join=join,
            )
            edges.append((entity, target, claim))
    for source, target, _ in edges:
        source.degree += 1
        target.degree += 1
    for uid, card in cards.items():
        for mention in card.entities:
            known = pool.find(mention.name)
            if known is not None:
                known.files[uid] += 1
    return pool, edges, counts


def candidate_pairs(entities: Sequence[Entity]) -> list[tuple[int, int]]:
    """Return entity pairs that may be one object: shared labels or similar names."""
    items = [(i, e) for i, e in enumerate(entities) if e.core or e.weight()]
    scores: dict[tuple[int, int], float] = {}
    labels: dict[str, list[int]] = defaultdict(list)
    grams: dict[str, list[int]] = defaultdict(list)
    for i, e in items:
        for label in e.labels():
            labels[label].append(i)
        for gram in bigrams(e.name):
            grams[gram].append(i)
    for owners in labels.values():
        for n, a in enumerate(owners[:12]):
            for b in owners[n + 1 : 12]:
                scores[(a, b)] = 2.0
    apart = {"role", "metric"}
    for owners in grams.values():
        if len(owners) > 150:
            continue  # Too common to say anything, such as 管理.
        for n, a in enumerate(owners):
            for b in owners[n + 1 :]:
                if (a, b) in scores:
                    continue
                x, y = entities[a], entities[b]
                if x.kind != y.kind and {x.kind, y.kind} & apart:
                    continue
                short, long = sorted((normalize(x.name), normalize(y.name)), key=len)
                inside = short in long and len(short) >= 2 and len(short) >= 0.6 * len(long)
                score = similarity(x.name, y.name)
                if score >= ALIKE or inside:
                    scores[(a, b)] = score
    ranked = sorted(scores, key=lambda p: (-scores[p], p))
    return ranked[:MAX_PAIRS]


def _profile(e: Entity) -> str:
    facts = [f"{e.name}（{e.kind}，{e.domain or '未归类'}）"]
    if e.aliases:
        facts.append(f"又称 {'、'.join(list(e.aliases.values())[:5])}")
    if e.summary:
        facts.append(f"定义：{clip(e.summary, 120)}")
    if e.attributes:
        facts.append("属性：" + "、".join(a.name for a in list(e.attributes.values())[:8]))
    facts += [f"条目：{clip(n.text, 70)}" for n in e.notes[:3]]
    return "；".join(facts)


async def merge_entities(
    work: Work, pool: Pool, corrections: Corrections, counts: Counter[str]
) -> tuple[dict[Entity, Entity], list[tuple[Entity, Entity]]]:
    """Decide which entities are one; return the mapping and subtype pairs."""
    entities = pool.entities()
    pairs = candidate_pairs(entities)
    base = work.llm.signature("merge", MergeDecisions)
    keys = {
        # Decisions are kept by name, so that they do not flip between builds.
        (a, b): "merge:"
        + base[:16]
        + ":"
        + "|".join(sorted((normalize(entities[a].name), normalize(entities[b].name))))
        for a, b in pairs
    }
    todo = [p for p in pairs if work.recall(keys[p], MergeDecision) is None]
    work.say(f"实体合并：{len(entities)} 个名称，{len(pairs)} 对候选，{len(todo)} 对要判断")

    async def one(batch: list[tuple[int, int]]) -> None:
        names = {f"g{n}": p for n, p in enumerate(batch, 1)}
        body = "\n\n".join(
            f"### {n}\n甲：{_profile(entities[a])}\n乙：{_profile(entities[b])}"
            for n, (a, b) in names.items()
        )
        answer = await work.llm.run("merge", {"候选": body}, MergeDecisions)
        for d in answer.results:
            if d.group in names:
                work.keep(keys[names[d.group]], "merge", d)

    batches = [todo[i : i + PAIRS_PER_CALL] for i in range(0, len(todo), PAIRS_PER_CALL)]
    await work.each("实体合并", batches, one)

    same: list[tuple[int, int]] = []
    apart: set[frozenset[int]] = set()
    subtypes: list[tuple[Entity, Entity]] = []
    preferred: dict[int, str] = {}
    where = {normalize(e.name): i for i, e in enumerate(entities)}
    for keep, gone in corrections.merge:
        x, y = where.get(normalize(keep)), where.get(normalize(gone))
        if x is not None and y is not None and x != y:
            same.append((x, y))
            preferred[x] = entities[x].name
    for left, right in corrections.separate:
        x, y = where.get(normalize(left)), where.get(normalize(right))
        if x is not None and y is not None:
            apart.add(frozenset((x, y)))
    refused = set(apart)
    for a, b in pairs:
        decision = work.recall(keys[(a, b)], MergeDecision)
        if decision is None:
            continue
        counts[f"合并判断 {decision.decision}"] += 1
        if decision.decision == "same":
            same.append((a, b))
            for i in (a, b):
                if normalize(decision.canonical) == normalize(entities[i].name):
                    preferred.setdefault(i, entities[i].name)
        else:
            if decision.decision != "unclear":
                apart.add(frozenset((a, b)))
            if decision.decision == "subtype":
                parent = where.get(normalize(decision.parent))
                if parent in (a, b):
                    child = a if parent == b else b
                    subtypes.append((entities[child], entities[parent]))

    # A person's decision outweighs what the model said earlier.
    ordered = {normalize(n) for pair in corrections.merge for n in pair}
    forced = {i for i, e in enumerate(entities) if normalize(e.name) in ordered}
    apart = {p for p in apart if not p <= forced or p in refused}
    # Never join two objects through a third one when they were told apart.
    cluster = {i: {i} for i in range(len(entities))}
    for a, b in same:
        left_set, right_set = cluster[a], cluster[b]
        if left_set is right_set or any(
            frozenset((i, j)) in apart for i in left_set for j in right_set
        ):
            continue
        left_set |= right_set
        for i in right_set:
            cluster[i] = left_set
    mapping: dict[Entity, Entity] = {}
    for members in {id(c): c for c in cluster.values()}.values():
        best = min(
            members,
            key=lambda i: (not entities[i].core, i not in preferred, -entities[i].weight(), i),
        )
        for i in sorted(members):
            mapping[entities[i]] = entities[best]
            if i != best:
                entities[best].absorb(entities[i])
                counts["合并掉的名称"] += 1
    return mapping, subtypes


def _sources(work: Work, claim: Claim) -> set[str]:
    return {work.segs[r.segment].uid for r in claim.evidence if r.segment in work.segs}


def deduplicate(notes: list[Claim]) -> list[Claim]:
    """Join notes that say the same with the same numbers; keep all evidence."""
    out: list[Claim] = []
    for note in sorted(notes, key=lambda c: (c.verdict != "verified", -len(c.text), c.text)):
        for kept in out:
            if (
                kept.type == note.type
                and values(kept) == values(note)
                and similarity(kept.sentence(), note.sentence()) >= SAME_NOTE
            ):
                add_evidence(kept, note)
                break
        else:
            out.append(note)
    return out


def drop_repeats(merged: Merged) -> int:
    """Keep a statement once when it sits on two related nodes; return the number dropped.

    It stays where its wording names the node, otherwise where more is known.
    Nodes without a relation keep their copies, since neither leads to the other.
    """
    near: dict[int, set[int]] = defaultdict(set)
    for r in merged.relations:
        near[id(r.source)].add(id(r.target))
        near[id(r.target)].add(id(r.source))
    places: dict[tuple[str, str], list[tuple[Entity, Claim]]] = defaultdict(list)
    for e in merged.entities:
        for c in e.notes:
            for segment in {r.segment for r in c.evidence if r.quote}:
                places[(segment, str(c.type))].append((e, c))
    gone: set[int] = set()
    for items in places.values():
        for i, (e, c) in enumerate(items):
            for f, d in items[i + 1 :]:
                if id(c) in gone or id(d) in gone or id(f) not in near[id(e)]:
                    continue
                if values(c) != values(d) or similarity(c.text, d.text) < SPREAD_NOTE:
                    continue

                def fit(owner: Entity, claim: Claim) -> tuple[bool, int, int]:
                    text = normalize(claim.text + claim.condition)
                    named = [len(x) for x in owner.labels() if len(x) >= 2 and x in text]
                    return claim.verdict == "verified", max(named, default=0), owner.weight()

                loser = (e, c) if fit(e, c) < fit(f, d) else (f, d)
                keeper = d if loser[1] is c else c
                add_evidence(keeper, loser[1])
                gone.add(id(loser[1]))
    for e in merged.entities:
        e.notes = [c for c in e.notes if id(c) not in gone]
    return len(gone)


async def settle_conflicts(
    work: Work,
    lookup: Lookup,
    cards: dict[str, Card],
    owners: list[Entity | Relation],
    merged: Merged,
) -> None:
    """Compare close notes on one owner and apply the model's explanation."""
    clusters: list[tuple[float, Entity | Relation, list[Claim]]] = []
    for owner in owners:
        for kind in ("rule", "metric", "definition"):
            notes = [n for n in owner.notes if n.type == kind]
            links = []
            best = 0.0
            for i, a in enumerate(notes):
                for j in range(i + 1, len(notes)):
                    b = notes[j]
                    if _sources(work, a) == _sources(work, b) and values(a) == values(b):
                        continue
                    score = similarity(a.text + a.condition, b.text + b.condition)
                    if score >= CLOSE_NOTE:
                        links.append((i, j))
                        best = max(best, score)
            for members in connected(len(notes), links):
                clusters.append((best, owner, [notes[i] for i in members[:6]]))
    clusters.sort(key=lambda c: -c[0])
    if len(clusters) > MAX_CONFLICTS:
        work.problem("冲突判断", f"{len(clusters) - MAX_CONFLICTS} 组相近说法没有比较")
    clusters = clusters[:MAX_CONFLICTS]
    work.say(f"冲突判断：{len(clusters)} 组相近说法")

    def line(name: str, c: Claim) -> str:
        where = []
        for uid in sorted(_sources(work, c)):
            card = cards.get(uid)
            tag = f"{card.doc_type}/{card.authority}" if card else ""
            for g in work.groups:
                if g.kind == "versions" and uid in g.members:
                    tag += "，有多个版本" + ("，这是现行版" if g.current == uid else "")
            where.append(f"{work.docs[uid].path}（{tag}）")
        quotes = "；".join(clip(r.quote, 160) for r in c.evidence[:3])
        return f"[{name}] {c.sentence()}\n来源：{'；'.join(where[:3])}\n引句：{quotes}"

    async def one(cluster: tuple[float, Entity | Relation, list[Claim]]) -> None:
        _, owner, notes = cluster
        names = {f"c{n}": c for n, c in enumerate(notes, 1)}
        body = "\n\n".join(line(n, c) for n, c in names.items())
        if isinstance(owner, Entity):
            title = f"{owner.name}：{clip(owner.summary, 120)}"
        else:
            title = f"{owner.source.name} —{owner.claim.name}→ {owner.target.name}"
        key = work.key("conflict", Conflict, [body])
        answer = work.recall(key, Conflict)
        if answer is None:
            sections = {"对象": title, "各条说法": body, "补充材料": ""}
            answer = await work.llm.run("conflict", sections, Conflict)
            uid = next(iter(sorted(set().union(*(_sources(work, c) for c in notes)))), "")
            if answer.needs and uid:
                extra = []
                for need in answer.needs:
                    segs, facts = lookup.fulfil(need, uid, {})
                    extra += [facts] if facts else []
                    extra += [lookup.line(s, 800) for s in segs[:2]]
                if extra:
                    sections["补充材料"] = "\n\n".join(extra)
                    answer = await work.llm.run("conflict", sections, Conflict)
            work.keep(key, "conflict", answer)
        _apply(work, owner, names, answer, merged)

    await work.each("冲突判断", clusters, one)


def _apply(
    work: Work, owner: Entity | Relation, names: dict[str, Claim], answer: Conflict, merged: Merged
) -> None:
    merged.counts[f"相近说法 {answer.cause}"] += 1
    title = owner.name if isinstance(owner, Entity) else owner.claim.name
    if answer.cause == "version" and answer.current in names:
        for name, c in names.items():
            if name != answer.current and c in owner.notes:
                owner.notes.remove(c)
                merged.superseded.append(
                    f"{title}：{clip(c.text, 100)}（{clip(answer.reason, 80)}）"
                )
    elif answer.cause == "scope":
        for s in answer.conditions:
            claim = names.get(s.id)
            if claim is None or claim.condition or not s.condition.strip():
                continue
            texts = [work.segs[r.segment].piece.text for r in claim.evidence]
            paths = [work.segs[r.segment].path for r in claim.evidence]
            if not missing_numbers(s.condition, [*texts, *paths]):
                claim.condition = s.condition
                # The condition was added after verification.
                claim.verdict = "partial"
    elif answer.cause == "wording":
        doubles = [names[d] for d in answer.duplicates if d in names]
        kept = [c for c in names.values() if c not in doubles]
        if kept:
            for c in doubles:
                if c in owner.notes and values(c) <= values(kept[0]):
                    add_evidence(kept[0], c)
                    owner.notes.remove(c)
    elif answer.cause == "conflict":
        merged.conflicts.append(f"{title}：{answer.caveat or answer.reason}")
        for c in names.values():
            c.verdict = "disputed"
        if answer.caveat:
            proof = [r for c in names.values() for r in c.evidence[:1]]
            owner.notes.append(
                Claim(source=title, type="caveat", text=answer.caveat, evidence=proof)
            )


def _relations(edges: Iterable[tuple[Entity, Entity, Claim]]) -> list[Relation]:
    """Join edges between the same two entities that say the same."""
    between: dict[tuple[int, int], list[Relation]] = defaultdict(list)
    out: list[Relation] = []
    # Relations first, so that notes on relations find their owner.
    for source, target, c in sorted(edges, key=lambda e: e[2].type is not None):
        if source is target:
            if c.type is not None:
                source.notes.append(c)
            continue
        near = between[(id(source), id(target))]
        same = next(
            (r for r in near if normalize(r.claim.name) == normalize(c.name)), None
        ) or next((r for r in near if similarity(r.claim.name, c.name) >= 0.6), None)
        if c.type is not None:
            if same is None and near:
                same = near[0]
            if same is not None:
                same.notes.append(c)
            else:
                source.notes.append(c)
            continue
        if same is None:
            same = Relation(source, target, c, list(c.evidence), c.verdict == "verified")
            near.append(same)
            out.append(same)
        else:
            same.evidence += [r for r in c.evidence if r not in same.evidence]
            same.verified = same.verified or c.verdict == "verified"
            same.claim.join = same.claim.join or c.join
    return out


async def merge(
    work: Work,
    lookup: Lookup,
    skeleton: Skeleton,
    cards: dict[str, Card],
    of_file: dict[str, str],
    found: Sequence[Found],
    tables: Sequence[TableResult],
    corrections: Corrections,
    origins: dict[str, Origin],
) -> Merged:
    """Merge all extractions into entities and relations."""
    # Merging edits claims; the callers' copies must stay as extracted.
    found = [f.model_copy(deep=True) for f in found]
    titles = {uid: o.title for uid, o in origins.items() if o.title}
    pool, edges, counts = collect(skeleton, cards, of_file, found, tables, titles)
    merged = Merged(counts=counts, origins=origins)
    mapping, subtypes = await merge_entities(work, pool, corrections, counts)
    moved = [(mapping[a], mapping[b], c) for a, b, c in edges]
    merged.relations = _relations(moved)
    linked = {(id(r.source), id(r.target)) for r in merged.relations}
    for child, parent in subtypes:
        a, b = mapping[child], mapping[parent]
        if a is not b and (id(a), id(b)) not in linked:
            claim = Claim(source=a.name, target=b.name, name="是一种", category="subtype_of")
            merged.relations.append(Relation(a, b, claim, [], False))
            linked.add((id(a), id(b)))
    merged.entities = list(dict.fromkeys(mapping.values()))
    renamed = {normalize(k): v for k, v in corrections.rename.items()}
    for e in merged.entities:
        if normalize(e.name) in renamed:
            old, e.name = e.name, renamed[normalize(e.name)]
            e.alias(old)
        e.notes = deduplicate(e.notes)
    for r in merged.relations:
        r.notes = deduplicate(r.notes)
    counts["相连节点上的重复条目"] += drop_repeats(merged)
    owners: list[Entity | Relation] = [*merged.entities, *merged.relations]
    await settle_conflicts(work, lookup, cards, owners, merged)
    placed = [(e, c) for e in merged.entities for c in e.notes]
    placed += [(r.source, c) for r in merged.relations for c in r.notes]
    for owner, caveat, conflict in await compare_documents(work, placed, origins):
        owner.notes.insert(0, caveat)
        if caveat.text not in merged.differences:
            merged.differences.append(caveat.text)
            counts["文件间不一致" + ("（矛盾）" if conflict else "（范围不同或不明）")] += 1
    # Last, so that comparisons above see every source that makes a statement.
    counts["意思重复、已并掉的条目"] += await tidy(
        work,
        [
            *((e.name, e) for e in merged.entities),
            *((f"{r.source.name} {r.claim.name} {r.target.name}", r) for r in merged.relations),
        ],
    )
    gone = {normalize(d) for d in corrections.drop}
    merged.entities = [e for e in merged.entities if normalize(e.name) not in gone]
    alive = {id(e) for e in merged.entities}
    merged.relations = [
        r for r in merged.relations if id(r.source) in alive and id(r.target) in alive
    ]
    return merged
