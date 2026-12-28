"""Step 7: choose the passages worth deep extraction, within a token budget.

Tier 1 is always read: official policies, processes and definitions. Tier 2
are passages a card pointed at. Tier 3 are passages with rule words. All other
text stays searchable but is not extracted, except a small random audit sample
that shows how much selection misses.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from ..i18n import w
from ..model import normalize
from ..text import sentences
from .cards import keyword_score, keywords
from .guidance import Wishes
from .inventory import kind_of
from .schemas import Card, Skeleton
from .work import Seg, Work

#: Small enough for an answer to finish before services cut it off.
BATCH_TOKENS = 2500
#: Share of the budget that is split evenly between domains before ranking.
FLOOR = 0.4
MIN_CHARS = 24
_DIGITS = re.compile(r"\d+")
MUST, POINTED, KEYWORD, AUDIT = 1, 2, 3, 9
MEMBER = "成套文件的其他成员"
SEARCH_ONLY = "按规则只供搜索"
#: Roles whose text is not even sampled.
UNREAD = {"内容相同的副本", "旧版本", SEARCH_ONLY}


@dataclass
class Batch:
    """Consecutive passages of one file that are extracted together."""

    uid: str
    segs: list[Seg]
    tier: int
    domain: str
    score: float = 0.0

    @property
    def tokens(self) -> int:
        """Return the size of the passages."""
        return sum(s.piece.tokens for s in self.segs)


@dataclass
class Plan:
    """What will be extracted, and why the rest is not."""

    batches: list[Batch] = field(default_factory=list)
    #: Chosen, but over budget.
    postponed: list[Batch] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)
    #: Why passages of a file are not read closely, in tokens by reason.
    reasons: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    #: Segments that were left out and may be audited or used to fill gaps.
    idle: list[Seg] = field(default_factory=list)

    def tokens(self, tier: int | None = None) -> int:
        """Return the size of all batches, or of one tier."""
        return sum(b.tokens for b in self.batches if tier in {None, b.tier})


def _rule_lines(text: str) -> set[str]:
    """Return the sentences with rule words, digits masked."""
    return {_DIGITS.sub("#", normalize(s)) for s in sentences(text) if keywords().search(s)}


def file_roles(work: Work) -> dict[str, str]:
    """Return why a file is not read in full, by uid.

    A rule can ask for any file, except for copies and superseded versions.
    """
    out: dict[str, str] = {}
    for g in work.groups:
        for uid in g.members:
            if not g.sure:
                continue
            if g.kind == "same_content" and uid != g.current:
                out[uid] = "内容相同的副本"
            elif g.kind == "versions" and g.current and uid != g.current:
                out[uid] = "旧版本"
            elif g.kind == "series" and g.uniform and uid not in g.representatives:
                out.setdefault(uid, MEMBER)
    for uid, doc in work.docs.items():
        if kind_of(doc.path) == "code":
            out.setdefault(uid, "代码")
        if doc.treatment.read == "full" and out.get(uid) in {MEMBER, "代码"}:
            del out[uid]
        elif doc.treatment.read == "search":
            out.setdefault(uid, SEARCH_ONLY)
    return out


def tier_of(seg: Seg, card: Card | None, pointed: set[str]) -> int:
    """Return the tier of one passage in a file that is read in full, 0 for none."""
    if card is None:
        return KEYWORD if keyword_score(seg.piece.text) >= 2 else 0
    if card.authority == "external":
        return 0
    if card.doc_type == "policy" and card.authority != "draft" and seg.piece.kind != "code":
        return MUST
    if seg.id in pointed:
        return POINTED
    needed = 1 if card.doc_type in {"policy", "template", "minutes"} else 2
    return KEYWORD if keyword_score(seg.piece.text) >= needed else 0


def _batches(segs: list[tuple[int, Seg]], domain: str) -> list[Batch]:
    out: list[Batch] = []
    for tier, seg in segs:
        last = out[-1] if out else None
        if last and last.tier == tier and last.tokens + seg.piece.tokens <= BATCH_TOKENS:
            last.segs.append(seg)
        else:
            out.append(Batch(seg.uid, [seg], tier, domain))
    return out


def _room(work: Work, uid: str, card: Card | None) -> int:
    """Return how much of one file may be read closely."""
    limits = work.config.limits
    if work.docs[uid].treatment.read == "full":
        return limits.extract_tokens
    if card is not None and card.doc_type in {"report", "other"}:
        return min(limits.report_tokens, limits.file_tokens)
    return limits.file_tokens


def plan(
    work: Work,
    cards: dict[str, Card],
    skeleton: Skeleton,
    of_file: dict[str, str],
    cited: dict[str, int],
    paid: Callable[[Batch], bool] = lambda _: False,
    wishes: Wishes | None = None,
) -> Plan:
    """Rank passages and fill the budget: a floor per domain, then the best.

    Batches that *paid* recognises were extracted by an earlier build. They cost
    nothing and stay, so that a new file never pushes known facts out of the graph.
    """
    focus = wishes.focus if wishes else {}
    result = Plan()
    roles = file_roles(work)
    known = {normalize(e.name) for e in skeleton.entities if len(e.name) >= 2}
    seen: set[str] = set()
    fixed_lines: dict[str, set[str]] = {}
    for g in work.groups:
        if g.kind == "series" and g.uniform and g.sure:
            lines: set[str] = set()
            for uid in g.representatives:
                for s in work.of_doc.get(uid, []):
                    lines |= _rule_lines(s.piece.text)
            fixed_lines.update(dict.fromkeys(g.members, lines))

    candidates: list[Batch] = []
    # Files read in full come first, so that copies of a passage are dropped elsewhere.
    for uid in sorted(work.docs, key=lambda u: (u in roles, work.docs[u].path)):
        role = roles.get(uid, "")
        card = cards.get(uid)
        pointed = {s.segment for s in card.signals} if card else set()
        full = work.docs[uid].treatment.read == "full"
        chosen: list[tuple[int, Seg]] = []
        wished: list[tuple[int, Seg]] = []
        for seg in work.of_doc[uid]:
            text = normalize(seg.piece.text)
            if len(text) < MIN_CHARS:
                result.skipped["过短"] += 1
                continue
            if text in seen:
                result.skipped["与其他段落相同"] += 1
                continue
            if role == MEMBER:
                # The template is known; only wording of its own is worth reading.
                own = _rule_lines(seg.piece.text) - fixed_lines.get(uid, set())
                tier = KEYWORD if own and seg.piece.kind != "table" else 0
            elif role:
                tier = 0
            elif full:
                tier = MUST
            elif seg.piece.kind == "table" and kind_of(seg.path) in {"table", "data"}:
                # The table step explains columns; here only written rules count.
                tier = POINTED if seg.id in pointed else 0
            else:
                tier = tier_of(seg, card, pointed)
            if not tier and seg.id in focus and role not in {*UNREAD, "代码"}:
                # In batches of its own, so that the other batches stay as they were.
                seen.add(text)
                wished.append((POINTED, seg))
                continue
            if not tier:
                external = card is not None and card.authority == "external"
                reason = role or ("外部资料" if external else "没有规则线索")
                result.skipped[reason] += 1
                result.reasons[uid][reason] += seg.piece.tokens
                if role not in UNREAD:
                    result.idle.append(seg)
                continue
            seen.add(text)
            chosen.append((tier, seg))
        home = of_file.get(uid, "")
        for batch in [*_batches(chosen, home), *_batches(wished, home)]:
            text = normalize(" ".join(s.piece.text for s in batch.segs))
            entities = sum(1 for name in known if name in text)
            density = sum(keyword_score(s.piece.text) for s in batch.segs) / len(batch.segs)
            batch.score = 2.0 * min(cited.get(uid, 0), 5) + min(entities, 10) * 0.3 + density
            batch.score += 10.0 * any(s.id in focus for s in batch.segs)
            candidates.append(batch)

    candidates.sort(key=lambda b: (b.tier, -b.score, work.docs[b.uid].path, b.segs[0].index))
    budget = work.config.limits.extract_tokens
    domains = {b.domain for b in candidates}
    share = budget * FLOOR / max(1, len(domains))
    spent: Counter[str] = Counter()
    taken: set[int] = set()
    total = 0
    for n, b in enumerate(candidates):
        if paid(b):
            taken.add(n)
            spent[b.domain] += b.tokens
            total += b.tokens
    of_uid: Counter[str] = Counter()
    for n in taken:
        of_uid[candidates[n].uid] += candidates[n].tokens
    most = budget * work.config.limits.file_share
    # First every domain gets its floor, then every file its share, then the rest.
    for floor, capped in ((True, True), (False, True), (False, False)):
        for n, b in enumerate(candidates):
            if n in taken or total + b.tokens > budget:
                continue
            if of_uid[b.uid] and of_uid[b.uid] + b.tokens > _room(work, b.uid, cards.get(b.uid)):
                continue
            if floor and spent[b.domain] + b.tokens > share:
                continue
            if capped and of_uid[b.uid] and of_uid[b.uid] + b.tokens > most:
                continue
            taken.add(n)
            spent[b.domain] += b.tokens
            of_uid[b.uid] += b.tokens
            total += b.tokens
    result.batches = [b for n, b in enumerate(candidates) if n in taken]
    result.postponed = [b for n, b in enumerate(candidates) if n not in taken]
    for b in result.postponed:
        result.reasons[b.uid]["超出预算或单个文件的上限"] += b.tokens
    result.batches += _audit(result.idle, of_file, budget * work.config.limits.audit_share)
    return result


def _audit(idle: list[Seg], of_file: dict[str, str], tokens: float) -> list[Batch]:
    """Sample left-out passages; the choice depends only on the passage IDs."""
    out: list[Batch] = []
    spent = 0
    limit = min(tokens, 0.05 * sum(s.piece.tokens for s in idle))
    for seg in sorted(idle, key=lambda s: hashlib.sha256(s.id.encode()).hexdigest()):
        if spent + seg.piece.tokens > limit:
            break
        spent += seg.piece.tokens
        out.append(Batch(seg.uid, [seg], AUDIT, of_file.get(seg.uid, "")))
    return out


def by_domain(batches: list[Batch]) -> dict[str, int]:
    """Return the tokens planned per domain."""
    out: dict[str, int] = defaultdict(int)
    for b in batches:
        out[b.domain or w("（未归类）")] += b.tokens
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))
