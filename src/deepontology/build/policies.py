"""P2b and P11: where rules come from, and where two documents disagree.

A workspace often holds several documents on one subject: an old and a new
policy, a law, a guide. Each statement is true to its own source, so checking
statements one by one never shows that a reader could use the wrong one.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from itertools import combinations
from math import log, sqrt
from pathlib import PurePosixPath
from typing import Literal, Protocol, TypeVar

from ..i18n import origin_text, pick, w
from ..model import normalize
from ..text import clip, pairs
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
PAIRS_PER_FILE = 60
SIDE = 45
MAX_OWNERS = 4


class Owner(Hashable, Protocol):
    """Anything with a name that claims are attached to."""

    name: str


OwnerT = TypeVar("OwnerT", bound=Owner)
#: Two files with the numbers of the claims to compare on each side.
Pair = tuple[str, str, list[int], list[int]]


@dataclass(eq=False)
class Contrast:
    """One matter that two documents regulate differently."""

    topic: str
    relation: Literal["conflict", "scope", "unclear"]
    left: list[Claim]
    right: list[Claim]
    #: The remark for readers, one copy for each owner of the statements.
    caveats: list[tuple[Owner, Claim]]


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


#: Words of sentences that say whom a document binds and since when.
_ORIGIN_WORDS = ("适用", "范围", "施行", "生效", "废止", "解释权", "制定本", "根据", "修订")
_ORIGIN_WORDS_EN = (
    "appl",
    "scope",
    "effective",
    "take effect",
    "in force",
    "repeal",
    "supersede",
    "issued",
    "revis",
)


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
    work.say(w("文件来历：{0} 份含规定的文件", len(uids)))

    async def one(uid: str) -> tuple[str, Origin]:
        doc, segs = work.docs[uid], work.of_doc[uid]
        words = pick(_ORIGIN_WORDS, _ORIGIN_WORDS_EN)
        marked = [
            s
            for s in segs[1:]
            if s.piece.kind != "table" and any(x in s.piece.text.casefold() for x in words)
        ]
        marked.sort(key=lambda s: -sum(x in s.piece.text.casefold() for x in words))
        opening = clip("\n".join(s.piece.text for s in segs[:3]), 1500)
        extra = "\n\n".join(clip(s.piece.text, 500) for s in marked[:4])
        key = work.key("origin", Origin, [doc.path, opening, extra])
        answer = work.recall(key, Origin)
        if answer is None:
            sections = {
                w("文件信息"): w("路径：{0}", doc.path),
                w("开头"): opening,
                w("相关段落"): extra,
            }
            answer = await work.llm.run("origin", sections, Origin)
            work.keep(key, "origin", answer)
        return uid, answer

    return dict(x for x in await work.each(w("文件来历"), uids, one) if x is not None)


def _policy(card: Card) -> bool:
    return card.doc_type == "policy"


def _apart(work: Work) -> set[frozenset[str]]:
    """Return file pairs whose relation is already known."""
    out: set[frozenset[str]] = set()
    for g in work.groups:
        settled = g.kind in {"same_content", "excerpt"} or (g.kind == "versions" and g.current)
        if settled or (g.kind == "series" and g.uniform):
            for i, a in enumerate(g.members[:200]):
                out.update(frozenset((a, b)) for b in g.members[i + 1 : 200])
    return out


def own_matters(
    work: Work, origins: dict[str, Origin], *, alike: bool = False
) -> Callable[[str, str], bool]:
    """Tell whether two files each speak for themselves, so that a difference means nothing.

    Two contracts with different partners, or the annual reports of two companies, have
    different figures as a matter of course. Rules of one's own organisation do not.
    With *alike* only two files of one kind count: a guide to a service and its contract come
    from different desks, but what they say on one object has to agree.
    """
    sets: dict[str, set[str]] = defaultdict(set)
    drafts: dict[str, set[str]] = defaultdict(set)
    for g in work.groups:
        if g.kind == "versions":
            for uid in g.members:
                drafts[uid].add(g.id)
        if g.kind == "series" and g.sure:
            for uid in g.members:
                sets[uid].add(g.id)

    def check(x: str, y: str) -> bool:
        if drafts[x] & drafts[y]:
            return False
        a, b = (origins.get(u) or Origin() for u in (x, y))
        kinds = {a.kind, b.kind}
        if kinds == {"internal"}:
            return False
        if sets[x] & sets[y] or kinds == {"contract"}:
            return True
        if alike and len(kinds) > 1:
            return False
        issuers = {normalize(a.issuer), normalize(b.issuer)}
        return not kinds & {"internal", "external"} and len(issuers) == 2 and "" not in issuers

    return check


def related_documents(
    work: Work, placed: Sequence[tuple[OwnerT, Claim]], origins: dict[str, Origin]
) -> list[Pair]:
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
        n: pairs(" ".join([placed[n][0].name, placed[n][1].text, placed[n][1].condition]))
        for n in of
    }
    where: dict[str, list[int]] = defaultdict(list)
    for n, found in terms.items():
        for p in found:
            where[p].append(n)
    weight = {p: log(1 + len(of) / len(items)) for p, items in where.items()}
    size = {n: sum(weight[p] ** 2 for p in found) for n, found in terms.items()}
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
    unrelated = own_matters(work, origins)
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
        if len(chosen) < work.config.limits.document_pairs and all(
            used[u] < PAIRS_PER_FILE for u in pair
        ):
            chosen.append(pair)
            used.update(pair)
    if len(chosen) < len(ranked):
        work.uncompared += len(ranked) - len(chosen)
        work.problem(
            w("制度比对"), w("{0} 对相近程度较低的文件没有比对", len(ranked) - len(chosen))
        )
    out = []
    for x, y in chosen:
        near = close[(x, y)]
        best = sorted(near, key=lambda n: (-near[n], n))
        left, right = (sorted([n for n in best if of[n] == u][:SIDE]) for u in (x, y))
        out.append((x, y, left, right))
    return out


async def compare_documents(
    work: Work, placed: Sequence[tuple[OwnerT, Claim]], origins: dict[str, Origin]
) -> list[Contrast]:
    """Return what two documents regulate differently, with a remark for their readers."""
    pairs = related_documents(work, placed, origins)
    work.say(w("制度比对：{0} 对文件", len(pairs)))

    def about(uid: str) -> str:
        origin = origins.get(uid)
        title = origin.title if origin and origin.title else PurePosixPath(work.docs[uid].path).stem
        return w(
            "《{0}》\n路径：{1}\n{2}",
            title.strip("《》"),
            work.docs[uid].path,
            origin_text(applies(origin)),
        )

    def material(pair: Pair) -> tuple[dict[str, int], dict[str, str], str]:
        x, y, left, right = pair
        names = {f"a{i}": n for i, n in enumerate(left, 1)}
        names |= {f"b{i}": n for i, n in enumerate(right, 1)}
        lines = {k: f"[{k}] {clip(placed[n][1].sentence(), 260)}" for k, n in names.items()}
        sections = {
            w("文件甲"): about(x),
            w("文件乙"): about(y),
            w("甲的规定"): "\n".join(v for k, v in lines.items() if k[0] == "a"),
            w("乙的规定"): "\n".join(v for k, v in lines.items() if k[0] == "b"),
        }
        return names, sections, work.key("compare", Comparison, list(sections.values()))

    ready = {pair[:2]: material(pair) for pair in pairs}
    keys = [key for _, _, key in ready.values()]
    if not work.affordable(w("制度比对"), sum(work.recall(k, Comparison) is None for k in keys)):
        pairs = [p for p in pairs if work.recall(ready[p[:2]][2], Comparison) is not None]

    async def one(pair: Pair) -> list[Contrast]:
        x, y, *_ = pair
        names, sections, key = ready[(x, y)]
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
            owners = list(dict.fromkeys(placed[n][0] for n in cited))[:MAX_OWNERS]
            one_side, other = ([placed[n][1] for n in dict.fromkeys(side)] for side in (a, b))
            remarks: list[tuple[Owner, Claim]] = [(o, claim) for o in owners]
            out.append(Contrast(claim.source, d.relation, one_side, other, remarks))
        return out

    answers = [x for row in await work.each(w("制度比对"), pairs, one) for x in row or []]
    if answers:
        # The list holds the very claims, so that verdicts reach them.
        judged = Found(uid="")
        judged.claims.extend(x.caveats[0][1] for x in answers)
        await verify(work, [judged])
    kept = [x for x in answers if x.caveats[0][1].verdict != "unsupported"]
    for x in kept:
        x.caveats = [(owner, claim.model_copy(deep=True)) for owner, claim in x.caveats]
    return kept
