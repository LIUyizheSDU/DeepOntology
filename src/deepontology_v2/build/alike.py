"""Compare short statements by their characters and numbers."""

from __future__ import annotations

from ..model import normalize
from .extract import Claim
from .quotes import numbers


def bigrams(text: str) -> set[str]:
    """Return the character pairs of a text, or the text itself if it is one character."""
    flat = normalize(text)
    return {flat[i : i + 2] for i in range(max(1, len(flat) - 1))}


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
