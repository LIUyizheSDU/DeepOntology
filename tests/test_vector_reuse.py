"""Query batching and reuse must preserve both ranking channels."""

from collections.abc import Sequence

import pytest

from deepontology.embed import MODELS, FastEmbedder, VectorIndex
from deepontology.search import _by_meaning
from deepontology.store import Map


@pytest.mark.parametrize("distances", [(0.1, 0.2, 0.3, 0.4), (0.1, 0.2)])
def test_prefix_keeps_sentence_votes(
    m: Map, monkeypatch: pytest.MonkeyPatch, distances: tuple[float, ...]
) -> None:
    index = VectorIndex(m)
    calls = []

    def lookup(query: str, k: int, fields: Sequence[str]) -> list[tuple[str, str, str, str, float]]:
        calls.append((k, fields))
        return [("", str(i), "file", "", d) for i, d in enumerate(distances[:k])]

    monkeypatch.setattr(index, "search", lookup)
    whole, votes = _by_meaning(index, "采购审批复核需要几个工作日？", "file", 4)
    assert votes == whole[:2] == ["0", "1"]
    assert calls == [(4, ("file",))]


@pytest.mark.parametrize("distances", [(0.1, 0.2, 0.2), (0.1, 0.1, 0.2)])
def test_ties_keep_original_lookup(
    m: Map, monkeypatch: pytest.MonkeyPatch, distances: tuple[float, ...]
) -> None:
    index = VectorIndex(m)

    def lookup(query: str, k: int, fields: Sequence[str]) -> list[tuple[str, str, str, str, float]]:
        ids = [0, 1, 2] if k == 4 else ([0, 2] if distances[1] == distances[2] else [1, 0])
        return [("", str(i), "folder", "", distances[i]) for i in ids]

    monkeypatch.setattr(index, "search", lookup)
    _, votes = _by_meaning(index, "采购审批复核需要几个工作日？", "folder", 4)
    assert votes == (["0", "2"] if distances[1] == distances[2] else ["1", "0"])


def test_repeated_part_keeps_all_votes(m: Map, monkeypatch: pytest.MonkeyPatch) -> None:
    index = VectorIndex(m)
    a, b = "制度" * 40 + "。", "报价" * 40 + "。"
    task = a + b + b
    calls: list[str] = []

    def lookup(query: str, k: int, fields: Sequence[str]) -> list[tuple[str, str, str, str, float]]:
        calls.append(query)
        return [("", query, "file", "", 0.1)]

    monkeypatch.setattr(index, "search", lookup)
    assert _by_meaning(index, task, "file", 4) == ([task], [b, a])
    assert calls == [task, a, b]


class Recorder(FastEmbedder):
    def __init__(self) -> None:
        self.spec = MODELS["bge-small-zh"]
        self.key = self.spec.key
        self.dim = 1
        self.calls: list[list[str]] = []

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[float(i)] for i in range(len(texts))]


def test_batch_skips_hits_and_avoids_padding(m: Map) -> None:
    model = Recorder()
    index = VectorIndex(m, model)
    index.status = "ready"
    a, b, c, d = "审批" * 20, "预算" * 21, "报销" * 22, "合同" * 64
    index.prefetch([a, b, a, d])
    index.prefetch([b, c, a])
    assert model.calls == [[model.spec.query_prefix + q for q in (a, b)]]
    assert set(index._queries) == {a, b}
    assert index._queries[a] != index._queries[b]
