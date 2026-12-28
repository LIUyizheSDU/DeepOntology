"""Step 8: extract knowledge from passages (P6), check it, verify it (P8)."""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ..i18n import w
from ..model import EdgeCategory, NoteType, normalize
from ..text import clip, estimate_tokens
from .guidance import Wishes, repeats_the_user
from .inventory import kind_of
from .lookup import Lookup
from .quotes import missing_numbers, place_quote, uncited, widen
from .schemas import (
    Card,
    Extraction,
    NewEdge,
    NewNode,
    NewNote,
    Quote,
    Skeleton,
    Verdict,
    Verdicts,
)
from .select import AUDIT, KEYWORD, Batch
from .work import Seg, Work

ROUNDS = 1
KNOWN = 40
EXTRA_TOKENS = 3000
VERIFY_ITEMS = 10
#: Stop reading keyword passages of a domain below this yield per batch.
MIN_YIELD = 1.0

State = Literal["", "verified", "partial", "unsupported", "disputed"]


class Ref(BaseModel):
    """A checked quotation from one segment."""

    model_config = ConfigDict(extra="forbid")

    segment: str
    role: str = "mentions"
    quote: str = ""


class Claim(BaseModel):
    """An extracted relation or note that can be true or false."""

    model_config = ConfigDict(extra="forbid")

    source: str
    target: str = ""
    name: str = ""
    inverse_name: str = ""
    category: EdgeCategory = "other"
    cardinality: Literal["1:1", "1:N", "N:1", "N:M", ""] = ""
    type: NoteType | None = None
    text: str = ""
    condition: str = ""
    value: str = ""
    unit: str = ""
    exceptions: list[str] = []
    evidence: list[Ref] = []
    #: Set by the program: every number of the claim occurs in its quotes.
    numbers_ok: bool = True
    verdict: State = ""
    join: str = ""

    def sentence(self) -> str:
        """Return the claim as text for verification."""
        relation = f"{self.source} —{self.name}→ {self.target}" if self.target else self.source
        if self.type is None:
            return w("关系：{0}", relation) + (
                w("（{0}）", self.cardinality) if self.cardinality else ""
            )
        parts = [w("关于「{0}」：{1}", relation, self.text)]
        if self.condition:
            parts.append(w("条件：{0}", self.condition))
        if self.value:
            parts.append(w("数值：{0}{1}", self.value, self.unit))
        if self.exceptions:
            parts.append(w("例外：{0}", w("；").join(self.exceptions)))
        return w("｜").join(parts)


class Found(BaseModel):
    """What one batch or table gave, after the program's checks."""

    model_config = ConfigDict(extra="forbid")

    uid: str
    tier: int = 0
    tokens: int = 0
    nodes: list[NewNode] = []
    claims: list[Claim] = []
    #: Claims whose quotes are not in the source.
    made_up: list[str] = []
    #: Claims that only repeat what the user said about the file.
    repeated: list[str] = []
    #: Requests the program could not answer.
    unanswered: list[str] = []


def known_entities(skeleton: Skeleton, card: Card | None, text: str) -> str:
    """List the domains and the entities that matter for a passage."""
    flat = normalize(text)
    mine = {normalize(e.name) for e in card.entities} if card else set()
    scored = []
    for n, e in enumerate(skeleton.entities):
        labels = [normalize(x) for x in [e.name, *e.aliases] if len(x) >= 2]
        hits = sum(flat.count(x) for x in labels)
        if hits or mine & set(labels):
            scored.append((-hits - 5 * bool(mine & set(labels)), n, e))
    lines = [w("业务域：") + w("、").join(d.name for d in skeleton.domains)]
    for _, _, e in sorted(scored, key=lambda x: x[:2])[:KNOWN]:
        also = w("，又称 {0}", w("、").join(e.aliases[:4])) if e.aliases else ""
        lines.append(
            w("- {0}（{1}，{2}{3}）：{4}", e.name, e.kind, e.domain, also, clip(e.definition, 70))
        )
    terms = [t for t in skeleton.ambiguous_terms if normalize(t.term) in flat]
    lines += [w("注意：「{0}」有不同含义：{1}", t.term, w("；").join(t.meanings)) for t in terms]
    return "\n".join(lines)


def _file_info(work: Work, uid: str, card: Card | None) -> str:
    doc = work.docs[uid]
    lines = [w("路径：{0}", doc.path)]
    if card:
        lines.append(
            w("用途：{0}｜类型：{1}｜效力：{2}", card.purpose, card.doc_type, card.authority)
        )
    for g in work.groups:
        if uid in g.members and g.kind == "series":
            lines.append(w("这是 {0} 份成套文件之一。请写适用于全套的结论", len(g.members)))
        if uid in g.members and g.kind == "versions" and not g.current:
            lines.append(w("这份文件有多个版本，现行版未确认"))
    return "\n".join(lines)


def _context(work: Work, batch: Batch, card: Card | None) -> str:
    row = work.of_doc[batch.uid]
    inside = {s.id for s in batch.segs}
    lines = [w("章节：") + w("；").join(dict.fromkeys(clip(s.label, 80) for s in batch.segs[:8]))]
    first = batch.segs[0].index
    if first and row[first - 1].id not in inside:
        lines.append(w("前文末尾：{0}", row[first - 1].piece.text[-200:]))
    terms = [s.segment for s in card.signals if s.kind == "definition"] if card else []
    for ident in [t for t in terms if t not in inside and t in work.segs][:2]:
        lines.append(w("本文件的定义：{0}", clip(work.segs[ident].piece.text, 400)))
    return "\n".join(lines)


def _refs(quotes: list[Quote], names: dict[str, Seg]) -> list[Ref]:
    out: list[Ref] = []
    for q in quotes:
        first = names.get(q.segment.strip())
        for ident, text in place_quote(q.quote, list(names.values()), first.id if first else ""):
            if all((r.segment, r.quote) != (ident, text) for r in out):
                out.append(Ref(segment=ident, role=q.role, quote=text))
    return out


def _check_numbers(claim: Claim, segments: dict[str, Seg]) -> None:
    """Every number of a claim must be quoted; add the line that holds it if needed."""
    parts = [claim.text, claim.condition, claim.value, *claim.exceptions]
    stated = "\n".join(p for p in parts if p)

    def sources() -> list[str]:
        used = [segments[r.segment] for r in claim.evidence if r.segment in segments]
        return [r.quote for r in claim.evidence] + [f"{s.path} {s.label}" for s in used]

    missing = missing_numbers(stated, sources())
    if missing:
        for ref in list(claim.evidence):
            line = widen(missing, segments[ref.segment]) if ref.segment in segments else ""
            if line:
                claim.evidence.append(Ref(segment=ref.segment, role=ref.role, quote=line))
                break
        missing = missing_numbers(stated, sources())
    claim.numbers_ok = not missing


def _owner(note: NewNote) -> tuple[str, str, str]:
    if len(note.owner.edge) == 3:
        source, name, target = note.owner.edge
        return source.strip(), name.strip(), target.strip()
    return note.owner.node.strip(), "", ""


def _collect(answer: Extraction, names: dict[str, Seg], found: Found, told: str = "") -> None:
    """Move an answer into *found*, keeping only claims with real quotes."""
    segments = {s.id: s for s in names.values()}
    for node in answer.nodes:
        refs = _refs(node.evidence, names)
        quotes = [Quote(segment=r.segment, role=r.role, quote=r.quote) for r in refs]  # type: ignore[arg-type]
        found.nodes.append(node.model_copy(update={"evidence": quotes}))
    drafts: list[tuple[Claim, list[Quote]]] = []
    for e in answer.edges:
        drafts.append((_edge_claim(e), e.evidence))
    for n in answer.notes:
        source, name, target = _owner(n)
        claim = Claim(
            source=source,
            name=name,
            target=target,
            type=n.type,
            text=n.text.strip(),
            condition=n.condition,
            value=n.value,
            unit=n.unit,
            exceptions=n.exceptions,
        )
        drafts.append((claim, n.evidence))
    for claim, quotes in drafts:
        if not claim.source or (claim.type is None and not (claim.target and claim.name)):
            continue
        if claim.type is not None and not claim.text:
            continue
        claim.evidence = _refs(quotes, names)
        if not claim.evidence:
            found.made_up.append(clip(claim.sentence(), 160))
            continue
        if claim.type and repeats_the_user(claim.text, [r.quote for r in claim.evidence], told):
            found.repeated.append(clip(claim.sentence(), 160))
            continue
        _check_numbers(claim, segments)
        found.claims.append(claim)


def _edge_claim(e: NewEdge) -> Claim:
    return Claim(
        source=e.source.strip(),
        target=e.target.strip(),
        name=e.name.strip()[:80],
        inverse_name=e.inverse_name,
        category=e.category,
        cardinality=e.cardinality,
    )


class Extractor:
    """Run batches with program-side lookups between the rounds."""

    def __init__(
        self,
        work: Work,
        lookup: Lookup,
        skeleton: Skeleton,
        cards: dict[str, Card],
        wishes: Wishes | None = None,
    ) -> None:
        self.work = work
        self.lookup = lookup
        self.skeleton = skeleton
        self.cards = cards
        self.wishes = wishes or Wishes(work.config)

    def told(self, batch: Batch) -> str:
        """Return the wishes that concern a batch."""
        note = self.work.docs[batch.uid].treatment.note
        text = "\n".join(s.piece.text for s in batch.segs)
        return self.wishes.of([s.id for s in batch.segs], text, note)

    def key(self, batch: Batch) -> str:
        """Identify a batch by its file, its text and the wishes about it."""
        parts = [batch.uid, *(s.piece.text for s in batch.segs)]
        told = self.told(batch)
        parts += [told] if told else []
        return self.work.key("extract", Extraction, parts)

    def done(self, batch: Batch) -> bool:
        """Whether an earlier build already extracted this batch."""
        return self.work.recall(self.key(batch), Found) is not None

    async def batch(self, batch: Batch) -> Found:
        """Extract one batch; the stored result does not depend on the skeleton."""
        work = self.work
        key = self.key(batch)
        known = work.recall(key, Found)
        if known is not None:
            return known.model_copy(update={"tier": batch.tier})
        card = self.cards.get(batch.uid)
        names = {f"S{n}": s for n, s in enumerate(batch.segs, 1)}
        text = "\n".join(s.piece.text for s in batch.segs)
        passages = "\n\n".join(f"[{n}] {s.label}\n{s.piece.text}" for n, s in names.items())
        extra: list[str] = []
        for seg in self.lookup.references(batch.segs):
            name = f"R{len(names) + 1}"
            names[name] = seg
            extra.append(f"[{name}] {self.lookup.line(seg)}")
        sections = {
            w("文件信息"): _file_info(work, batch.uid, card),
            w("已知实体"): known_entities(self.skeleton, card, text),
            w("上下文"): _context(work, batch, card),
            w("待抽取段落"): passages,
            w("补充材料"): "\n\n".join(extra),
        }
        found = Found(uid=batch.uid, tier=batch.tier, tokens=batch.tokens)
        told_by_user = self.told(batch)
        for turn in range(ROUNDS + 1):
            answer = await work.llm.run("extract", sections, Extraction, wishes=told_by_user)
            _collect(answer, names, found, told_by_user)
            left = [] if turn == ROUNDS else self.uncited(batch, card, found)
            if turn == ROUNDS or not (answer.needs or left):
                found.unanswered += [clip(n.query, 100) for n in answer.needs]
                break
            fresh: list[str] = []
            for need in answer.needs:
                skip = {s.id for s in names.values()}
                segs, facts = self.lookup.fulfil(need, batch.uid, names, skip)
                segs = [s for s in segs if s.id not in skip]
                if not segs and not facts:
                    found.unanswered.append(clip(need.query, 100))
                    continue
                if facts:
                    fresh.append(w("查询“{0}”：\n{1}", need.query, facts))
                for seg in segs:
                    name = f"R{len(names) + 1}"
                    names[name] = seg
                    fresh.append(f"[{name}] {self.lookup.line(seg)}")
            if not fresh and not left:
                break
            done = "\n".join(f"- {c.sentence()}" for c in found.claims) or w("（无）")
            asked = "\n".join(w("- {0}（{1}）", n.query, n.reason) for n in answer.needs)
            body = "\n\n".join(fresh)
            while estimate_tokens(body) > EXTRA_TOKENS and len(fresh) > 1:
                fresh.pop()
                body = "\n\n".join(fresh)
            told = ["\n\n".join(extra)] if extra else []
            told.append(w("你上一轮已经输出：\n{0}", done))
            if fresh:
                told.append(w("你请求了：\n{0}\n\n查到：\n{1}", asked, body))
            if left:
                lines = "\n".join(f"- {s}" for s in left)
                told.append(
                    w(
                        "待抽取段落中，以下句子或表格行还没有写进结论（包括其中的数字），请逐条检查："
                        "\n{0}",
                        lines,
                    )
                )
            sections = {**sections, w("补充材料"): "\n\n".join(told)}
        work.keep(key, "extract", found)
        return found

    @staticmethod
    def uncited(batch: Batch, card: Card | None, found: Found) -> list[str]:
        """List rule-like sentences of a batch that gave nothing so far."""
        official = card is not None and card.doc_type == "policy"
        texts = [s.piece.text for s in batch.segs if official or s.piece.kind != "table"]
        if not texts or kind_of(batch.segs[0].path) == "code":
            return []
        quotes = [r.quote for c in found.claims for r in c.evidence]
        claims = [" ".join([c.sentence(), *c.exceptions]) for c in found.claims]
        return uncited("\n".join(texts), quotes, claims, strict=official)

    async def run(self, batches: list[Batch], step: str = "") -> list[Found]:
        """Extract batches; keyword passages stop where they give nothing new."""
        step = step or w("深抽取")
        first = [b for b in batches if b.tier != KEYWORD]
        later: dict[str, list[Batch]] = defaultdict(list)
        for b in batches:
            if b.tier == KEYWORD:
                later[b.domain].append(b)
        found = [f for f in await self.work.each(step, first, self.batch) if f is not None]
        size = 12
        while later:
            wave = [b for rest in later.values() for b in rest[:size]]
            answers = await self.work.each(w("{0}（关键词段落）", step), wave, self.batch)
            gained: dict[str, list[int]] = defaultdict(list)
            for b, f in zip(wave, answers, strict=True):
                if f is not None:
                    found.append(f)
                    gained[b.domain].append(len(f.claims))
            for domain in list(later):
                rest = later[domain][size:]
                counts = gained[domain]
                if rest and counts and sum(counts) / len(counts) < MIN_YIELD:
                    name = domain or w("（未归类）")
                    self.work.problem(
                        w("深抽取"), w("{0}：收获很少，其余 {1} 批没有读", name, len(rest))
                    )
                    rest = []
                if rest:
                    later[domain] = rest
                else:
                    del later[domain]
        return found


# Verification


def _item(ident: str, claim: Claim, work: Work, wide: bool) -> str:
    lines = [w("编号 {0}", ident), w("结论：{0}", claim.sentence())]
    for ref in claim.evidence[:4]:
        seg = work.segs.get(ref.segment)
        lines.append(w("引句：{0}", ref.quote))
        if seg is None:
            continue
        text = seg.piece.text
        around = 1500 if wide else 300
        at = max(0, text.find(ref.quote))
        shown = text[max(0, at - around) : at + len(ref.quote) + around]
        lines.append(w("所在段落（{0}，{1}）：{2}", seg.path, clip(seg.label, 60), shown))
    return "\n".join(lines)


async def verify(work: Work, found: list[Found]) -> dict[str, int]:
    """Judge every claim against its quotes; doubtful ones get a second look."""
    claims = [c for f in found for c in f.claims if c.evidence]
    work.say(w("核验：{0} 条结论", len(claims)))
    await _judge(work, claims, wide=False)
    again: list[Claim] = []
    for c in claims:
        if c.verdict in {"partial", "unsupported"}:
            again.append(c)
    if again:
        await _judge(work, again, wide=True)
    counts: dict[str, int] = defaultdict(int)
    for c in claims:
        counts[c.verdict or w("未核验")] += 1
        counts[w("数字不在引句中")] += not c.numbers_ok
    return dict(counts)


def _reword(claim: Claim, wording: str) -> None:
    """Replace a claim by the wording of the check, which may repeat the labels of `sentence`."""
    claim.condition = claim.value = claim.unit = ""
    claim.exceptions = []
    text, *parts = wording.split(w("｜").strip())
    about = w("关于「{0}」：{1}", claim.source, "")
    claim.text = text.strip().removeprefix(about.strip()).strip()
    for part in map(str.strip, parts):
        if part.startswith(label := w("条件：{0}", "").strip()):
            claim.condition = part.removeprefix(label).strip()
        elif part.startswith(label := w("数值：{0}{1}", "", "").strip()):
            claim.value = part.removeprefix(label).strip()
        elif part.startswith(label := w("例外：{0}", "").strip()):
            said = part.removeprefix(label).split(w("；").strip())
            claim.exceptions = [x.strip() for x in said if x.strip()]
        else:
            claim.text += w("｜") + part


async def _judge(work: Work, claims: list[Claim], *, wide: bool) -> None:
    keyed: list[tuple[str, Claim]] = []
    todo: list[tuple[str, Claim]] = []
    for c in claims:
        key = work.key("verify", Verdicts, [_item("", c, work, wide)])
        keyed.append((key, c))
        if work.recall(key, Verdict) is None:
            todo.append((key, c))

    async def one(batch: list[tuple[str, Claim]]) -> None:
        names = {f"c{n}": pair for n, pair in enumerate(batch, 1)}
        body = "\n\n".join(_item(n, c, work, wide) for n, (_, c) in names.items())
        answer = await work.llm.run("verify", {w("待核验"): body}, Verdicts)
        for v in answer.results:
            if v.id in names:
                work.keep(names[v.id][0], "verify", v)

    parts = [todo[i : i + VERIFY_ITEMS] for i in range(0, len(todo), VERIFY_ITEMS)]
    await work.each(w("复核") if wide else w("核验"), parts, one)
    for key, c in keyed:
        verdict = work.recall(key, Verdict)
        if verdict is None:
            continue
        c.verdict = "verified" if verdict.verdict == "supported" else verdict.verdict
        fix = verdict.suggested_text.strip()
        if not wide and c.verdict == "partial" and fix and c.type is not None:
            # The corrected wording replaces the claim and is judged once more.
            _reword(c, fix)
            _check_numbers(c, work.segs)


def audit_yield(found: list[Found]) -> dict[str, float]:
    """Compare what chosen and randomly sampled passages gave for their size."""

    def rate(items: list[Found]) -> float:
        good = sum(1 for f in items for c in f.claims if c.verdict == "verified" and c.type)
        return round(1000 * good / max(1, sum(f.tokens for f in items)), 2)

    sampled = [f for f in found if f.tier == AUDIT]
    chosen = [f for f in found if f.tier not in {AUDIT, 0}]
    return {
        "sampled_passages": len(sampled),
        "verified_notes_per_1000_tokens_sampled": rate(sampled),
        "verified_notes_per_1000_tokens_chosen": rate(chosen),
    }
