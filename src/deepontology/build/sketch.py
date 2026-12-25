"""Estimate overlap between documents from small samples of hashed pieces.

A sketch is the ``SIZE`` smallest hashes of a set. Two sketches give the
Jaccard similarity of the sets, and with the set sizes also the containment:
how much of the smaller set is found in the larger one.
"""

from __future__ import annotations

import hashlib
import heapq
import re
from collections.abc import Iterable

from ..model import normalize

SIZE = 400
MAX_CHARS = 200_000
_CJK = re.compile(r"[\u3400-\u9fff]")


def sketch(items: Iterable[str]) -> tuple[list[int], int]:
    """Return the smallest hashes of the distinct items and their number."""
    # 48 bits stay exact in JSON readers that use floating point.
    hashes = {
        int.from_bytes(hashlib.blake2b(x.encode("utf-8", "replace"), digest_size=6).digest(), "big")
        for x in items
    }
    return heapq.nsmallest(SIZE, hashes), len(hashes)


def shingles(text: str) -> set[str]:
    """Return overlapping character windows of normalized text."""
    flat = normalize(text[:MAX_CHARS])
    if not flat:
        return set()
    width = 6 if len(_CJK.findall(flat)) > 0.3 * len(flat) else 12
    return {flat[i : i + width] for i in range(max(1, len(flat) - width + 1))}


def overlap(a: list[int], size_a: int, b: list[int], size_b: int) -> tuple[float, float]:
    """Return estimated (Jaccard, containment) of two sketched sets."""
    if not a or not b:
        return 0.0, 0.0
    left, right = set(a), set(b)
    # The sample is only fair below the point where the shorter sketch ends.
    union = heapq.nsmallest(SIZE, left | right)
    jaccard = sum(1 for h in union if h in left and h in right) / len(union)
    shared = jaccard * (size_a + size_b) / (1 + jaccard)
    return jaccard, min(1.0, shared / min(size_a, size_b))
