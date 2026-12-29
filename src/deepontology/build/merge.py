"""Step 9: one entity per business object (P9) and contradictions (P10).

Nothing here changes stored extractions. Every build merges them again, so a
better decision or a correction by a person never needs a new extraction.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from ..corrections import Corrections
from ..i18n import w
from ..model import Attribute, DataRef, NodeKind, Relevance, normalize
from ..text import clip, is_local_name
from .alike import add_evidence, bigrams, similarity, values
from .columns import TableResult
from .extract import Claim, Found, Ref
from .grouping import connected
from .lookup import Lookup
from .policies import compare_documents, own_matters
from .quotes import missing_numbers
from .review import review
from .schemas import Card, Conflict, MergeDecision, MergeDecisions, Origin, Skeleton
from .tidy import tidy
from .work import Work

PAIRS_PER_CALL = 12
MAX_PAIRS = 2400
#: Similar statements compared in one call.
PER_CONFLICT = 8
#: Name overlap that makes two entities worth comparing.
ALIKE = 0.5
#: Text overlap for notes that say the same, and for notes worth comparing.
SAME_NOTE = 0.8
CLOSE_NOTE = 0.4
#: Text overlap of one statement that was put on two related nodes.
SPREAD_NOTE = 0.7
_FILE = re.compile(r"\.(xlsx?|docx?|pdf|txt|csv|pptx?|md|json|py|html?|eml)$", re.IGNORECASE)
_SELF = re.compile(
    r"^本\W?(制度|办法|规定|细则|规程|协议|合同|指引|条例|方案|标准|规范|通知|预案)\W?$"
    r"|^(this|these) (policy|rules|procedure|agreement|contract|guide|guideline"
    r"|standard|document|notice|plan)$",
    re.IGNORECASE,
)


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


@dataclass(eq=False)
class Disagreement:
    """Statements that contradict each other; a person decides which one holds."""

    topic: str
    kind: Literal["conflict", "unclear"]
    text: str
    #: Statements on one side agree.
    sides: list[list[Claim]]
    #: What tells agents about it.
    caveats: list[Claim] = field(default_factory=list)
    #: What the numbers c1, c2, … in the text stand for.
    cited: dict[str, str] = field(default_factory=dict)
    #: Set when a review found that there is no contradiction.
    dropped: bool = False

    def claims(self) -> list[Claim]:
        """Return the statements of all sides."""
        return [c for side in self.sides for c in side]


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
    #: What is left for a person to decide.
    disputes: list[Disagreement] = field(default_factory=list)
    #: Statements left out because a person preferred another one.
    declined: list[str] = field(default_factory=list)
    #: Apparent contradictions that a review of the files cleared up, with the reason.
    cleared: list[str] = field(default_factory=list)
    uncompared: int = 0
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
            name = w("{0}（{1}）", e.name, e.domain)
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
            name = _FILE.sub("", name).strip() or name
            known = pool.find(name) or pool.find(names.get(normalize(name), name))
            entity = known or pool.add(name)
            entity.domain = entity.domain or home
            return entity

        for c in f.claims:
            if c.verdict == "unsupported":
                counts[w("核验不通过")] += 1
                continue
            if c.type is None and (_FILE.search(c.source) or _FILE.search(c.target)):
                counts[w("两端是文件名的关系")] += 1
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
            described = col.description + (w("（含义不确定）") if col.uncertain else "")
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
            text = w("{0}（{1}）", formula.text, formula.cell) if formula.cell else formula.text
            entity.notes.append(
                Claim(
                    source=entity.name,
                    type="metric",
                    text=w("{0}：{1}", formula.metric, text),
                    evidence=proof,
                )
            )
        for caveat in m.caveats:
            entity.notes.append(
                Claim(source=entity.name, type="caveat", text=caveat.text, evidence=proof)
            )
        for j in m.joins:
            if not j.target_entity.strip():
                continue
            target = pool.add(j.target_entity)
            target.domain = target.domain or home
            if target is entity:
                continue
            join = f"{t.table}.{j.column} = {j.target_table}.{j.target_column}"
            claim = Claim(
                source=entity.name,
                target=target.name,
                name=j.relation[:80] or w("关联"),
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
    facts = [w("{0}（{1}，{2}）", e.name, e.kind, e.domain or w("未归类"))]
    if e.aliases:
        facts.append(w("又称 {0}", w("、").join(list(e.aliases.values())[:5])))
    if e.summary:
        facts.append(w("定义：{0}", clip(e.summary, 120)))
    if e.attributes:
        facts.append(w("属性：") + w("、").join(a.name for a in list(e.attributes.values())[:8]))
    facts += [w("条目：{0}", clip(n.text, 70)) for n in e.notes[:3]]
    return w("；").join(facts)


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
    work.say(
        w("实体合并：{0} 个名称，{1} 对候选，{2} 对要判断", len(entities), len(pairs), len(todo))
    )

    async def one(batch: list[tuple[int, int]]) -> None:
        names = {f"g{n}": p for n, p in enumerate(batch, 1)}
        body = "\n\n".join(
            w("### {0}\n甲：{1}\n乙：{2}", n, _profile(entities[a]), _profile(entities[b]))
            for n, (a, b) in names.items()
        )
        answer = await work.llm.run("merge", {w("候选"): body}, MergeDecisions)
        for d in answer.results:
            if d.group in names:
                work.keep(keys[names[d.group]], "merge", d)

    batches = [todo[i : i + PAIRS_PER_CALL] for i in range(0, len(todo), PAIRS_PER_CALL)]
    await work.each(w("实体合并"), batches, one)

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
        counts[w("合并判断 {0}", decision.decision)] += 1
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
                counts[w("合并掉的名称")] += 1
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
    unrelated = own_matters(work, merged.origins, alike=True)

    def separate(a: Claim, b: Claim) -> bool:
        """Whether two statements come from files that each speak for themselves."""
        left, right = _sources(work, a), _sources(work, b)
        return not left & right and all(unrelated(x, y) for x in left for y in right)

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
                    score = similarity(f"{a.text} {a.condition}", f"{b.text} {b.condition}")
                    if score >= CLOSE_NOTE and not separate(a, b):
                        links.append((i, j))
                        best = max(best, score)
            for members in connected(len(notes), links):
                for part in _parts(members, links):
                    clusters.append((best, owner, [notes[i] for i in part]))
    clusters.sort(key=lambda c: -c[0])
    most = work.config.limits.conflicts
    if len(clusters) > most:
        work.uncompared += len(clusters) - most
        work.problem(w("冲突判断"), w("{0} 组相近说法没有比较", len(clusters) - most))
    clusters = clusters[:most]
    work.say(w("冲突判断：{0} 组相近说法", len(clusters)))

    def line(name: str, c: Claim) -> str:
        where = []
        for uid in sorted(_sources(work, c)):
            card = cards.get(uid)
            tag = f"{card.doc_type}/{card.authority}" if card else ""
            for g in work.groups:
                if g.kind == "versions" and uid in g.members:
                    tag += w("，有多个版本") + (w("，这是现行版") if g.current == uid else "")
            where.append(w("{0}（{1}）", work.docs[uid].path, tag))
        quotes = w("；").join(clip(r.quote, 160) for r in c.evidence[:3])
        return w(
            "[{0}] {1}\n来源：{2}\n引句：{3}", name, c.sentence(), w("；").join(where[:3]), quotes
        )

    def material(notes: list[Claim]) -> tuple[dict[str, Claim], str, str]:
        names = {f"c{n}": c for n, c in enumerate(notes, 1)}
        body = "\n\n".join(line(n, c) for n, c in names.items())
        return names, body, work.key("conflict", Conflict, [body])

    new = [c for c in clusters if work.recall(material(c[2])[2], Conflict) is None]
    if not work.affordable(w("冲突判断"), len(new)):
        unpaid = {id(c) for c in new}
        clusters = [c for c in clusters if id(c) not in unpaid]

    async def one(cluster: tuple[float, Entity | Relation, list[Claim]]) -> None:
        _, owner, notes = cluster
        names, body, key = material(notes)
        if isinstance(owner, Entity):
            title = w("{0}：{1}", owner.name, clip(owner.summary, 120))
        else:
            title = f"{owner.source.name} —{owner.claim.name}→ {owner.target.name}"
        answer = work.recall(key, Conflict)
        if answer is None:
            sections = {w("对象"): title, w("各条说法"): body, w("补充材料"): ""}
            answer = await work.llm.run("conflict", sections, Conflict)
            uid = next(iter(sorted(set().union(*(_sources(work, c) for c in notes)))), "")
            if answer.needs and uid:
                extra = []
                for need in answer.needs:
                    segs, facts = lookup.fulfil(need, uid, {})
                    extra += [facts] if facts else []
                    extra += [lookup.line(s, 800) for s in segs[:2]]
                if extra:
                    sections[w("补充材料")] = "\n\n".join(extra)
                    answer = await work.llm.run("conflict", sections, Conflict)
            work.keep(key, "conflict", answer)
        _apply(work, owner, names, answer, merged)

    await work.each(w("冲突判断"), clusters, one)


def _apply(
    work: Work, owner: Entity | Relation, names: dict[str, Claim], answer: Conflict, merged: Merged
) -> None:
    merged.counts[w("相近说法 {0}", answer.cause)] += 1
    title = owner.name if isinstance(owner, Entity) else owner.claim.name
    cited = {name: _titles(work, c, merged.origins) for name, c in names.items()}
    if answer.cause == "version" and answer.current in names:
        for name, c in names.items():
            if name != answer.current and c in owner.notes:
                owner.notes.remove(c)
                merged.superseded.append(
                    w("{0}：{1}（{2}）", title, clip(c.text, 100), clip(answer.reason, 80))
                )
    elif answer.cause == "scope":
        for s in answer.conditions:
            claim = names.get(s.id)
            condition = _condition(s.condition)
            if claim is None or claim.condition or not condition:
                continue
            texts = [work.segs[r.segment].piece.text for r in claim.evidence]
            paths = [work.segs[r.segment].path for r in claim.evidence]
            if not missing_numbers(condition, [*texts, *paths]):
                claim.condition = condition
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
    elif answer.cause in {"conflict", "unclear"}:
        # Statements with the same numbers are on one side, unless all have the same.
        sides: dict[frozenset[float], list[Claim]] = defaultdict(list)
        for c in names.values():
            sides[frozenset(values(c))].append(c)
        parts = list(sides.values()) if len(sides) > 1 else [[c] for c in names.values()]
        text = answer.caveat.strip() or answer.reason.strip()
        if answer.cause == "unclear":
            merged.disputes.append(Disagreement(title, "unclear", text, parts, cited=cited))
            return
        found = Disagreement(title, "conflict", text, parts, cited=cited)
        merged.disputes.append(found)
        if answer.caveat.strip():
            proof = [r for c in names.values() for r in c.evidence[:1]]
            caveat = Claim(source=title, type="caveat", text=answer.caveat, evidence=proof)
            found.caveats.append(caveat)
            owner.notes.append(caveat)


def _titles(work: Work, claim: Claim, origins: dict[str, Origin]) -> str:
    """Return the titles of the files a statement comes from."""
    segs = [work.segs[r.segment] for r in claim.evidence if r.segment in work.segs]
    names = {
        (origins[s.uid].title.strip("《》") if s.uid in origins else "")
        or s.path.rsplit("/", 1)[-1]
        for s in segs
    }
    return w("、").join(w("《{0}》", x) for x in sorted(names)[:2])


#: The model sometimes cites a statement by its number, or a file by its role and rank.
_NUMBER = re.compile(r"(?<![A-Za-z0-9])c\d+(?![A-Za-z0-9])")
_RANK = re.compile(r"\s*[（(]?\b[a-z]+/(?:official|unknown|draft|personal)\b[）)]?")


_NAMED = re.compile(r"\.(?:xlsx?|docx?|pdf|txt|csv|pptx?|md|json|ya?ml|py|html?|eml)\b", re.I)
_ASIDE = re.compile(r"\s*[（(][^（）()]*[）)]")


def _condition(text: str) -> str:
    """Return when a statement holds, or nothing if the text only says where it stands."""
    text = _RANK.sub("", text)
    text = _ASIDE.sub(lambda x: "" if _NAMED.search(x[0]) else x[0], text).strip()
    return "" if _NAMED.search(text) else text


def _readable(text: str, cited: dict[str, str]) -> str:
    """Name files instead of the numbers and labels that only the prompt explains."""
    return _NUMBER.sub(lambda x: cited.get(x[0], x[0]) or x[0], _RANK.sub("", text))


def _parts(members: list[int], links: list[tuple[int, int]]) -> list[list[int]]:
    """Cut a large group of similar statements so that each one meets those closest to it."""
    if len(members) <= PER_CONFLICT:
        return [members]
    near: dict[int, list[int]] = defaultdict(list)
    for a, b in links:
        near[a].append(b)
        near[b].append(a)
    out: list[list[int]] = []
    seen: set[int] = set()
    for i in sorted(members, key=lambda i: (-len(near[i]), i)):
        if i not in seen:
            fresh = [j for j in near[i] if j not in seen]
            for at in range(0, max(1, len(fresh)), PER_CONFLICT - 1):
                part = [i, *(fresh or near[i])[at : at + PER_CONFLICT - 1]]
                out.append(sorted(part))
                seen.update(part)
    return out


def gather(merged: Merged) -> None:
    """Put the contradictions into the words readers see, each of them once."""
    still: list[Disagreement] = []
    # What has more sides comes first, so that a part of it is not listed again.
    for d in sorted(merged.disputes, key=lambda d: (d.kind != "conflict", -len(d.claims()))):
        d.text = _readable(d.text, d.cited)
        for c in d.caveats:
            c.text = _readable(c.text, d.cited)
        whole = next((other for other in still if _within(d, other)), None)
        if whole is None:
            still.append(d)
        else:
            whole.caveats += d.caveats
    merged.disputes = still


def settle(merged: Merged, owners: Sequence[Entity | Relation], corrections: Corrections) -> None:
    """Apply what a person decided, and keep the contradictions that are still open.

    This comes after all comparisons: a decision then changes none of their material, and
    a build that only applies decisions asks the model nothing.
    """
    present = {normalize(c.text) for o in owners for c in o.notes}
    declined: set[str] = set()
    for hold, rest in corrections.prefer:
        # When the chosen statement is no longer in the files, the others count again.
        if any(normalize(t) in present for t in hold):
            declined |= {normalize(t) for t in rest} - {normalize(t) for t in hold}
    for o in owners:
        merged.declined += [
            w("{0}：{1}", o.name if isinstance(o, Entity) else o.claim.name, clip(c.text, 100))
            for c in o.notes
            if normalize(c.text) in declined
        ]
        o.notes = [c for c in o.notes if normalize(c.text) not in declined]
    alive = {id(c) for o in owners for c in o.notes}
    agreed = [{normalize(t) for t in texts} for texts in corrections.both]
    still: list[Disagreement] = []
    solved: set[int] = set()
    for d in merged.disputes:
        d.sides = [kept for side in d.sides if (kept := [c for c in side if id(c) in alive])]
        said = {normalize(c.text) for c in d.claims()}
        if d.dropped or len(d.sides) < 2 or len(said) < 2 or any(said <= texts for texts in agreed):
            solved |= {id(c) for c in d.caveats}
        else:
            still.append(d)
    for o in owners:
        o.notes = [c for c in o.notes if id(c) not in solved]
    for d in still:
        if d.kind == "conflict":
            for c in d.claims():
                c.verdict = "disputed"
    # The report names what is left after the review.
    merged.conflicts = [w("{0}：{1}", d.topic, d.text) for d in still if d.kind == "conflict"]
    merged.disputes = still


def _within(part: Disagreement, whole: Disagreement) -> bool:
    """Whether one contradiction sets the same statements against each other as another."""
    side = {id(c): n for n, claims in enumerate(whole.sides) for c in claims}
    places = [{side.get(id(c), -1) for c in claims} for claims in part.sides]
    return all(-1 not in p for p in places) and len(set.union(*places)) > 1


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
            claim = Claim(source=a.name, target=b.name, name=w("是一种"), category="subtype_of")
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
    counts[w("相连节点上的重复条目")] += drop_repeats(merged)
    owners: list[Entity | Relation] = [*merged.entities, *merged.relations]
    work.uncompared = 0
    await settle_conflicts(work, lookup, cards, owners, merged)
    placed = [(e, c) for e in merged.entities for c in e.notes]
    placed += [(r.source, c) for r in merged.relations for c in r.notes]
    for x in await compare_documents(work, placed, origins):
        for place, caveat in x.caveats:
            assert isinstance(place, Entity)
            place.notes.insert(0, caveat)
        text = x.caveats[0][1].text
        if text not in merged.differences:
            merged.differences.append(text)
            conflict = x.relation == "conflict"
            counts[
                w("文件间不一致") + (w("（矛盾）") if conflict else w("（范围不同或不明）"))
            ] += 1
        if x.relation != "scope":
            remarks = [c for _, c in x.caveats]
            merged.disputes.append(
                Disagreement(x.topic, x.relation, text, [x.left, x.right], remarks)
            )
    # Last, so that comparisons above see every source that makes a statement.
    counts[w("意思重复、已并掉的条目")] += await tidy(
        work,
        [
            *((e.name, e) for e in merged.entities),
            *((f"{r.source.name} {r.claim.name} {r.target.name}", r) for r in merged.relations),
        ],
        {id(c) for d in merged.disputes for c in d.claims()},
    )
    gather(merged)
    await review(work, lookup, owners, merged)
    gone = {normalize(d) for d in corrections.drop}
    merged.entities = [e for e in merged.entities if normalize(e.name) not in gone]
    wrong = {normalize(t) for t in corrections.wrong}
    for holder in owners:
        holder.notes = [c for c in holder.notes if normalize(c.text) not in wrong]
    settle(merged, [*merged.entities, *merged.relations], corrections)
    merged.uncompared = work.uncompared
    counts[w("复核后排除的冲突")] = len(merged.cleared)
    counts[w("等人裁定的冲突")] = len(merged.disputes)
    alive = {id(e) for e in merged.entities}
    merged.relations = [
        r for r in merged.relations if id(r.source) in alive and id(r.target) in alive
    ]
    return merged
