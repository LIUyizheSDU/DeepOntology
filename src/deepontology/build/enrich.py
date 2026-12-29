"""Steps 5 to 9: everything that needs a model, on top of the evidence layer.

``enrich`` can be interrupted at any point. Every finished unit of work is
stored, so running the same command again continues where it stopped.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from ..corrections import Corrections
from ..i18n import w
from ..model import Graph, normalize
from ..store import Map, compile_graph
from .assemble import assemble, quality
from .cards import (
    SKELETON_WISHES,
    Domains,
    make_skeleton,
    summarize_folders,
    write_cards,
)
from .columns import TableResult, explain
from .config import Config
from .extract import Extractor, Found, audit_yield, verify
from .guidance import Wishes, skeleton_wishes
from .llm import LLM
from .lookup import Lookup
from .merge import Merged, merge
from .pipeline import BuildResult, card_units, evidence_graph, regroup
from .policies import find_origins
from .progress import Reporter, amount
from .relations import decide
from .schemas import Card, Skeleton
from .select import AUDIT, POINTED, UNREAD, Batch, Plan, by_domain, file_roles, plan
from .state import State
from .vision import transcribe
from .work import Work

Stage = Literal["groups", "cards", "skeleton", "plan", "graph"]
#: Where the build state keeps how closely every file was read.
READING = "reading"
#: Entities and domains without knowledge that are searched for again.
MAX_GAPS = 200
GAP_PASSAGES = 2
#: Share of new names without a domain above which the skeleton is out of date.
STALE = 0.1
#: Tokens a build uses per token chosen for reading: 40 to 48 in three full builds.
TOKENS_PER_CHOSEN = 45
#: Fixed part per batch, which matters in small workspaces: the demo used 420,000
#: tokens for 25 batches with 4,700 tokens of text.
TOKENS_PER_BATCH = 8000


@dataclass
class Enriched:
    """The result of the model steps."""

    graph: Graph
    stats: dict[str, object] = field(default_factory=dict)
    sections: dict[str, list[str]] = field(default_factory=dict)


def _gaps(
    work: Work, lookup: Lookup, skeleton: Skeleton, merged: Merged, chosen: Plan, read: set[str]
) -> list[Batch]:
    """Find passages for core entities and domains about which nothing is known."""
    left = max(0, work.config.limits.extract_tokens - chosen.tokens())
    left = min(left, work.config.limits.extract_tokens // 10)
    linked = {id(x) for r in merged.relations for x in (r.source, r.target)}
    empty = [e for e in merged.entities if e.core and not e.notes and id(e) not in linked]
    told = {e.domain for e in merged.entities if e.notes}
    out: list[Batch] = []
    spent = 0
    roles = file_roles(work)
    closed = {s.id for u, r in roles.items() if r in UNREAD for s in work.of_doc[u]}
    for e in empty[:MAX_GAPS]:
        names = [e.name, *e.aliases.values()]
        hits = 0
        for seg in lookup.search(" ".join(names[:4]), 6, skip=read | closed):
            text = normalize(seg.piece.text)
            if seg.piece.kind == "table" or not any(normalize(n) in text for n in names):
                continue
            if spent + seg.piece.tokens > left:
                return out
            spent += seg.piece.tokens
            read.add(seg.id)
            out.append(Batch(seg.uid, [seg], POINTED, e.domain))
            hits += 1
            if hits == GAP_PASSAGES:
                break
    for d in skeleton.domains:
        if d.name in told:
            continue
        for batch in [b for b in chosen.postponed if b.domain == d.name][:2]:
            if spent + batch.tokens <= left:
                spent += batch.tokens
                out.append(batch)
    return out


def _reading(
    work: Work, result: BuildResult, cards: dict[str, Card], chosen: Plan
) -> dict[str, dict[str, object]]:
    """Record for every file how much is read closely, and why not the rest."""
    read: Counter[str] = Counter()
    for b in chosen.batches:
        read[b.uid] += b.tokens
    out: dict[str, dict[str, object]] = {}
    for doc in result.documents:
        card = cards.get(doc.uid)
        entry: dict[str, object] = {
            "tokens": sum(p.tokens for p in doc.content.pieces),
            "read": read[doc.uid],
            "why": dict(chosen.reasons[doc.uid].most_common(3)) if doc.uid in work.docs else {},
            "type": card.doc_type if card else "",
            "authority": card.authority if card else "",
            "issue": doc.content.issue,
        }
        out[doc.path] = entry
        out.update({path: {"copy_of": doc.path} for path in doc.copies})
    return out


def _cost(llm: LLM) -> dict[str, dict[str, int]]:
    return {task: dict(counts) for task, counts in sorted(llm.usage.items())}


async def enrich(
    root: Path,
    state: State,
    config: Config,
    llm: LLM,
    result: BuildResult,
    name: str,
    *,
    until: Stage = "graph",
    refresh_skeleton: bool = False,
    report: Reporter | None = None,
    approve: Callable[[int, bool], bool] = lambda _, __: True,
) -> Enriched:
    """Run the model steps up to a stage and return the graph so far.

    *approve* is asked with the expected tokens before the expensive part starts; its second
    argument says whether they are for reading, or for comparisons when nothing is to be read.
    """
    if llm.dry:
        # A dry run must not leave traces in what the real one starts from.
        documents = [replace(d) for d in result.documents]
        result = replace(result, documents=documents, groups=list(result.groups))
    report = report or Reporter()
    say = report.say
    clock = time.monotonic()
    seconds: dict[str, float] = {}

    def lap(step: str) -> None:
        nonlocal clock
        now = time.monotonic()
        seconds[step] = round(now - clock, 1)
        report.step(step, now - clock, llm.tokens())
        clock = now

    corrections = Corrections.load(state.folder)
    work = Work(root, state, config, llm, result.documents, result.groups, report)
    stats: dict[str, object] = {"seconds_by_step": seconds}
    done = Enriched(Graph.model_construct(), stats)

    def finish(graph: Graph) -> Enriched:
        done.graph = graph
        stats["usage"] = _cost(llm)
        totals: Counter[str] = Counter()
        for counts in llm.usage.values():
            totals.update(counts)
        stats["usage_total"] = dict(totals)
        stats["open"] = dict(work.open)
        stats["problems"] = dict(Counter(step for step, _ in work.problems))
        done.sections[w("没有完成或需要留意的事项")] = [
            w("{0}：{1}", s, t) for s, t in work.problems
        ]
        return done

    if any(d.content.needs == "vision" for d in result.documents):
        if config.models[config.role("transcribe")].vision:
            stats["pages_read"] = await transcribe(work)
            # Text from images may reveal new copies and series.
            if not llm.dry:
                regroup(result, state)
                work.groups = list(result.groups)
        else:
            say(w("没有配置视觉模型，图片和扫描页保持未解析"))
        lap(w("读图"))
    stats["relations"] = await decide(work)
    chosen_by_person = set(corrections.current)
    for g in work.groups:
        for uid in g.members:
            if g.kind == "versions" and work.docs[uid].path in chosen_by_person:
                g.current, g.sure, g.basis = uid, True, "person"
    result.groups = work.groups
    stats["groups_decided"] = dict(Counter(g.kind for g in work.groups))
    lap(w("文件关系"))
    evidence = evidence_graph(result, name)
    if until == "groups":
        return finish(evidence)

    units = card_units(result)
    cards = await write_cards(work, units)
    stats["cards"] = len(cards)
    lap(w("资料卡"))
    first = not state.get("skeleton")
    if until == "cards" or (llm.dry and first):
        return finish(evidence)
    # Folder summaries only serve to choose the skeleton.
    choose = (refresh_skeleton or first) and not llm.dry
    folders = await summarize_folders(work, cards) if choose else []
    skeleton, fresh = await make_skeleton(work, cards, folders, refresh=choose)
    made_with = state.get(SKELETON_WISHES) or ""
    if made_with != skeleton_wishes(config):
        stats["skeleton_outdated"] = True
        work.problem(w("骨架"), w("[guide] 改过，业务域没有重新划分；需要时加 --refresh-skeleton"))
    of_file = Domains(work, cards, skeleton).of_file
    stats["skeleton"] = {
        "new": fresh,
        "domains": len(skeleton.domains),
        "entities": len(skeleton.entities),
        "files_without_domain": sum(uid not in of_file for uid in cards),
    }
    done.sections[w("业务域")] = [w("{0}：{1}", d.name, d.summary) for d in skeleton.domains]
    lap(w("骨架"))
    if until == "skeleton":
        return finish(assemble(work, evidence, skeleton, cards, of_file, Merged()))

    # Lookups need full-text search over the evidence layer.
    index = state.folder / "evidence.sqlite"
    compile_graph(evidence, None, index)
    searchable = Map(index)
    try:
        lookup = Lookup(work, searchable)
        wishes = Wishes(config, lookup)
        for wish in wishes.unmet:
            work.problem(w("关注的内容"), w("“{0}”没有找到相关段落，换个说法试试", wish))
        extractor = Extractor(work, lookup, skeleton, cards, wishes)
        chosen = plan(work, cards, skeleton, of_file, lookup.cited, extractor.done, wishes)
        if not llm.dry:
            reading = _reading(work, result, cards, chosen)
            state.put(READING, json.dumps(reading, ensure_ascii=False))
        stats["plan"] = {
            "batches": len(chosen.batches),
            "tokens": chosen.tokens(),
            "tokens_by_tier": {
                str(t): chosen.tokens(t) for t in sorted({b.tier for b in chosen.batches})
            },
            "tokens_by_domain": by_domain(chosen.batches),
            "postponed_tokens": sum(b.tokens for b in chosen.postponed),
            "skipped_segments": {w(k): v for k, v in chosen.skipped.most_common()},
        }
        waiting = [b for b in chosen.batches if not extractor.done(b)]
        unread = sum(b.tokens for b in waiting)
        expected = unread * TOKENS_PER_CHOSEN + len(waiting) * TOKENS_PER_BATCH
        stats["to_read"] = {"tokens": unread, "expected_usage": expected}
        say(w("选材：选中 {0} token，其中 {1} 还没读过", amount(chosen.tokens()), amount(unread)))
        lap(w("选材"))
        stopped = until == "graph" and unread > 0 and not approve(expected, True)
        stats["stopped"] = stopped
        if until == "plan" or stopped:
            return finish(assemble(work, evidence, skeleton, cards, of_file, Merged()))

        if not unread:
            work.approve = lambda tokens: approve(tokens, False)
        found: list[Found] = await extractor.run(chosen.batches)
        lap(w("深抽取"))
        tables: list[TableResult] = await explain(work, lookup, skeleton, cards)
        lap(w("表格理解"))
        stats["verification"] = await verify(work, found)
        lap(w("核验"))
        origins = await find_origins(work, cards, found)
        lap(w("文件来历"))
        merged = await merge(
            work, lookup, skeleton, cards, of_file, found, tables, corrections, origins
        )
        lap(w("归并"))
        read = {s.id for b in chosen.batches for s in b.segs}
        gaps = _gaps(work, lookup, skeleton, merged, chosen, read)
        stats["gap_batches"] = len(gaps)
        if gaps:
            say(w("查漏：补抽 {0} 批", len(gaps)))
            extra = await extractor.run(gaps, w("查漏补抽"))
            stats["gap_verification"] = await verify(work, extra)
            found += extra
            origins = await find_origins(work, cards, found)
            merged = await merge(
                work, lookup, skeleton, cards, of_file, found, tables, corrections, origins
            )
        lap(w("查漏"))
    finally:
        searchable.close()
        index.unlink(missing_ok=True)
    graph = assemble(work, evidence, skeleton, cards, of_file, merged)
    stats["graph"] = quality(graph)
    stats["audit"] = audit_yield(found)
    stats["merging"] = dict(merged.counts)
    stats["tables_explained"] = len(tables)
    stats["quotes_not_found"] = sum(len(f.made_up) for f in found)
    stats["requests_unanswered"] = sum(len(f.unanswered) for f in found)
    lost = sum(e.core is False and not e.domain for e in merged.entities)
    new = sum(not e.core for e in merged.entities)
    if new and lost / new > STALE:
        work.problem(
            w("骨架"), w("{0} / {1} 个新实体没有业务域，建议加 --refresh-skeleton 重建", lost, new)
        )
    done.sections[w("互相矛盾的说法")] = merged.conflicts
    done.sections[w("复核后认为不是矛盾")] = merged.cleared
    done.sections[w("按人工裁定不采用的说法")] = merged.declined
    done.sections[w("不同文件规定不一致")] = merged.differences
    done.sections[w("被新版本取代的说法")] = merged.superseded
    done.sections[w("引句在原文中找不到，已丢弃")] = [x for f in found for x in f.made_up]
    done.sections[w("只是重复用户的说明，没有进入图谱")] = [x for f in found for x in f.repeated]
    done.sections[w("没有查到的引用或信息")] = sorted(
        {w("{0}：{1}", work.docs[f.uid].path, x) for f in found for x in f.unanswered}
    )
    done.sections[w("核验不通过，没有进入图谱")] = [
        w("{0}：{1}", work.docs[f.uid].path, c.sentence()[:200])
        for f in found
        for c in f.claims
        if c.verdict == "unsupported"
    ]
    lap(w("导出"))
    if sum(b.tier == AUDIT for b in chosen.batches):
        say(w("试抽结果见报告中的 audit"))
    return finish(graph)


def report_lines(done: Enriched, limit: int = 200) -> list[str]:
    """Render the model part of the build report."""
    lines = ["", w("## 模型步骤"), ""]
    for key, value in done.stats.items():
        shown = json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value
        lines.append(w("- {0}：{1}", key, shown))
    for title, items in done.sections.items():
        lines += ["", w("## {0}（{1}）", title, len(items)), ""]
        lines += [f"- {' '.join(i.split())}" for i in items[:limit]]
        if len(items) > limit:
            lines.append(w("- ……另有 {0} 条", len(items) - limit))
    return lines
