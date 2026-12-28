"""P2, P4 and P5: file cards, folder summaries and the global skeleton."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath

from ..i18n import pick, w
from ..model import normalize
from ..text import clip, estimate_tokens
from .grouping import Group
from .guidance import skeleton_wishes, terms_in
from .schemas import (
    Card,
    Cards,
    DomainEntities,
    FolderSummary,
    Skeleton,
    SkeletonDomain,
    SkeletonEntity,
)
from .schemas import Domains as DomainList
from .work import BuildStopped, Seg, Work

BATCH_FILES = 6
BATCH_TOKENS = 7000
OPENING = 900
HITS = 5
HIT_CHARS = 260
FOLDER_CARDS = 25
#: Answers must stay short: services cut off an answer after some minutes, and
#: reasoning counts. So domains and their entities are asked for separately.
TOPIC_TOKENS = 12_000
LABELS = 120
CANDIDATES = 70

#: The wishes the stored skeleton was made with.
SKELETON_WISHES = "skeleton_wishes"

KEYWORDS = re.compile(
    r"必须|不得|应当|严禁|禁止|不允许|不可以|不超过|不高于|不低于|不少于|超过|至少|最多|上限|下限"
    r"|审批|批准|审核通过|口径|计算公式|计算方式|公式[:：]|是指|指的是|定义[:：为]|有效期"
    r"|工作日内|小时内|天内|例外|特殊情况|注意事项|阈值|标准为|扣减|罚款"
    r"|\bmust\b|\bshall\b|\bnot allowed\b|\brequired\b|\bthreshold\b|\bdefined as\b|\bformula\b",
    re.I,
)
#: English documents word their rules in more ways than the English words above.
_KEYWORDS_EN = re.compile(
    KEYWORDS.pattern
    + r"|\bmay not\b|\bprohibited\b|\bforbidden\b|\brequires?\b|\bno (?:more|less|later) than\b"
    r"|\bat least\b|\bat most\b|\bup to\b|\bexceed(?:s|ing)?\b|\bmore than\b|\bwithin \d+"
    r"|\bwithin (?:one|two|three|five|seven|ten)\b|\blimits?\b"
    r"|\bapprov(?:al|es?|ed)\b|\bcalculated\b"
    r"|\bmeans\b|\brefers to\b|\bexceptions?\b|\bdeduct(?:ed|ion)?\b|\bpenalt(?:y|ies)\b"
    r"|\bworking days?\b|\bbusiness days?\b|\bvalid (?:for|until)\b",
    re.I,
)


def keywords() -> re.Pattern[str]:
    """Return the words that mark rules in the language of the workspace."""
    return pick(KEYWORDS, _KEYWORDS_EN)


def keyword_score(text: str) -> int:
    """Count the distinct rule words in a text."""
    return len({m.group(0).casefold() for m in keywords().finditer(text)})


@dataclass(frozen=True)
class Unit:
    """One file that gets a card, with its text for the prompt."""

    uid: str
    body: str


def _group_line(uid: str, groups: Iterable[Group], paths: dict[str, str]) -> str:
    for g in groups:
        if uid not in g.members:
            continue
        others = w("；").join(paths[m] for m in g.members if m != uid)
        if g.kind == "series":
            tag = w("，内容可互相代表") if g.uniform else ""
            return w("成套文件，共 {0} 份{1}，例如：{2}", len(g.members), tag, clip(others, 200))
        if g.kind == "versions":
            tag = (
                w("这份是现行版")
                if g.current == uid
                else w("现行版见其他文件")
                if g.current
                else ""
            )
            return w("同一内容有多个版本。{0} 其他版本：{1}", tag, clip(others, 200))
    return ""


def describe(work: Work, uid: str, name: str = "F", *, grouped: bool = True) -> str:
    """Return the excerpt of a file from which its card is written."""
    doc = work.docs[uid]
    segs = work.of_doc[uid]
    lines = [w("路径：{0}", doc.path)]
    if doc.copies:
        lines.append(w("另存在：{0}", clip(w("；").join(doc.copies), 160)))
    group = _group_line(uid, work.groups, {u: d.path for u, d in work.docs.items()})
    if group and grouped:
        lines.append(group)
    lines.append(w("段落目录（共 {0} 段）：", len(segs)))
    step = max(1, len(segs) // 40)
    lines += [f"- {name}.{s.index + 1} {clip(s.label, 60)}" for s in segs[::step][:40]]
    for t in doc.content.tables[:4]:
        columns = w("、").join(c.name for c in t.columns[:25])
        lines.append(w("表 {0}：{1} 行；列：{2}", t.name, t.rows, clip(columns, 400)))
    shown = 0
    for s in segs[:4]:
        text = s.piece.text[: OPENING - shown]
        if not text.strip():
            break
        lines.append(f"[{name}.{s.index + 1}] {text}")
        shown += len(text)
        if shown >= OPENING:
            break
    scored = [(keyword_score(s.piece.text), s) for s in segs]
    hits = sorted((x for x in scored if x[0]), key=lambda x: (-x[0], x[1].index))[:HITS]
    for _, s in sorted(hits, key=lambda x: x[1].index):
        text = s.piece.text
        found = [m.start() for m in keywords().finditer(text)]
        start = max(0, found[0] - 60)
        if s.index < 4 and start + HIT_CHARS < OPENING and len(segs) == 1:
            continue
        lines.append(
            w("[{0}.{1} 关键词附近] {2}", name, s.index + 1, clip(text[start:], HIT_CHARS))
        )
    return "\n".join(lines)


def _pack(units: list[Unit]) -> list[list[Unit]]:
    batches: list[list[Unit]] = []
    size = 0
    for u in units:
        cost = estimate_tokens(u.body)
        if not batches or len(batches[-1]) >= BATCH_FILES or size + cost > BATCH_TOKENS:
            batches.append([])
            size = 0
        batches[-1].append(u)
        size += cost
    return batches


def _resolve(card: Card, segs: list[Seg]) -> Card:
    """Replace prompt names such as F2.7 by segment IDs and drop unknown ones."""
    signals = []
    for s in card.signals:
        match = re.search(r"\.(\d+)$", s.segment.strip())
        index = int(match.group(1)) - 1 if match else -1
        if 0 <= index < len(segs):
            signals.append(s.model_copy(update={"segment": segs[index].id}))
    return card.model_copy(update={"file": segs[0].uid, "signals": signals})


async def write_cards(work: Work, uids: list[str]) -> dict[str, Card]:
    """Write one card per file; files the model leaves out are asked again alone."""
    cards: dict[str, Card] = {}
    keys: dict[str, str] = {}
    todo: list[Unit] = []
    for uid in uids:
        body = describe(work, uid)
        # A new member of a group is no reason to write the card again.
        parts = [describe(work, uid, grouped=False)]
        note = work.docs[uid].treatment.note
        keys[uid] = work.key("card", Cards, [*parts, note] if note else parts)
        known = work.recall(keys[uid], Card)
        if known is None:
            todo.append(Unit(uid, body))
        else:
            segs = work.of_doc[uid]
            ids = {s.id for s in segs}
            signals = [s for s in known.signals if s.segment in ids]
            cards[uid] = known.model_copy(update={"file": uid, "signals": signals})
    if work.llm.dry:
        if todo:
            work.open[w("资料卡")] = len(todo)
        return _ruled(work, cards)
    work.say(w("资料卡：{0} 份文件，其中 {1} 份要写", len(uids), len(todo)))
    general = skeleton_wishes(work.config)

    async def one(batch: list[Unit]) -> None:
        names = {f"F{n}": u.uid for n, u in enumerate(batch, 1)}
        body = "\n\n".join(f"### {n}\n{describe(work, uid, n)}" for n, uid in names.items())
        notes = [(n, work.docs[uid].treatment.note) for n, uid in names.items()]
        wishes = [general, *(w("关于 {0}：{1}", n, note) for n, note in notes if note)]
        told = "\n".join(w for w in wishes if w)
        answer = await work.llm.run("card", {w("文件"): body}, Cards, wishes=told)
        for card in answer.cards:
            uid = names.get(card.file.strip(), "")
            if uid and uid not in cards:
                cards[uid] = _resolve(card, work.of_doc[uid])
                work.keep(keys[uid], "card", cards[uid])

    await work.each(w("资料卡"), _pack(todo), one)
    missing = [u for u in todo if u.uid not in cards]
    if missing:
        await work.each(w("资料卡补写"), [[u] for u in missing], one)
    for u in missing:
        if u.uid not in cards:
            work.problem(w("资料卡"), w("{0} 没有得到资料卡", work.docs[u.uid].path))
    return _ruled(work, cards)


def _ruled(work: Work, cards: dict[str, Card]) -> dict[str, Card]:
    """Let the user's rules overrule what the model thinks a file is."""
    out: dict[str, Card] = {}
    for uid, card in cards.items():
        rule = work.docs[uid].treatment
        given = {"doc_type": rule.type, "authority": rule.authority}
        out[uid] = card.model_copy(update={k: v for k, v in given.items() if v is not None})
    return out


def folder_batches(paths: dict[str, str], limit: int = FOLDER_CARDS) -> list[list[str]]:
    """Split files into neighbouring batches that follow the folder tree."""

    def split(uids: list[str], depth: int) -> list[list[str]]:
        if len(uids) <= limit:
            return [uids]
        parts: dict[str, list[str]] = defaultdict(list)
        for uid in uids:
            pieces = PurePosixPath(paths[uid]).parts
            parts[pieces[depth] if depth < len(pieces) - 1 else ""].append(uid)
        if len(parts) == 1:
            if "" in parts:
                return [uids[i : i + limit] for i in range(0, len(uids), limit)]
            return split(uids, depth + 1)
        out: list[list[str]] = []
        for _, members in sorted(parts.items()):
            for part in split(members, depth + 1):
                if out and len(out[-1]) + len(part) <= limit:
                    out[-1] += part
                else:
                    out.append(list(part))
        return out

    ordered = sorted(paths, key=lambda u: paths[u])
    return split(ordered, 0) if ordered else []


def _some(answer: FolderSummary) -> str:
    empty = not (answer.topics or answer.entities or answer.off_topic)
    return w("材料不为空，但小结是空的") if empty else ""


def _divided(answer: DomainList) -> str:
    return "" if answer.domains else w("domains 不能为空")


async def summarize_folders(work: Work, cards: dict[str, Card]) -> list[FolderSummary]:
    """Condense the cards of neighbouring files into topics and entities."""
    batches = folder_batches({uid: work.docs[uid].path for uid in cards})
    work.say(w("目录小结：{0} 份", len(batches)))

    async def one(batch: list[str]) -> FolderSummary:
        lines = []
        for n, uid in enumerate(batch, 1):
            c = cards[uid]
            entities = w("、").join(
                e.name + (w("（{0}）", "/".join(e.aliases[:3])) if e.aliases else "")
                for e in c.entities
            )
            lines.append(
                w(
                    "F{0} {1}｜{2}｜{3}/{4}｜域：{5}｜实体：{6}",
                    n,
                    work.docs[uid].path,
                    c.purpose,
                    c.doc_type,
                    c.authority,
                    w("、").join(c.domains),
                    entities,
                )
            )
        body = "\n".join(lines)
        key = work.key("folder", FolderSummary, [body])
        known = work.recall(key, FolderSummary)
        if known is not None:
            return known
        folders = sorted({PurePosixPath(work.docs[u].path).parent.as_posix() for u in batch})
        sections = {w("目录"): "\n".join(folders[:30]), w("资料卡"): body}
        answer = await work.llm.run("folder", sections, FolderSummary, accept=_some)
        work.keep(key, "folder", answer)
        return answer

    return [s for s in await work.each(w("目录小结"), batches, one) if s is not None]


def skeleton_material(
    work: Work, cards: dict[str, Card], folders: list[FolderSummary]
) -> dict[str, str]:
    """Condense everything known so far into the input for choosing domains."""
    labels = Counter(d.strip() for c in cards.values() for d in c.domains)
    kinds = Counter(c.doc_type for c in cards.values())
    tops = Counter(PurePosixPath(d.path).parts[0] for d in work.docs.values())
    stats = [
        w("文件 {0} 份，资料卡 {1} 张", len(work.docs), len(cards)),
        w("顶层目录：") + w("、").join(w("{0}（{1}）", k, v) for k, v in tops.most_common(40)),
        w("文件类型：") + w("、").join(f"{k} {v}" for k, v in kinds.most_common()),
        w("资料卡业务域（出现次数）：")
        + w("、").join(f"{k} {v}" for k, v in labels.most_common(LABELS)),
    ]
    lines: list[str] = []
    size = 0
    # The main topics of every folder come before the side topics of any folder.
    ranked = [sorted(f.topics, key=lambda t: -len(t.files)) for f in folders]
    for row in range(max((len(r) for r in ranked), default=0)):
        for topics in ranked:
            if row >= len(topics):
                continue
            line = w("- {0}：{1}", topics[row].name, clip(topics[row].summary, 100))
            size += estimate_tokens(line)
            if size <= TOPIC_TOKENS:
                lines.append(line)
    return {w("统计信息"): "\n".join(stats), w("业务主题"): "\n".join(lines)}


def candidates(
    cards: dict[str, Card], folders: list[FolderSummary], domains: list[SkeletonDomain]
) -> dict[str, list[str]]:
    """Hand every mentioned object to one domain, most mentioned first."""
    of_label = {normalize(x): d.name for d in domains for x in [*d.labels, d.name]}
    shared = next((d.name for d in domains if d.shared), domains[0].name)
    votes: dict[str, Counter[str]] = defaultdict(Counter)
    mentions: Counter[str] = Counter()
    names: dict[str, str] = {}
    aliases: dict[str, dict[str, None]] = defaultdict(dict)
    meaning: dict[str, str] = {}
    for c in cards.values():
        homes = [of_label[normalize(d)] for d in c.domains if normalize(d) in of_label]
        for e in c.entities:
            key = normalize(e.name)
            names.setdefault(key, e.name)
            aliases[key].update(dict.fromkeys(e.aliases))
            mentions[key] += 1
            for weight, home in zip((3, 2, 1), homes, strict=False):
                votes[key][home] += weight
    for f in folders:
        for x in f.entities:
            key = normalize(x.name)
            names.setdefault(key, x.name)
            aliases[key].update(dict.fromkeys(x.aliases))
            # A folder summary keeps what matters, so its choice counts more.
            mentions[key] += 2
            meaning[key] = max(meaning.get(key, ""), x.definition, key=len)
    out: dict[str, list[str]] = {d.name: [] for d in domains}
    for key in sorted(names, key=lambda k: (-mentions[k], k)):
        found = votes[key]
        home = min(found, key=lambda d: (-found[d], d)) if found else shared
        if len(out[home]) >= CANDIDATES:
            continue
        also = w("，又称 {0}", w("、").join(list(aliases[key])[:5])) if aliases[key] else ""
        text = w("：{0}", clip(meaning[key], 70)) if meaning.get(key) else ""
        out[home].append(w("- {0}（提到 {1} 次{2}）{3}", names[key], mentions[key], also, text))
    return out


async def make_skeleton(
    work: Work, cards: dict[str, Card], folders: list[FolderSummary], *, refresh: bool
) -> tuple[Skeleton, bool]:
    """Return the skeleton and whether it is new; later builds keep the first one."""
    stored = work.state.get("skeleton")
    if stored and not refresh:
        return Skeleton.model_validate_json(stored), False
    work.say(w("正在确定业务域和核心实体"))
    wishes = skeleton_wishes(work.config)

    async def divide(sections: dict[str, str]) -> DomainList:
        return await work.llm.run("skeleton", sections, DomainList, accept=_divided, wishes=wishes)

    def failed() -> BuildStopped:
        reason = work.problems[-1][1]
        return BuildStopped(w("没有得到骨架，后续步骤无法进行，请重新运行。原因：{0}", reason))

    (answer,) = await work.each(w("业务域"), [skeleton_material(work, cards, folders)], divide)
    if answer is None:
        raise failed()
    objects = candidates(cards, folders, answer.domains)
    overview = "\n".join(w("- {0}：{1}", d.name, clip(d.summary, 80)) for d in answer.domains)

    async def choose(domain: SkeletonDomain) -> DomainEntities:
        if not objects[domain.name]:
            return DomainEntities(entities=[])
        about = w(
            "要选择实体的业务域：{0}。{1}\n\n全部业务域：\n{2}",
            domain.name,
            domain.summary,
            overview,
        )
        sections = {w("业务域"): about, w("候选对象"): "\n".join(objects[domain.name])}
        words = terms_in(work.config, sections[w("候选对象")])
        told = "\n".join(w for w in [wishes, *words] if w)
        return await work.llm.run("entities", sections, DomainEntities, wishes=told)

    entities: list[SkeletonEntity] = []
    taken: set[str] = set()
    chosen = await work.each(w("核心实体"), answer.domains, choose)
    for domain, found in zip(answer.domains, chosen, strict=True):
        if found is None:
            # Answers so far are cached, so running again only repeats this one.
            raise failed()
        for e in found.entities:
            if normalize(e.name) not in taken:
                taken.add(normalize(e.name))
                entities.append(SkeletonEntity(**e.model_dump(), domain=domain.name))
    skeleton = Skeleton(**answer.model_dump(), entities=entities)
    work.state.put("skeleton", skeleton.model_dump_json())
    work.state.put(SKELETON_WISHES, wishes)
    return skeleton, True


class Domains:
    """Assign files and names to the domains of the skeleton."""

    def __init__(self, work: Work, cards: dict[str, Card], skeleton: Skeleton) -> None:
        self.names = [d.name for d in skeleton.domains]
        shared = {d.name for d in skeleton.domains if d.shared}
        labels = {normalize(x): d.name for d in skeleton.domains for x in [*d.labels, d.name]}
        entities = {
            normalize(x): e.domain
            for e in skeleton.entities
            if e.domain
            for x in [*e.aliases, e.name]
        }
        self.of_file: dict[str, str] = {}
        folders: dict[str, Counter[str]] = defaultdict(Counter)
        for uid, card in cards.items():
            votes: Counter[str] = Counter()
            for weight, label in zip((3, 2, 1), card.domains, strict=False):
                if normalize(label) in labels:
                    votes[labels[normalize(label)]] += weight * 10
            for e in card.entities:
                found = entities.get(normalize(e.name))
                if found:
                    votes[found] += 2 if found in shared else 7
            if votes:
                best = min(votes, key=lambda d: (-votes[d], d))
                self.of_file[uid] = best
                folders[PurePosixPath(work.docs[uid].path).parent.as_posix()][best] += 1
        for uid, doc in work.docs.items():
            near = folders.get(PurePosixPath(doc.path).parent.as_posix())
            if uid not in self.of_file and near:
                self.of_file[uid] = near.most_common(1)[0][0]
        # Members of a series belong where their representative belongs.
        for g in work.groups:
            home = next(
                (self.of_file[m] for m in g.members if m in cards and m in self.of_file), ""
            )
            for m in g.members:
                if home and m not in cards:
                    self.of_file[m] = home
