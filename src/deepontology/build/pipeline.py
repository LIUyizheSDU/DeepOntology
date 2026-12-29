"""Steps 1 to 4 of the build: inventory, parsing, segmentation and grouping.

The first build and every later one run the same code. Only files whose bytes
changed are parsed again; grouping and export always run over everything, which
is cheap because they use cached sketches and no model.
"""

from __future__ import annotations

import json
import os
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from multiprocessing import get_context
from pathlib import Path, PurePosixPath

from ..i18n import language_of_files, t, w, work_in, workspace_language
from ..model import Graph, Segment, Source, SourceRole, Workspace
from .config import Config
from .content import Content, Job, read_job
from .grouping import Group, Item, find_groups, keep_ids, unlikely_original
from .guidance import FileRules, Treatment
from .inventory import file_hash, kind_of, scan, unsupported
from .operators import OperatorError, Operators
from .segment import segment_ids
from .state import FileRow, State, content_key, new_uid

Progress = Callable[[str], None]


@dataclass
class Changes:
    """How the workspace differs from the last build."""

    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    moved: list[tuple[str, str]] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: int = 0
    excluded: dict[str, int] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        """Return the size of each kind of change."""
        return {
            "added": len(self.added),
            "changed": len(self.changed),
            "moved": len(self.moved),
            "removed": len(self.removed),
            "unchanged": self.unchanged,
            "excluded": sum(self.excluded.values()),
        }


@dataclass
class Document:
    """One distinct content with every path it was found at."""

    uid: str
    path: str
    copies: list[str]
    key: str
    mtime_ns: int
    content: Content
    #: What the user's rules say about it.
    treatment: Treatment = field(default_factory=Treatment)

    @property
    def kind(self) -> str:
        """Return doc, table, data, code, image or audio; an operator may turn one into another."""
        return str(self.content.meta.get("kind") or kind_of(self.path))


@dataclass
class BuildResult:
    """Everything a build produced."""

    changes: Changes
    files: list[FileRow]
    documents: list[Document]
    groups: list[Group]
    parsed_now: int
    seconds: float

    @property
    def unsupported(self) -> dict[str, int]:
        """Count the files nothing can read yet, by extension."""
        left = w("不支持的格式 {0}", "")
        return unsupported(r.path for r in self.files if r.reason.startswith(left))


def _main_path(paths: list[str]) -> str:
    """Choose the path that most likely is the original among identical files."""

    def rank(path: str) -> tuple[bool, int, int, str]:
        return unlikely_original(path), path.count("/"), len(path), path

    return min(paths, key=rank)


def take_inventory(
    root: Path, state: State, config: Config, *, rehash: bool = False
) -> tuple[list[FileRow], Changes]:
    """List files, hash new or touched ones and carry file IDs over."""
    before = state.files()
    changes = Changes()
    excluded: Counter[str] = Counter()
    rows: list[FileRow] = []
    rules = FileRules(config.files)
    operators = Operators.load(state.folder, config)
    for found in scan(root, config.scan.ignore, operators.of):
        reason = found.reason
        if not reason and rules.of(found.path).read == "ignore":
            reason = w("按规则忽略")
        if reason:
            excluded[reason] += 1
            rows.append(FileRow(found.path, "", found.size, found.mtime_ns, "", reason))
            continue
        old = before.get(found.path)
        same = old and old.sha256 and (old.size, old.mtime_ns) == (found.size, found.mtime_ns)
        try:
            sha = old.sha256 if old and same and not rehash else file_hash(root / found.path)
        except OSError:
            excluded[w("无法访问")] += 1
            rows.append(FileRow(found.path, "", found.size, found.mtime_ns, "", w("无法访问")))
            continue
        rows.append(FileRow(found.path, "", found.size, found.mtime_ns, sha))
    changes.excluded = dict(excluded.most_common())

    active = [r for r in rows if not r.reason]
    old_active = {p: f for p, f in before.items() if f.uid}
    uid_of_sha = {f.sha256: f.uid for f in old_active.values()}
    present = {r.sha256 for r in active}
    now = {r.path for r in active}
    gone = {p: f for p, f in old_active.items() if p not in now}
    taken = {f.uid for f in old_active.values()}
    fresh: dict[str, str] = {}
    # Content that is already known keeps its ID wherever the file now lives.
    for row in active:
        if row.sha256 in uid_of_sha:
            row.uid = fresh[row.sha256] = uid_of_sha[row.sha256]
    for row in active:
        if row.uid:
            continue
        old = old_active.get(row.path)
        if row.sha256 in fresh:
            row.uid = fresh[row.sha256]
        elif old and old.sha256 not in present and old.uid not in fresh.values():
            row.uid = old.uid  # Edited in place.
        else:
            row.uid = new_uid(row.path, taken)
            taken.add(row.uid)
        fresh[row.sha256] = row.uid

    gone_by_sha: dict[str, list[str]] = defaultdict(list)
    for path, was in sorted(gone.items()):
        gone_by_sha[was.sha256].append(path)
    for row in active:
        old = old_active.get(row.path)
        if old is None:
            if gone_by_sha.get(row.sha256):
                changes.moved.append((gone_by_sha[row.sha256].pop(0), row.path))
            else:
                changes.added.append(row.path)
        elif old.sha256 != row.sha256:
            changes.changed.append(row.path)
        else:
            changes.unchanged += 1
    changes.removed = sorted(p for paths in gone_by_sha.values() for p in paths)
    return rows, changes


def _parse_all(root: Path, jobs: list[Job], state: State, workers: int, progress: Progress) -> None:
    """Parse in worker processes; a crashing file never takes the build down."""
    done: set[str] = set()
    context = get_context("spawn")

    def pool_of(size: int) -> ProcessPoolExecutor:
        return ProcessPoolExecutor(
            size, mp_context=context, initializer=work_in, initargs=(workspace_language(),)
        )

    def save(key: str, body: str) -> None:
        state.save_content(key, body)
        done.add(key)
        if len(done) % 200 == 0:
            state.db.commit()
            progress(w("已解析 {0} / {1}", len(done), len(jobs)))

    try:
        with pool_of(workers) as pool:
            try:
                for future in as_completed([pool.submit(read_job, job) for job in jobs]):
                    save(*future.result())
            except KeyboardInterrupt:
                # Otherwise leaving the pool would first parse everything that waits.
                pool.shutdown(wait=False, cancel_futures=True)
                state.db.commit()
                raise
    except BrokenProcessPool:
        progress(w("有文件使解析进程崩溃，改为逐个隔离解析"))
    for job in jobs:
        if job[0] in done:
            continue
        try:
            with pool_of(1) as pool:
                save(*pool.submit(read_job, job).result())
        except BrokenProcessPool:
            crashed = Content(issue=w("解析失败：解析进程崩溃"), failed=True)
            save(job[0], crashed.model_dump_json(exclude_defaults=True))
    state.db.commit()


def build(
    root: Path,
    state: State,
    config: Config,
    *,
    workers: int | None = None,
    rehash: bool = False,
    progress: Progress = lambda _: None,
) -> BuildResult:
    """Bring the build state up to date with the workspace."""
    started = time.monotonic()
    root = root.resolve()
    operators = Operators.load(state.folder, config)
    if strange := operators.untrusted():
        names = w("、").join(o.name for o in strange)
        raise OperatorError(t("还没有同意运行这些算子：{0}", names))
    known_root = state.get("root")
    # A state from before languages were recorded belongs to a Chinese map.
    language = config.language or state.get("language") or ("zh" if known_root else None)
    if language is None:
        found = [f.path for f in scan(root, config.scan.ignore, operators.of) if not f.reason]
        language = language_of_files(root, found)
    work_in(language)
    state.put("language", workspace_language())
    if known_root and known_root != str(root):
        progress(w("工作区位置由 {0} 变为 {1}", known_root, root))
    rows, changes = take_inventory(root, state, config, rehash=rehash)
    active = [r for r in rows if r.uid]
    progress(w("盘点完成：{0} 个文件参与构建，{1} 项排除", len(active), len(rows) - len(active)))

    by_uid: dict[str, list[FileRow]] = defaultdict(list)
    for row in active:
        by_uid[row.uid].append(row)
    cached = state.cached()
    jobs: dict[str, Job] = {}
    chosen: list[tuple[str, FileRow, list[str], str]] = []
    for uid, group in by_uid.items():
        main_path = _main_path([r.path for r in group])
        main = next(r for r in group if r.path == main_path)
        # Of identical files under several names, one may be meant for an operator.
        chosen_by = operators.of_all([main_path, *(r.path for r in group)])
        operator, source = chosen_by or (None, main_path)
        suffix = PurePosixPath(source).suffix.casefold()
        key = content_key(main.sha256, suffix, operator.key(source) if operator else "")
        copies = sorted(r.path for r in group if r.path != main_path)
        chosen.append((uid, main, copies, key))
        if key not in cached:
            jobs[key] = (key, str(root / source), suffix, operator)
    if jobs:
        progress(w("需要解析 {0} 个文件", len(jobs)))
        count = workers or min(16, os.cpu_count() or 1)
        _parse_all(root, list(jobs.values()), state, max(1, min(count, len(jobs))), progress)

    rules = FileRules(config.files)
    documents = [
        Document(
            uid,
            main.path,
            copies,
            key,
            main.mtime_ns,
            state.content(key),
            rules.of_all([main.path, *copies]),
        )
        for uid, main, copies, key in sorted(chosen, key=lambda c: c[1].path)
    ]
    progress(w("正在识别成套文件和版本"))
    result = BuildResult(changes, rows, documents, [], len(jobs), 0.0)
    regroup(result, state)
    state.put("root", str(root))
    result.seconds = round(time.monotonic() - started, 1)
    return result


def regroup(result: BuildResult, state: State) -> None:
    """Propose groups from the current contents and store them with the files.

    Files that must not be sent stay out: judging a group shows its members to the model.
    """
    items = [
        Item(d.uid, d.path, d.content.features, d.mtime_ns, d.content.meta.get("kind", ""))
        for d in result.documents
        if d.treatment.send
    ]
    result.groups = find_groups(items)
    keep_ids(result.groups, {g.id: (g.kind, set(g.members)) for g in state.groups()})
    state.commit_build(result.files, result.groups, [d.key for d in result.documents])


def _group_label(group: Group) -> str:
    """Return an ID whose prefix tells copies (cg_) from versions (vg_)."""
    return ("vg_" if group.kind == "versions" else "cg_") + group.id.partition("_")[2]


def evidence_graph(result: BuildResult, name: str) -> Graph:
    """Export sources and segments as a graph without nodes.

    Later steps add nodes and edges. Until then the compiled map already
    supports full-text search and reading.
    """
    roles: dict[str, SourceRole] = {"code": "code", "table": "data", "data": "data"}
    # A file may have copies and versions; the version group matters more.
    ordered = sorted(result.groups, key=lambda g: g.kind == "versions")
    paired = [g for g in ordered if g.kind in {"versions", "same_content"}]
    versions = {uid: g for g in paired for uid in g.members}
    series = {uid: g for g in result.groups if g.kind == "series" for uid in g.members}
    sources: list[Source] = []
    segments: list[Segment] = []
    for doc in result.documents:
        content = doc.content
        group = versions.get(doc.uid)
        sources.append(
            Source(
                path=doc.path,
                role=roles.get(doc.kind, "other"),
                version_group=_group_label(group) if group else "",
                authoritative=bool(group and group.sure and group.current == doc.uid),
                parsed=bool(content.pieces),
                issue=content.issue,
                operator=str(content.meta.get("operator", "")),
                sha256=doc.key[:64],
                copies=doc.copies,
                series=series[doc.uid].id if doc.uid in series else "",
            )
        )
        for ident, piece in zip(segment_ids(doc.uid, content.pieces), content.pieces, strict=True):
            segments.append(
                Segment(
                    id=ident,
                    source=doc.path,
                    locator=piece.locator,
                    title=piece.title,
                    heading_path=piece.heading_path,
                    text=piece.text,
                )
            )
    return Graph(
        workspace=Workspace(name=name, language=workspace_language()),
        sources=sources,
        segments=segments,
    )


def card_units(result: BuildResult) -> list[str]:
    """Return the uids that need their own card.

    Copies share the card of the file that is read, and members of a series
    whose files are interchangeable share the card of its first representative.
    Undecided groups never save a card.
    """
    covered: set[str] = set()
    for group in result.groups:
        if group.kind == "series" and group.uniform and group.sure:
            first = group.representatives[0] if group.representatives else group.members[0]
            covered.update(m for m in group.members if m != first)
        elif group.kind == "same_content" and group.sure:
            covered.update(m for m in group.members if m != group.current)
    return [
        d.uid
        for d in result.documents
        if d.uid not in covered and d.content.pieces and d.treatment.send
    ]


def summary(result: BuildResult) -> dict[str, object]:
    """Return machine-readable statistics of a build."""
    documents = result.documents
    pieces = [p for d in documents for p in d.content.pieces]
    sizes = sorted(p.tokens for p in pieces)
    kinds = Counter(g.kind for g in result.groups)
    return {
        "seconds": result.seconds,
        "changes": result.changes.counts(),
        "excluded": result.changes.excluded,
        "unsupported": result.unsupported,
        "documents": len(documents),
        "extra_copies": sum(len(d.copies) for d in documents),
        "by_format": dict(Counter(PurePosixPath(d.path).suffix.casefold() for d in documents)),
        "parsed_now": result.parsed_now,
        "failed": sum(d.content.failed for d in documents),
        "without_text": sum(not d.content.pieces for d in documents),
        "needs": dict(Counter(d.content.needs for d in documents if d.content.needs)),
        "segments": len(pieces),
        "tokens": sum(sizes),
        "segment_tokens_median": sizes[len(sizes) // 2] if sizes else 0,
        "segment_tokens_max": sizes[-1] if sizes else 0,
        "groups": dict(kinds),
        "files_in_series": sum(len(g.members) for g in result.groups if g.kind == "series"),
        "not_sent": sum(not d.treatment.send for d in documents),
        "groups_to_check": sum(not g.sure for g in result.groups),
        "card_units": len(card_units(result)),
    }


def write_report(result: BuildResult, folder: Path, extra: Iterable[str] = ()) -> Path:
    """Write ``report.json`` and a readable ``report.md`` for manual review."""
    stats = summary(result)
    (folder / "report.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    path_of = {d.uid: d.path for d in result.documents}
    lines = [w("# 构建报告"), ""]
    for key, value in stats.items():
        shown = json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value
        lines.append(w("- {0}：{1}", key, shown))
    labels = {
        "versions": w("版本"),
        "excerpt": w("节选"),
        "similar": w("相似，关系不明"),
        "same_content": w("内容相同"),
        "series": w("成套文件"),
    }
    for kind, label in labels.items():
        groups = sorted((g for g in result.groups if g.kind == kind), key=lambda g: g.sure)
        lines += ["", w("## {0}（{1} 组）", label, len(groups)), ""]
        for g in groups:
            mark = "" if g.sure else w("，**待确认**")
            lines.append(w("- `{0}` {1} 份，{2}{3}", g.id, len(g.members), g.reason, mark))
            if kind == "series" and not g.uniform:
                mark += w("，每份都要读")
                lines[-1] = w("- `{0}` {1} 份，{2}{3}", g.id, len(g.members), g.reason, mark)
            picks = g.representatives if kind == "series" else g.members
            names = {
                "versions": w("现行版"),
                "excerpt": w("完整的一份"),
                "same_content": w("以这份为准"),
            }
            for uid in picks[:12]:
                sure = "" if g.sure else w("可能是")
                tag = (
                    w("（{0}{1}）", sure, names[kind]) if uid == g.current and kind in names else ""
                )
                lines.append(f"  - {path_of[uid]}{tag}")
    problems = [d for d in result.documents if d.content.issue]
    lines += ["", w("## 解析问题（{0} 个文件）", len(problems)), ""]
    lines += [w("- {0}：{1}", d.path, d.content.issue) for d in problems]
    if missing := result.unsupported:
        kinds = w("、").join(f"{k} {n}" for k, n in missing.items())
        lines += ["", w("## 没有读取的格式"), "", w("- {0}。可以写算子来读取", kinds)]
    changes = result.changes
    lines += ["", w("## 本次变化"), ""]
    listed = {w("新增"): changes.added, w("修改"): changes.changed, w("删除"): changes.removed}
    for label, paths in listed.items():
        lines.append(f"- {label} {len(paths)}")
        if len(paths) <= 50:
            lines += [f"  - {p}" for p in paths]
    lines.append(w("- 移动 {0}", len(changes.moved)))
    lines += [f"  - {a} → {b}" for a, b in changes.moved[:50]]
    lines += extra
    target = folder / "report.md"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target
