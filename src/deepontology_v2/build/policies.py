"""P2b and P11: where rules come from, and where two documents disagree.

A workspace often holds several documents on one subject: an old and a new
policy, a law, a guide. Each statement is true to its own source, so checking
statements one by one never shows that a reader could use the wrong one.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Sequence
from itertools import combinations
from math import log, sqrt
from pathlib import PurePosixPath
from typing import Protocol, TypeVar

from ..model import normalize
from ..text import clip
from .extract import Claim, Found, Ref, verify
from .quotes import missing_numbers
from .schemas import Card, Comparison, Origin
from .work import Work

#: Claims after which a file counts as a document with rules.
RULES = 2
_BINDING = {"rule", "metric", "procedure", "definition"}
#: Weighted overlap of two claims from which they are about one thing.
ALIKE = 0.15
#: Added when both claims belong to one node; the wording then matters less.
SAME_NODE = 0.1
#: Close claims two files must share to be compared.
CLOSE = 2
MAX_PAIRS = 400
PAIRS_PER_FILE = 25
SIDE = 45
MAX_OWNERS = 4


class Owner(Hashable, Protocol):
    """Anything with a name that claims are attached to."""

    name: str


OwnerT = TypeVar("OwnerT", bound=Owner)


def applies(origin: Origin | None) -> str:
    """Put an origin into one line for readers of the graph."""
    if origin is None:
        return ""
    kinds = {
        "internal": "内部制度",
        "external": "外部法规或政府文件",
        "reference": "参考资料",
        "contract": "合同或协议",
        "template": "模板",
        "other": "",
    }
    parts = [kinds[origin.kind]]
    parts += [f"发布：{clip(origin.issuer, 40)}"] if origin.issuer.strip() else []
    parts += [f"适用：{clip(origin.applies_to, 90)}"] if origin.applies_to.strip() else []
    parts += [f"时间：{clip(origin.effective, 50)}"] if origin.effective.strip() else []
    return "；".join(p for p in parts if p)


async def find_origins(
    work: Work, cards: dict[str, Card], found: Sequence[Found]
) -> dict[str, Origin]:
    """Ask for the origin of every file that gave rules."""
    rules: Counter[str] = Counter()
    for f in found:
        rules[f.uid] += sum(c.type in _BINDING for c in f.claims)
    uids = sorted(
        u for u, n in rules.items() if n >= RULES or (n and u in cards and _policy(cards[u]))
    )
    work.say(f"文件来历：{len(uids)} 份含规定的文件")

    async def one(uid: str) -> tuple[str, Origin]:
        doc, segs = work.docs[uid], work.of_doc[uid]
        words = ("适用", "范围", "施行", "生效", "废止", "解释权", "制定本", "根据", "修订")
        marked = [
            s for s in segs[1:] if s.piece.kind != "table" and any(w in s.piece.text for w in words)
        ]
        marked.sort(key=lambda s: -sum(w in s.piece.text for w in words))
        opening = clip("\n".join(s.piece.text for s in segs[:3]), 1500)
        extra = "\n\n".join(clip(s.piece.text, 500) for s in marked[:4])
        key = work.key("origin", Origin, [doc.path, opening, extra])
        answer = work.recall(key, Origin)
        if answer is None:
            sections = {"文件信息": f"路径：{doc.path}", "开头": opening, "相关段落": extra}
            answer = await work.llm.run("origin", sections, Origin)
            work.keep(key, "origin", answer)
        return uid, answer

    return dict(x for x in await work.each("文件来历", uids, one) if x is not None)


def _policy(card: Card) -> bool:
    return card.doc_type == "policy"


def _pairs(text: str) -> set[str]:
    flat = normalize(text)
    return {flat[i : i + 2] for i in range(len(flat) - 1)}


def _apart(work: Work) -> set[frozenset[str]]:
    """Return file pairs whose relation is already known."""
    out: set[frozenset[str]] = set()
    for g in work.groups:
        settled = g.kind in {"same_content", "excerpt"} or (g.kind == "versions" and g.current)
        if settled or (g.kind == "series" and g.uniform):
            for i, a in enumerate(g.members[:200]):
                out.update(frozenset((a, b)) for b in g.members[i + 1 : 200])
    return out


def _own_matters(work: Work, origins: dict[str, Origin]) -> Callable[[str, str], bool]:
    """Tell whether two files each speak for themselves, so that a difference means nothing.

    Two contracts with different partners, or the annual reports of two companies, have
    different figures as a matter of course. Rules of one's own organisation do not.
    """
    sets: dict[str, set[str]] = defaultdict(set)
    for g in work.groups:
        if g.kind == "series" and g.sure:
            for uid in g.members:
                sets[uid].add(g.id)

    def check(x: str, y: str) -> bool:
        a, b = (origins.get(u) or Origin() for u in (x, y))
        kinds = {a.kind, b.kind}
        if kinds == {"internal"}:
            return False
        if sets[x] & sets[y] or kinds == {"contract"}:
            return True
        issuers = {normalize(a.issuer), normalize(b.issuer)}
        return not kinds & {"internal", "external"} and len(issuers) == 2 and "" not in issuers

    return check


def related_documents(
    work: Work, placed: Sequence[tuple[OwnerT, Claim]], origins: dict[str, Origin]
) -> list[tuple[str, str, list[int], list[int]]]:
    """Find pairs of files with rules on the same things, and the claims to compare.

    Pairs are ranked by how much of the smaller file the other one covers, so
    that a long document does not push out two short policies on one subject.
    """
    of: dict[int, str] = {}
    same: Counter[tuple[str, str]] = Counter()
    for n, (_, c) in enumerate(placed):
        files = {work.segs[r.segment].uid for r in c.evidence if r.quote and r.segment in work.segs}
        if c.type in _BINDING and len(files) == 1:
            of[n] = files.pop()
        elif c.type in _BINDING and len(files) <= 5:
            # A statement both documents make shows that they cover one subject.
            same.update(combinations(sorted(files), 2))
    terms = {
        n: _pairs(f"{placed[n][0].name}{placed[n][1].text}{placed[n][1].condition}") for n in of
    }
    where: dict[str, list[int]] = defaultdict(list)
    for n, pairs in terms.items():
        for p in pairs:
            where[p].append(n)
    weight = {p: log(1 + len(of) / len(items)) for p, items in where.items()}
    size = {n: sum(weight[p] ** 2 for p in pairs) for n, pairs in terms.items()}
    common = max(60, len(of) // 15)
    shared: dict[tuple[int, int], float] = defaultdict(float)
    for p, items in where.items():
        if len(items) > common:
            continue
        for i, a in enumerate(items):
            for b in items[i + 1 :]:
                if of[a] != of[b]:
                    shared[(a, b)] += weight[p] ** 2
    # For every claim, how close the nearest claim of the other file is.
    close: dict[tuple[str, str], dict[int, float]] = defaultdict(dict)
    for (a, b), value in shared.items():
        alike = value / sqrt(size[a] * size[b])
        if placed[a][0] is placed[b][0]:
            alike += SAME_NODE
        if alike >= ALIKE:
            x, y = sorted((of[a], of[b]))
            near = close[(x, y)]
            near[a], near[b] = max(near.get(a, 0), alike), max(near.get(b, 0), alike)
    count = Counter(of.values())
    known = _apart(work)
    unrelated = _own_matters(work, origins)
    ranked: list[tuple[float, tuple[str, str]]] = []
    for pair, near in close.items():
        sides = [[v for n, v in near.items() if of[n] == u] for u in pair]
        if min(map(len, sides)) + same[pair] < CLOSE or frozenset(pair) in known:
            continue
        if unrelated(*pair):
            continue
        score = min(map(sum, sides)) / sqrt(min(count[u] for u in pair))
        kinds = [origins[u].kind if u in origins else "other" for u in pair]
        # Readers most easily mix up two documents of their own organisation.
        ranked.append((score * (2.0 if kinds == ["internal", "internal"] else 1.0), pair))
    ranked.sort(key=lambda r: (-r[0], r[1]))
    used: Counter[str] = Counter()
    chosen: list[tuple[str, str]] = []
    for _, pair in ranked:
        if len(chosen) < MAX_PAIRS and all(used[u] < PAIRS_PER_FILE for u in pair):
            chosen.append(pair)
            used.update(pair)
    if len(chosen) < len(ranked):
        work.problem("制度比对", f"{len(ranked) - len(chosen)} 对相近程度较低的文件没有比对")
    out = []
    for x, y in chosen:
        near = close[(x, y)]
        best = sorted(near, key=lambda n: (-near[n], n))
        left, right = (sorted([n for n in best if of[n] == u][:SIDE]) for u in (x, y))
        out.append((x, y, left, right))
    return out


async def compare_documents(
    work: Work, placed: Sequence[tuple[OwnerT, Claim]], origins: dict[str, Origin]
) -> list[tuple[OwnerT, Claim, bool]]:
    """Return caveats, their nodes, and whether the documents contradict each other."""
    pairs = related_documents(work, placed, origins)
    work.say(f"制度比对：{len(pairs)} 对文件")

    def about(uid: str) -> str:
        origin = origins.get(uid)
        title = origin.title if origin and origin.title else PurePosixPath(work.docs[uid].path).stem
        return f"《{title.strip('《》')}》\n路径：{work.docs[uid].path}\n{applies(origin)}"

    async def one(
        pair: tuple[str, str, list[int], list[int]],
    ) -> list[tuple[list[int], Claim, bool]]:
        x, y, left, right = pair
        names = {f"a{i}": n for i, n in enumerate(left, 1)}
        names |= {f"b{i}": n for i, n in enumerate(right, 1)}
        lines = {k: f"[{k}] {clip(placed[n][1].sentence(), 260)}" for k, n in names.items()}
        sections = {
            "文件甲": about(x),
            "文件乙": about(y),
            "甲的规定": "\n".join(v for k, v in lines.items() if k[0] == "a"),
            "乙的规定": "\n".join(v for k, v in lines.items() if k[0] == "b"),
        }
        key = work.key("compare", Comparison, list(sections.values()))
        answer = work.recall(key, Comparison)
        if answer is None:
            answer = await work.llm.run("compare", sections, Comparison)
            work.keep(key, "compare", answer)
        out = []
        for d in answer.differences:
            a = [names[k] for k in d.left if k in names and k[0] == "a"]
            b = [names[k] for k in d.right if k in names and k[0] == "b"]
            if not a or not b or not d.statement.strip():
                continue
            cited = [n for two in zip(a, b, strict=False) for n in two] + [
                *a[len(b) :],
                *b[len(a) :],
            ]
            proof: list[Ref] = []
            for n in cited:
                proof += [r for r in placed[n][1].evidence if r.quote][:1]
            claim = Claim(
                source=d.topic.strip() or placed[a[0]][0].name,
                type="caveat",
                text=d.statement.strip(),
                evidence=proof[:8],
            )
            said = [placed[n][1].sentence() for n in cited] + [r.quote for r in proof]
            if missing_numbers(claim.text, [*said, about(x), about(y)]):
                continue
            out.append((cited, claim, d.relation == "conflict"))
        return out

    answers = [x for row in await work.each("制度比对", pairs, one) for x in row or []]
    if answers:
        await verify(work, _judged(answers))
    result: list[tuple[OwnerT, Claim, bool]] = []
    for cited, claim, conflict in answers:
        if claim.verdict == "unsupported":
            continue
        owners = list(dict.fromkeys(placed[n][0] for n in cited))[:MAX_OWNERS]
        result += [(owner, claim.model_copy(deep=True), conflict) for owner in owners]
    return result


def _judged(answers: list[tuple[list[int], Claim, bool]]) -> list[Found]:
    # The list holds the very claims, so that verdicts reach them.
    found = Found(uid="")
    found.claims.extend(claim for _, claim, _ in answers)
    return [found]
