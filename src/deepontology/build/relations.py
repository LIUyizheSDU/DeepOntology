"""P3: let the model decide what a group of similar files is.

The program proposes groups and shows the model the evidence: names, overlap
numbers, openings and the passages that differ. The answer decides which file
is current and whether reading a few members of a series is enough. A failed,
unclear or contradictory answer always means: treat every file on its own.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from pathlib import PurePosixPath

from ..i18n import w
from ..text import clip, sentences
from .grouping import Group, Item, content_overlap
from .pipeline import Document
from .schemas import FileRelation
from .work import Work

#: Members shown to the model; long series are sampled.
SHOWN = 6
OPENING = 260
DIFFERENCE = 700


def _text(doc: Document) -> str:
    return "\n".join(p.text for p in doc.content.pieces)


#: Files that are valid one by one.
_BINDING = re.compile(
    r"协议|合同|制度|办法|规定|规范|细则|政策|策略|方案|标准"
    r"|agreement|contract|policy|strategy|regulation",
    re.IGNORECASE,
)


#: Overlap of files with different names below which they are not versions of one text,
#: and from which they are copies under several names.
DIFFERENT = 0.3
NEARLY_SAME = 0.9
_MARKS = re.compile(
    r"v(er(sion)?)?\W*(?=\d)|\d+|[\W_]+|最终版?|终稿|定稿|初稿|草稿|修订版?|新版|旧版|副本|正式版?"
    r"|final|draft|copy|new|old|rev",
    re.IGNORECASE,
)


def _subject(path: str) -> str:
    """Return a file name without dates, numbers and version marks."""
    return _MARKS.sub("", PurePosixPath(path).stem).casefold()


def _lines(text: str) -> list[str]:
    return [s.strip() for s in sentences(text[:60_000]) if len(s.strip()) >= 4]


def _sample(group: Group) -> list[str]:
    """Choose members to show: representatives first, then evenly spread ones."""
    members = group.members
    if len(members) <= SHOWN:
        return list(members)
    spread = [members[round(i * (len(members) - 1) / (SHOWN - 1))] for i in range(SHOWN)]
    mixed = dict.fromkeys([*group.representatives[:SHOWN], *spread])
    return [m for m in members if m in list(mixed)[:SHOWN]]


def material(group: Group, docs: dict[str, Document]) -> tuple[dict[str, str], dict[str, str]]:
    """Return the prompt sections and the names the prompt gives the files."""
    shown = _sample(group)
    names = {f"F{n}": uid for n, uid in enumerate(shown, 1)}
    info, facts, parts = [], [], []
    first = docs[shown[0]]
    base = set(_lines(_text(first)))
    lead = Item(first.uid, first.path, first.content.features)
    for name, uid in names.items():
        doc = docs[uid]
        changed = datetime.fromtimestamp(doc.mtime_ns / 1e9).strftime("%Y-%m-%d")
        size = sum(p.tokens for p in doc.content.pieces)
        info.append(w("- {0}：{1}（约 {2} token，修改于 {3}）", name, doc.path, size, changed))
        text = _text(doc)
        parts.append(w("### {0} 开头\n{1}", name, clip(text, OPENING)))
        if uid == shown[0]:
            continue
        item = Item(doc.uid, doc.path, doc.content.features)
        jaccard, contained = content_overlap(lead, item)
        facts.append(
            w(
                "- {0} 与 F1：相似度 {1:.0%}，较短一份有 {2:.0%} 在另一份中",
                name,
                jaccard,
                contained,
            )
        )
        own = _lines(text)
        only = "\n".join(line for line in own if line not in base)
        lost = "\n".join(line for line in _lines(_text(first)) if line not in set(own))
        parts.append(w("### 只在 {0}、不在 F1 中\n{1}", name, only[:DIFFERENCE] or w("（无）")))
        parts.append(
            w("### 只在 F1、不在 {0} 中\n{1}", name, lost[: DIFFERENCE // 2] or w("（无）"))
        )
    rest = [docs[uid].path for uid in group.members if uid not in shown]
    if rest:
        info.append(w("- 同组还有 {0} 份没有展示，例如：", len(rest)) + w("；").join(rest[:12]))
    facts.insert(0, w("- 程序的初步判断：{0}（{1}），只供参考", group.kind, group.reason))
    return (
        {
            w("文件信息"): "\n".join(info),
            w("程序比对结果"): "\n".join(facts),
            w("内容片段"): "\n\n".join(parts),
        },
        names,
    )


def _each_counts(members: list[str], docs: dict[str, Document]) -> bool:
    """Whether all members must be read, whatever the model says.

    Agreements, policies and plans bind on their own even when they share one
    template.
    """
    names = [PurePosixPath(docs[m].path).name for m in members]
    binding = sum(bool(_BINDING.search(n)) for n in names)
    return binding * 2 >= len(members)


def apply(
    group: Group, answer: FileRelation, names: dict[str, str], docs: dict[str, Document]
) -> Group | None:
    """Turn an answer into a decided group; None dissolves the group."""
    outliers = {names[n] for n in answer.outliers if n in names}
    members = [m for m in group.members if m not in outliers]
    if answer.relation in {"unrelated", "unclear"} or len(members) < 2:
        return None
    reason = clip(answer.reason, 200)
    current = names.get(answer.current, "")
    main = names.get(answer.main, "") or current
    decided = replace(
        group, members=members, reason=reason, sure=True, current="", basis=answer.basis
    )
    if answer.relation == "series":
        few = answer.interchangeable and not _each_counts(members, docs)
        picks = [r for r in group.representatives if r in members]
        if len(picks) < 2:
            picks = list(dict.fromkeys([members[0], members[len(members) // 2], members[-1]]))
        return replace(
            decided,
            kind="series",
            uniform=few,
            basis="",
            representatives=picks if few else list(members),
        )
    decided = replace(decided, representatives=[], uniform=True)
    relation = answer.relation
    if relation == "versions" and len({_subject(docs[m].path) for m in members}) > 1:
        # Files named after different things are not versions of one another.
        lead = Item(members[0], docs[members[0]].path, docs[members[0]].content.features)
        others = [Item(m, docs[m].path, docs[m].content.features) for m in members[1:]]
        alike = min(content_overlap(lead, other)[0] for other in others)
        if alike < DIFFERENT:
            return None
        if alike >= NEARLY_SAME:
            relation = "same_content"
            main = main or members[0]
    if relation == "versions":
        order = [names[n] for n in answer.order if names.get(n) in members]
        rest = [m for m in members if m not in order]
        known = current in members and answer.basis != "none"
        return replace(
            decided,
            kind="versions",
            members=[*rest, *order],
            current=current if known else "",
            sure=known,
        )
    if main not in members:
        return None
    if relation == "same_content":
        # Skipping a file needs proof that its text really is in the other one.
        whole = Item(main, docs[main].path, docs[main].content.features)
        for uid in list(members):
            other = Item(uid, docs[uid].path, docs[uid].content.features)
            if uid != main and content_overlap(whole, other)[1] < 0.8:
                members.remove(uid)
        if len(members) < 2:
            return None
        ordered = [main, *(m for m in members if m != main)]
        return replace(decided, kind="same_content", members=ordered, current=main)
    return replace(decided, kind="excerpt", current=main)


async def decide(work: Work) -> dict[str, int]:
    """Replace the program's candidates by the model's decisions."""
    fixed = [g for g in work.groups if g.sure]
    open_ = [g for g in work.groups if not g.sure]
    work.say(w("判断文件关系：{0} 组", len(open_)))

    async def one(group: Group) -> Group | None:
        sections, names = material(group, work.docs)
        info = "\n".join(work.docs[m].key for m in group.members)
        key = work.key("relation", FileRelation, [group.kind, info, sections[w("内容片段")]])
        answer = work.recall(key, FileRelation)
        if answer is None:
            answer = await work.llm.run("relation", sections, FileRelation)
            work.keep(key, "relation", answer)
        decided = apply(group, answer, names, work.docs)
        if decided is None:
            work.problem(
                w("分组"), w("拆开 {0} 份（{1}）", len(group.members), clip(answer.reason, 80))
            )
        return decided

    answers = await work.each(w("判断文件关系"), open_, one)
    before = {g.id: g.kind for g in open_}
    kept = [g for g in answers if g is not None]
    work.groups = fixed + kept
    changed = sum(before[g.id] != g.kind for g in kept)
    return {"asked": len(open_), "kept": len(kept), "relabelled": changed}
