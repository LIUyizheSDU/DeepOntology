"""Compare short statements by their characters or words, and by their numbers."""

from __future__ import annotations

from ..model import normalize
from ..text import pairs
from .extract import Claim
from .quotes import numbers


def bigrams(text: str) -> set[str]:
    """Return the pairs of a text, or the text itself if it is one character."""
    return pairs(text) or {normalize(text)}


def similarity(a: str, b: str) -> float:
    """Return the share of common character pairs of two short texts."""
    x, y = bigrams(a), bigrams(b)
    return len(x & y) / len(x | y) if x | y else 0.0


def values(claim: Claim) -> set[float]:
    """Return the numbers a statement contains."""
    text = " ".join([claim.text, claim.condition, claim.value, *claim.exceptions])
    return {min(r) for r in numbers(text, articles=False)}


def add_evidence(target: Claim, other: Claim) -> None:
    """Let one statement take over the evidence of another."""
    have = {(r.segment, r.quote) for r in target.evidence}
    target.evidence += [r for r in other.evidence if (r.segment, r.quote) not in have]
