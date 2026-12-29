"""P13: go back to the files and check that a contradiction is one.

Whoever first compares two statements sees single sentences taken out of their files. Two
contracts with different partners, or the figures of two quarters, then look like a
contradiction. The reviewer reads the passages around them, may ask for more, and has to
quote what sets the two sides apart. Without that proof the contradiction stays.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from ..i18n import origin_text, w
from ..text import clip
from .alike import similarity
from .extract import Claim
from .lookup import Lookup
from .policies import applies
from .quotes import find_quote, missing_numbers, place_quote
from .schemas import Origin, Review, Reviewed, ReviewSide
from .work import Seg, Work

if TYPE_CHECKING:
    from .merge import Disagreement, Entity, Merged, Relation

#: Most rounds for one contradiction: the first look, and two with further material.
ROUNDS = 3
#: Tokens of one review, measured on 72 of them.
EFFORT = 5000
PASSAGE = 1200
OPENING = 400
#: Similar statements of other files shown for comparison.
OTHERS = 8
OTHER_ALIKE = 0.4


class _Case:
    """One contradiction with the passages its reviewer has seen."""

    def __init__(
        self, work: Work, d: Disagreement, others: Sequence[Claim], origins: dict[str, Origin]
    ) -> None:
        self.work = work
        self.names = {f"c{n}": c for n, c in enumerate(d.claims(), 1)}
        self.passages: dict[str, Seg] = {}
        self.origins = origins
        segs = [
            work.segs[r.segment]
            for c in self.names.values()
            for r in c.evidence[:3]
            if r.segment in work.segs
        ]
        self.files = list(dict.fromkeys(s.uid for s in segs))
        self.opening = {u: work.of_doc[u][0] for u in self.files if work.of_doc[u]}
        first = "\n\n".join(self._file(u) for u in self.files)
        self.sections = {
            w("事项"): d.topic,
            w("各条说法"): "\n".join(self._claim(n, c) for n, c in self.names.items()),
            w("涉及的文件"): first,
            w("相关原文"): self.show(segs, PASSAGE),
            w("其他文件的同类说法"): "\n".join(f"- {self._claim('', c)}" for c in others),
            w("补充材料"): "",
        }
        # What other files say is a hint: a change there does not repeat a review.
        fixed = [w("事项"), w("各条说法"), w("涉及的文件"), w("相关原文")]
        self.key = work.key("review", Review, [self.sections[n] for n in fixed])

    def _of(self, c: Claim) -> list[str]:
        """Return the files a statement comes from."""
        found = (self.work.segs[r.segment].uid for r in c.evidence if r.segment in self.work.segs)
        return list(dict.fromkeys(found))

    def _title(self, uid: str) -> str:
        origin = self.origins.get(uid)
        path = PurePosixPath(self.work.docs[uid].path)
        return (origin.title.strip("《》") if origin else "") or path.stem

    def named(self, text: str) -> str:
        """Name files instead of the numbers that only the reviewer was given."""

        def title(found: re.Match[str]) -> str:
            c = self.names.get(found[0])
            return w("《{0}》", self._title(self._of(c)[0])) if c and self._of(c) else found[0]

        return re.sub(r"(?<![A-Za-z0-9])c\d+(?![A-Za-z0-9])", title, text)

    def _claim(self, name: str, c: Claim) -> str:
        where = w("、").join(w("《{0}》", self._title(u)) for u in self._of(c)[:3])
        return (f"[{name}] " if name else "") + w("{0}（出自{1}）", clip(c.sentence(), 400), where)

    def _file(self, uid: str) -> str:
        text = [
            w("《{0}》，路径：{1}", self._title(uid), self.work.docs[uid].path),
            origin_text(applies(self.origins.get(uid))),
        ]
        if uid in self.opening:
            text.append(w("开头：{0}", clip(self.opening[uid].text, OPENING)))
        return "\n".join(x for x in text if x)

    def show(self, segs: Sequence[Seg], limit: int) -> str:
        """Render passages with a name each and remember them; skip those already shown."""
        out = []
        seen = {s.id for s in self.passages.values()}
        for seg in segs:
            if seg.id not in seen:
                name = f"s{len(self.passages) + 1}"
                self.passages[name] = seg
                seen.add(seg.id)
                out.append(f"[{name}] {Lookup.line(seg, limit)}")
        return "\n\n".join(out)

    def add(self, text: str) -> None:
        """Append to the further material."""
        name = w("补充材料")
        self.sections[name] = "\n\n".join(x for x in (self.sections[name], text) if x)

    def claims(self, side: ReviewSide) -> list[Claim]:
        """Return the statements of one side."""
        return [self.names[i] for i in dict.fromkeys(side.ids) if i in self.names]

    def proven(self, side: ReviewSide) -> bool:
        """Whether the quote stands in a file of this side and gives what is said about it."""
        files = {u for c in self.claims(side) for u in self._of(c)}
        near = [s for s in (*self.passages.values(), *self.opening.values()) if s.uid in files]
        labels = [x for u in files for x in (self._title(u), self.work.docs[u].path)]
        known = [s.text for s in near] + labels
        return bool(
            side.about.strip()
            and (place_quote(side.quote, near) or any(find_quote(side.quote, x) for x in labels))
            and not missing_numbers(side.about, known)
        )

    def problem(self, answer: Review) -> str:
        """Tell why an answer cannot be used, or return an empty string."""
        if answer.verdict not in {"apart", "same"}:
            return ""
        named = [i for s in answer.sides for i in s.ids]
        missing = [n for n in self.names if n not in named]
        if missing or (answer.verdict == "apart" and len(answer.sides) < 2):
            return w("sides 没有覆盖每条说法，或没有分成两组以上：{0}", w("、").join(missing))
        weak = [s for s in answer.sides if not self.proven(s)]
        if weak:
            quotes = w("；").join(clip(s.quote or s.about, 80) for s in weak)
            return w(
                "这些引句在对应文件的已给原文中找不到，或 about 里有原文没有的数字：{0}", quotes
            )
        return ""


async def review(
    work: Work,
    lookup: Lookup,
    owners: Sequence[Entity | Relation],
    merged: Merged,
) -> None:
    """Check every contradiction against the files; drop those that are none."""
    if not merged.disputes:
        return
    home = {id(c): o for o in owners for c in o.notes}
    cases: list[tuple[Disagreement, _Case]] = []
    for d in merged.disputes:
        own = {id(c) for c in d.claims()}
        near = [
            (max(similarity(c.text, x.text) for x in d.claims()), n, c)
            for n, c in enumerate(_around(d, home))
            if id(c) not in own and c.type != "caveat"
        ]
        near = sorted((x for x in near if x[0] >= OTHER_ALIKE), key=lambda x: (-x[0], x[1]))
        case = _Case(work, d, [c for *_, c in near[:OTHERS]], merged.origins)
        if case.files:
            cases.append((d, case))
    work.say(w("冲突复核：{0} 处", len(cases)))
    new = sum(work.recall(case.key, Reviewed) is None for _, case in cases)
    if not work.agreed(new * EFFORT):
        work.problem(w("冲突复核"), w("没有同意花费，{0} 处冲突没有复核", new))
        cases = [x for x in cases if work.recall(x[1].key, Reviewed) is not None]

    async def one(item: tuple[Disagreement, _Case]) -> None:
        d, case = item
        found = work.recall(case.key, Reviewed)
        if found is None:
            found = await _look(work, lookup, case)
            work.keep(case.key, "review", found)
        # Nothing is dropped on the word of the reviewer alone.
        if not found.flaw:
            _settle(d, case, found.answer, home, merged)

    await work.each(w("冲突复核"), cases, one)


def _around(d: Disagreement, home: dict[int, Entity | Relation]) -> list[Claim]:
    """Return what else is said about the things a contradiction is about."""
    places = list(dict.fromkeys(home[id(c)] for c in d.claims() if id(c) in home))
    return [c for o in places for c in o.notes]


async def _look(work: Work, lookup: Lookup, case: _Case) -> Reviewed:
    """Ask the reviewer, and hand over more material or name a flaw while rounds remain."""
    for left in reversed(range(ROUNDS)):
        answer = await work.llm.run("review", case.sections, Review)
        flaw = case.problem(answer)
        if not left or not (answer.needs or flaw):
            break
        more = []
        for need in answer.needs:
            uid = next((u for u in case.files if work.docs[u].path in need.query), case.files[0])
            seen = [s.id for s in case.passages.values()]
            segs, facts = lookup.fulfil(need, uid, case.passages, seen)
            text = "\n\n".join(x for x in (facts, case.show(segs[:3], PASSAGE)) if x)
            more.append(w("你要的“{0}”：\n{1}", clip(need.query, 80), text or w("没有找到")))
        if flaw:
            more.append(w("你上一次的回答不能用：{0}", flaw))
        if left == 1:
            more.append(w("不再提供材料，请给出结论。"))
        case.add("\n\n".join(more))
    return Reviewed(answer=answer, flaw=flaw)


def _settle(
    d: Disagreement,
    case: _Case,
    answer: Review,
    home: dict[int, Entity | Relation],
    merged: Merged,
) -> None:
    """Apply the answer to one contradiction."""
    said, reason = (case.named(x.strip()) for x in (answer.statement, answer.reason))
    texts = [s.text for s in (*case.passages.values(), *case.opening.values())]
    if missing_numbers(said, [*texts, *case.sections.values()]):
        said = ""
    sides = [found for s in answer.sides if (found := case.claims(s))]
    if answer.verdict in {"conflict", "unclear"}:
        d.kind = answer.verdict
        placed = [id(c) for side in sides for c in side]
        if answer.verdict == "conflict" and len(sides) > 1 and len(placed) == len(set(placed)):
            # Only the statements that contradict each other are left for a person to weigh.
            d.sides = sides
        if said:
            d.text = said
            for c in d.caveats:
                c.text = said
        return
    d.dropped = True
    merged.cleared.append(w("{0}：{1}", d.topic, clip(reason or said, 300)))
    old = {id(c) for c in d.caveats}
    if answer.verdict == "apart":
        for s in answer.sides:
            for c in case.claims(s):
                # The reader now sees what each statement is about.
                c.condition = c.condition or s.about.strip()
    places = list(dict.fromkeys(home[id(c)] for c in d.claims() if id(c) in home))
    for o in places:
        o.notes = [c for c in o.notes if id(c) not in old]
        if said and answer.verdict == "apart":
            proof = [r for c in d.claims() for r in c.evidence[:1]][:8]
            # One copy for each place, since every statement gets its own number later.
            o.notes.append(Claim(source=d.topic, type="caveat", text=said, evidence=proof))
