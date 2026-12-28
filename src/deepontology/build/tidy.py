"""P12: join notes of one node that say the same thing in different words.

Reports and manuals repeat each other, so a busy node collects the same rule
several times. The program finds notes that look alike, the model says which of
them add nothing, and the program refuses to drop a note whose numbers or
conditions the kept one lacks. The kept note takes over all evidence.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from typing import Protocol

from ..i18n import w
from ..text import clip
from .alike import add_evidence, bigrams, values
from .extract import Claim
from .grouping import connected
from .schemas import Tidy
from .work import Work

#: Share of the shorter note's character pairs that occur in the longer one.
ALIKE = 0.45
#: Share of a dropped note's character pairs that the kept one must contain.
COVERED = 0.6
#: Notes compared in one call; larger clusters are cut into parts.
PER_CALL = 30


class Holder(Protocol):
    """Anything with a name that has notes."""

    notes: list[Claim]


def look_alike(notes: Sequence[Claim]) -> list[list[Claim]]:
    """Group notes of one type family that may say the same."""
    texts = [bigrams(f"{n.text} {n.condition}") for n in notes]
    links = []
    for i, a in enumerate(texts):
        for j in range(i + 1, len(texts)):
            b = texts[j]
            if (notes[i].type == "caveat") != (notes[j].type == "caveat"):
                continue
            if len(a & b) >= ALIKE * max(1, min(len(a), len(b))):
                links.append((i, j))
    return [[notes[i] for i in members] for members in connected(len(notes), links)]


def covered(keep: Claim, drop: Claim) -> bool:
    """Whether the program lets *keep* stand for *drop*."""
    if not values(drop) <= values(keep):
        return False
    if drop.verdict == "verified" and keep.verdict != "verified":
        return False
    if len(drop.exceptions) > len(keep.exceptions):
        return False
    said = bigrams(" ".join([keep.text, keep.condition, *keep.exceptions]))
    words = bigrams(drop.text)
    if len(words & said) < COVERED * len(words):
        return False
    if drop.condition and not keep.condition and drop.condition not in keep.text:
        return False
    # What one contract says about its partner must not swallow a general statement.
    places = [{r.segment for r in c.evidence} for c in (keep, drop)]
    return bool(drop.condition) or not keep.condition or bool(places[0] & places[1])


def _ident(text: str) -> str:
    """Return the number of a note; models sometimes repeat its whole line."""
    found = re.match(r"\W*(t\d+)\b", text)
    return found.group(1) if found else text


async def tidy(
    work: Work, owners: Sequence[tuple[str, Holder]], apart: Collection[int] = ()
) -> int:
    """Join repeated notes on every owner; return how many were joined.

    Notes whose ``id()`` is in *apart* contradict others and stay as they are.
    """
    batches: list[tuple[str, Holder, list[list[Claim]]]] = []
    for name, owner in owners:
        clusters = [
            c[i : i + PER_CALL] for c in look_alike(owner.notes) for i in range(0, len(c), PER_CALL)
        ]
        batch: list[list[Claim]] = []
        for cluster in clusters:
            if len(cluster) < 2:
                continue
            if batch and sum(map(len, batch)) + len(cluster) > PER_CALL:
                batches.append((name, owner, batch))
                batch = []
            batch.append(cluster)
        if batch:
            batches.append((name, owner, batch))
    work.say(w("合并重复条目：{0} 批", len(batches)))
    gone = 0

    async def one(item: tuple[str, Holder, list[list[Claim]]]) -> None:
        nonlocal gone
        name, owner, clusters = item
        names: dict[str, Claim] = {}
        blocks = []
        for cluster in clusters:
            lines = []
            for claim in cluster:
                ident = f"t{len(names) + 1}"
                names[ident] = claim
                lines.append(w("[{0}] {1}｜{2}", ident, claim.type, clip(claim.sentence(), 400)))
            blocks.append("\n".join(lines))
        body = "\n\n".join(blocks)
        key = work.key("tidy", Tidy, [name, body])
        answer = work.recall(key, Tidy)
        if answer is None:
            answer = await work.llm.run("tidy", {w("对象"): name, w("条目"): body}, Tidy)
            work.keep(key, "tidy", answer)
        dropped: set[int] = set()
        for group in answer.groups:
            keep = names.get(_ident(group.keep))
            if keep is None or id(keep) in dropped:
                continue
            for ident in group.drop:
                extra = names.get(_ident(ident))
                if extra is None or extra is keep or id(extra) in dropped:
                    continue
                if id(keep) in apart or id(extra) in apart:
                    continue
                if covered(keep, extra):
                    add_evidence(keep, extra)
                    dropped.add(id(extra))
        owner.notes = [c for c in owner.notes if id(c) not in dropped]
        gone += len(dropped)

    await work.each(w("合并重复条目"), batches, one)
    return gone
