"""Commands that prepare and build a map: init, build, status, doctor and fix."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from .corrections import KINDS, CorrectionError, Corrections, Entry
from .project import (
    CONFIG,
    FAILED,
    FOLDER,
    NEEDS_APPROVAL,
    NO_MAP,
    USAGE,
    CliError,
    Project,
    find_map,
    find_project,
)

#: Tokens per file and per image before passages are chosen, measured on a build of 1,244 files.
TOKENS_PER_FILE = 2000
APPLIED = "corrections_applied"

CONFIG_TEXT = """\
# DeepOntology 配置。全部选项见项目仓库里的 examples/build.toml。

[scan]
# 不参与建图的文件，.gitignore 语法。
ignore = []
"""
MODEL_TEXT = """
[models.default]
base_url = {base_url}
model = {model}
api_key_env = {key}  # 环境变量名，密钥本身不要写在这里
vision = {vision}  # 模型能不能读图片和扫描页
thinking_style = {thinking}  # DeepSeek 用 "deepseek"，其他服务用 "none"
"""


def say(line: str = "") -> None:
    """Write for people; standard output is kept for results."""
    print(line, file=sys.stderr, flush=True)


def dump(value: object) -> None:
    """Write a result as JSON."""
    print(json.dumps(value, ensure_ascii=False, indent=2))


def interactive() -> bool:
    """Whether a person can answer a question."""
    return sys.stdin.isatty() and sys.stderr.isatty()


def ask(question: str, default: str = "") -> str:
    """Ask on the terminal; an empty answer means the default."""
    sys.stderr.write(f"{question}{f' [{default}]' if default else ''}：")
    sys.stderr.flush()
    line = sys.stdin.readline()
    if not line:
        raise CliError("已取消")
    return line.strip() or default


def agree(question: str, default: bool = True) -> bool:
    """Ask a yes-or-no question."""
    return ask(f"{question}（y/n）", "y" if default else "n").casefold() in {"y", "yes", "是"}


# ------------------------------------------------------------------ init


def init(args: argparse.Namespace) -> int:
    """Create the project folder and its configuration."""
    root: Path = args.workspace.expanduser().resolve()
    if not root.is_dir():
        raise CliError(f"不是文件夹：{root}", code=USAGE)
    project = Project(root, root / FOLDER)
    if project.config.exists() and not args.force:
        raise CliError(f"已经初始化过：{project.config}", "直接编辑它，或加 --force 重写")
    text = CONFIG_TEXT
    chosen = not args.no_model and bool(args.base_url or args.model)
    if not args.no_model and not chosen and interactive():
        say(
            "建图需要一个兼容 OpenAI 接口的模型。没有模型时只建全文索引，可以搜索，但没有知识图谱。"
        )
        chosen = agree("现在配置模型吗")
    if chosen:
        base = args.base_url or "https://api.deepseek.com"
        model, key, vision = args.model, args.api_key_env, args.vision
        if interactive() and not args.model:
            base = ask("接口地址", base)
            model = ask("模型名称", "deepseek-flash" if "deepseek" in base else "")
            key = ask("存放密钥的环境变量名", key)
            vision = agree("模型能读图片吗", "deepseek" in base)
        if not model:
            raise CliError("还缺模型名称", "加上 --model 名称", USAGE)
        if not key.isidentifier():
            raise CliError(
                "这里要填环境变量的名称，不是密钥本身",
                "例如 DEEPSEEK_API_KEY；密钥用 export DEEPSEEK_API_KEY=... 设置",
                USAGE,
            )
        text += MODEL_TEXT.format(
            base_url=json.dumps(base),
            model=json.dumps(model),
            key=json.dumps(key),
            vision=str(vision).lower(),
            thinking=json.dumps("deepseek" if "deepseek" in f"{base}{model}" else "none"),
        )
    project.folder.mkdir(exist_ok=True)
    project.config.write_text(text, encoding="utf-8")
    # The map holds the text of the workspace and must not slip into a repository.
    (project.folder / ".gitignore").write_text("*\n", encoding="utf-8")
    if args.json:
        dump({"workspace": str(root), "config": str(project.config), "model": chosen})
        return 0
    say(f"已创建 {project.config}")
    if chosen and not os.environ.get(key):
        say(f"接下来先设置密钥：export {key}=...")
    say("然后运行：deepontology build")
    return 0


# ----------------------------------------------------------------- build


def _load_config(path: Path | None) -> Any:
    from .build.config import Config

    try:
        return Config.load(path)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise CliError(f"配置文件有误 {path}：{error}") from error


def _place(args: argparse.Namespace) -> Project:
    """Find workspace and build folder from the arguments or the current folder."""
    if args.workspace is None:
        found = find_project(Path.cwd())
        root = found.root if found else Path.cwd().resolve()
    else:
        root = args.workspace.expanduser().resolve()
    if not root.is_dir():
        raise CliError(f"不是文件夹：{root}", code=USAGE)
    folder: Path = args.state.expanduser().resolve() if args.state else root / FOLDER
    if folder == root or (root in folder.parents and folder != root / FOLDER):
        raise CliError(
            "--state 不能放在工作区里，否则建图会读到自己的产物",
            f"不写 --state 时使用工作区里的 {FOLDER}/，它会被自动排除",
            USAGE,
        )
    return Project(root, folder)


def add_vectors(map_path: Path, *, download: bool, note: Callable[[str], None] = say) -> bool:
    """Add semantic search when the extra is installed; a failure never spoils the map."""
    try:
        import fastembed  # noqa: F401
        import sqlite_vec  # noqa: F401
    except ImportError:
        note("没有安装语义检索，只用关键词检索。需要时运行 pip install 'deepontology[vector]'")
        return False
    from .embed import (
        DEFAULT_MODEL,
        EmbeddingUnavailable,
        FastEmbedder,
        build_vectors,
        download_model,
        missing_files,
    )

    try:
        if missing_files(DEFAULT_MODEL):
            if not download:
                note(f"语义模型还没有下载，运行 deepontology models --download {DEFAULT_MODEL}")
                return False
            note("正在下载语义模型（约 0.1 GB，只需一次）")
            download_model(DEFAULT_MODEL)
        note("正在计算向量")
        build_vectors(map_path, FastEmbedder(DEFAULT_MODEL))
    except (EmbeddingUnavailable, OSError) as error:
        note(f"没能加入语义检索，关键词检索不受影响：{error}")
        return False
    return True


def _lock(folder: Path) -> IO[str]:
    """Keep a second build out: it would pay for the same answers again."""
    folder.mkdir(parents=True, exist_ok=True)
    handle = (folder / "build.lock").open("w", encoding="utf-8")
    try:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        pass  # Windows has no flock; the build still works, only unprotected.
    except OSError as error:
        handle.close()
        raise CliError(f"另一个构建正在使用 {folder}", "等它结束，或先停掉它") from error
    return handle


def build(args: argparse.Namespace) -> int:
    """Build or update the map of a workspace."""
    project = _place(args)
    # The system releases the lock when the process ends, however it ends.
    with _lock(project.folder):
        return _build(args, project)


def _build(args: argparse.Namespace, project: Project) -> int:
    from .build import pipeline
    from .build.config import ConfigError
    from .build.enrich import enrich, report_lines
    from .build.llm import LLM, LLMError
    from .build.progress import amount, duration, reporter
    from .build.state import State
    from .build.work import BuildStopped
    from .store import compile_graph

    root, folder = project.root, project.folder
    path = args.config or (project.config if project.config.is_file() else None)
    config = _load_config(path)
    use_model = bool(config.models) and not args.no_model
    show = reporter()
    refused = False

    def approve(question: str, tokens: int, known: bool) -> bool:
        """Let the user decide before tokens are spent."""
        nonlocal refused
        if args.max_tokens is not None and known and tokens > args.max_tokens:
            show.say(f"预计 {amount(tokens)} token，超过 --max-tokens {amount(args.max_tokens)}")
            refused = True
            return False
        if args.yes or args.max_tokens is not None:
            return True
        if interactive():
            return agree(question)
        refused = True
        return False

    state = State(folder)
    if folder.name == FOLDER and not (folder / ".gitignore").exists():
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    llm: LLM | None = None
    try:
        if args.plan:
            _, changes = pipeline.take_inventory(root, state, config, rehash=args.rehash)
            dump({"changes": changes.counts(), "excluded": changes.excluded})
            return 0
        first = state.get(APPLIED) is None
        result = pipeline.build(
            root, state, config, workers=args.jobs, rehash=args.rehash, progress=show.say
        )
        graph = pipeline.evidence_graph(result, root.name)
        lines: list[str] = []
        more: dict[str, object] = {}
        if use_model:
            for model in config.models.values():
                model.key()
            units = len(pipeline.card_units(result))
            pages = sum(d.content.needs == "vision" for d in result.documents)
            fresh = result.changes.added + result.changes.changed
            work = units + pages if first else min(units, len(fresh))
            hosts = "、".join(
                dict.fromkeys(urlsplit(m.base_url).netloc for m in config.models.values())
            )
            if work:
                show.say(f"文件内容会发送给 {hosts}")
                show.say(
                    f"第一阶段整理文件，最多约 {amount(work * TOKENS_PER_FILE)} token；"
                    "选出要细读的材料后，会再报一次总量"
                )
                if not approve("开始吗", work * TOKENS_PER_FILE, known=False):
                    raise CliError(
                        "没有开始调用模型，文件已解析并保存",
                        "同意花费时加 --yes，或用 --max-tokens 设上限；--no-model 只建全文索引",
                        NEEDS_APPROVAL,
                    )
            applied = Corrections.load(folder).body()
            llm = LLM(config, state)

            def go_on(expected: int) -> bool:
                show.say(f"细读这些材料预计再用 {amount(expected)} token（粗略估算）")
                return approve("继续吗", expected, known=True)

            done = asyncio.run(
                enrich(
                    root,
                    state,
                    config,
                    llm,
                    result,
                    root.name,
                    until=args.until,
                    refresh_skeleton=args.refresh_skeleton,
                    report=show,
                    approve=go_on,
                )
            )
            graph, more, lines = done.graph, done.stats, report_lines(done)
            if args.until == "graph" and not done.stats.get("stopped"):
                state.put(APPLIED, applied)
        else:
            show.say("没有使用模型，只建全文索引。运行 deepontology init 可以配置模型")
    except (BuildStopped, ConfigError, CorrectionError, LLMError) as error:
        raise CliError(str(error)) from error
    except KeyboardInterrupt:
        raise CliError("已中断，完成的部分都已保存", "重新运行同一条命令会接着做", 130) from None
    finally:
        state.close()
    report = pipeline.write_report(result, folder, lines)
    stats = {**pipeline.summary(result), **more}
    (folder / "report.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # Segment text is in the map; the graph document stays readable.
    (folder / "graph.json").write_text(
        graph.model_dump_json(
            exclude_defaults=True, exclude={"segments": {"__all__": {"text"}}}, indent=1
        ),
        encoding="utf-8",
    )
    show.say("正在编译地图")
    output: Path = args.out.expanduser().resolve() if args.out else project.map
    output.parent.mkdir(parents=True, exist_ok=True)
    compiled = compile_graph(graph, root, output)
    for line in compiled.segment_errors:
        show.say(f"段落有误：{line}")
    vectors = not args.no_vector and add_vectors(output, download=True, note=show.say)
    used = llm.tokens() if llm else 0
    if args.json:
        dump(
            {
                **stats,
                "tokens_used": used,
                "vectors": vectors,
                "report": str(report),
                "map": str(output),
            }
        )
    else:
        say()
        say(
            f"图谱已就绪：{len(graph.nodes):,} 个节点，{len(graph.edges):,} 条关系，"
            f"{len(graph.sources):,} 份文件"
        )
        say(f"  位置　{output}")
        say(f"  报告　{report}")
        if used:
            say(f"  用量　{amount(used)} token，{duration(sum(_seconds(more)))}")
        say()
        say("接下来：")
        say("  deepontology ui                    在浏览器里查看")
        say("  deepontology install claude-code   接入 agent（还有 cursor、codex 等）")
    if refused:
        say("还没有细读材料，图谱里只有文件和业务域。加 --yes 或提高 --max-tokens 重新运行。")
        return NEEDS_APPROVAL
    return 0


def _seconds(stats: dict[str, object]) -> list[float]:
    steps = stats.get("seconds_by_step")
    return [float(v) for v in steps.values()] if isinstance(steps, dict) else [0.0]


# ---------------------------------------------------------------- status


def pending(folder: Path) -> list[Entry]:
    """Return corrections that the last build did not know yet."""
    from .build.state import State

    if not (folder / "state.sqlite").is_file():
        return []
    state = State(folder)
    try:
        body = state.get(APPLIED)
    finally:
        state.close()
    known = Corrections.model_validate_json(body).entries() if body else []
    return [e for e in Corrections.load(folder).entries() if e not in known]


def status(args: argparse.Namespace) -> int:
    """Tell what the map holds and whether it is up to date."""
    from .build.pipeline import take_inventory
    from .build.state import State
    from .store import Map

    path = find_map(args.map)
    m = Map(path)
    g, meta = m.graph, m.meta
    root = m.root
    m.close()
    data: dict[str, Any] = {
        "map": str(path),
        "workspace": str(root) if root else None,
        "compiled": meta.get("compiled_at", ""),
        "nodes": len(g.nodes),
        "edges": len(g.edges),
        "notes": sum(1 for _ in g.notes()),
        "files": len(g.sources),
        "vectors": meta.get("vector_model"),
    }
    folder = path.parent
    if (folder / "state.sqlite").is_file() and root and root.is_dir():
        config = folder / CONFIG
        state = State(folder)
        try:
            _, changes = take_inventory(
                root, state, _load_config(config if config.is_file() else None)
            )
        finally:
            state.close()
        counts = changes.counts()
        data["changes"] = {k: counts[k] for k in ("added", "changed", "moved", "removed")}
        data["corrections_pending"] = len(pending(folder))
        data["up_to_date"] = not any(data["changes"].values()) and not data["corrections_pending"]
    if args.json:
        dump(data)
        return 0
    print(f"工作区　{data['workspace'] or '（未记录）'}")
    print(f"图谱　　{path}")
    print(f"编译于　{data['compiled']}")
    print(
        f"内容　　{data['nodes']:,} 个节点，{data['edges']:,} 条关系，{data['notes']:,} 条知识，"
        f"{data['files']:,} 份文件"
    )
    print(f"检索　　{'关键词 + 语义（' + data['vectors'] + '）' if data['vectors'] else '关键词'}")
    if "changes" in data:
        names = {"added": "新增", "changed": "修改", "moved": "移动", "removed": "删除"}
        moved = "，".join(f"{names[k]} {v}" for k, v in data["changes"].items() if v)
        print(f"文件变化　{moved or '没有'}")
        if data["corrections_pending"]:
            print(f"修正　　{data['corrections_pending']} 条还没生效")
        if not data["up_to_date"]:
            print("运行 deepontology build 更新，只处理变化的部分。")
    return 0


# ---------------------------------------------------------------- doctor


def _check_model(config: Any) -> list[tuple[str, bool, str]]:
    """Send one tiny request per configured model."""
    from openai import OpenAIError

    from .build.config import ConfigError
    from .build.llm import LLM, LLMError
    from .build.schemas import Verdicts

    material = {
        "待核验": "编号 c1\n结论：金额超过 5 万元需总经理审批\n引句：超过 5 万元的由总经理审批"
    }

    async def check() -> list[tuple[str, bool, str]]:
        out = []
        for role, model in config.models.items():
            llm = LLM(config.model_copy(update={"models": {"default": model}}))
            try:
                await llm.run("verify", material, Verdicts)
                out.append((f"模型 {role}", True, f"{model.model} 可用"))
            except (ConfigError, LLMError, OpenAIError) as error:
                out.append((f"模型 {role}", False, f"{model.model}：{error}"))
        return out

    return asyncio.run(check())


def doctor(args: argparse.Namespace) -> int:
    """Check the installation, the configuration and the model service."""
    from .build.parsers import converter
    from .embed import DEFAULT_MODEL, missing_files

    rows: list[tuple[str, bool | None, str]] = []
    rows.append(("Python", True, sys.version.split()[0]))
    try:
        import fastembed  # noqa: F401
        import sqlite_vec  # noqa: F401

        ready = not missing_files(DEFAULT_MODEL)
        rows.append(
            (
                "语义检索",
                True if ready else None,
                "已就绪" if ready else "模型会在建图时下载（约 0.1 GB）",
            )
        )
    except ImportError:
        rows.append(("语义检索", None, "未安装，可选：pip install 'deepontology[vector]'"))
    office = converter()
    rows.append(
        ("LibreOffice", bool(office) or None, office or "未安装，可选：读取 doc、ppt 时需要")
    )
    project = find_project(Path.cwd())
    path = args.config or (project.config if project and project.config.is_file() else None)
    if path is None:
        rows.append(("配置", None, "这里还没有配置，运行 deepontology init"))
    else:
        config = _load_config(path)
        rows.append(("配置", True, str(path)))
        if not config.models:
            rows.append(("模型", None, "没有配置，只能建全文索引"))
        elif args.offline:
            for role, model in config.models.items():
                found = bool(os.environ.get(model.api_key_env))
                text = f"{model.api_key_env} {'已设置' if found else '没有设置'}"
                rows.append((f"密钥 {role}", found, text))
        else:
            rows += _check_model(config)
    try:
        rows.append(("图谱", True, str(find_map())))
    except CliError as error:
        rows.append(("图谱", None, str(error)))
    failed = any(ok is False for _, ok, _ in rows)
    if args.json:
        dump(
            {"ok": not failed, "checks": [{"name": n, "ok": ok, "detail": t} for n, ok, t in rows]}
        )
    else:
        for name, ok, text in rows:
            print(f"{ {True: '✓', False: '✗', None: '–'}[ok] } {name}：{text}")
    return FAILED if failed else 0


# ------------------------------------------------------------------- fix

LABELS = {
    "merge": "合并",
    "separate": "分开",
    "rename": "改名",
    "drop": "删除节点",
    "wrong": "条目有误",
    "current": "现行版本",
}


def describe(entry: Entry) -> str:
    """Write a correction as one line."""
    a = entry.args
    text = {
        "merge": lambda: f"“{a[1]}”并入“{a[0]}”",
        "separate": lambda: f"“{a[0]}”和“{a[1]}”是两回事",
        "rename": lambda: f"“{a[0]}”改名为“{a[1]}”",
    }.get(entry.kind, lambda: a[0])()
    return f"{LABELS[entry.kind]}：{text}"


def correct(folder: Path, m: Any, kind: str, args: list[str]) -> Entry:
    """Record a correction; IDs of the map are accepted instead of names and texts."""
    if kind not in KINDS:
        raise CorrectionError(f"没有这种修正：{kind}")
    values = list(args)
    if kind == "wrong" and values and values[0] in m.notes:
        values[0] = m.notes[values[0]][1].text
    elif kind == "wrong" and values:
        if not any(note.text == values[0] for _, note in m.notes.values()):
            raise CorrectionError("图谱里没有这条知识，请传条目 ID 或完整的原文")
    elif kind == "current" and values:
        if values[0] not in m.sources:
            raise CorrectionError(f"图谱里没有这份文件：{values[0]}")
    else:
        known = {name for n in m.nodes.values() for name in (n.name, *n.aliases)}
        # The new name of a node is free, and a separated name may no longer be a node.
        checked = {"merge": 2, "rename": 1, "drop": 1}.get(kind, 0)
        for i, value in enumerate(values):
            values[i] = m.nodes[value].name if value in m.nodes else value
            if i < checked and values[i] not in known:
                raise CorrectionError(f"图谱里没有这个节点：{value}")
    all_ = Corrections.load(folder)
    entry = all_.add(kind, *values)
    all_.save(folder)
    return entry


def fix(args: argparse.Namespace) -> int:
    """List, add or take back corrections."""
    from .store import Map

    path = find_map(args.map)
    folder = path.parent
    if not (folder / "state.sqlite").is_file():
        raise CliError("这份图谱旁边没有构建状态，不能修正", "请在建图的目录里操作", NO_MAP)
    try:
        if args.action == "list":
            all_, waiting = Corrections.load(folder).entries(), pending(folder)
            if args.json:
                dump(
                    [
                        {"number": i, "kind": e.kind, "args": e.args, "pending": e in waiting}
                        for i, e in enumerate(all_, 1)
                    ]
                )
                return 0
            for i, e in enumerate(all_, 1):
                print(f"{i}. {describe(e)}{'（还没生效）' if e in waiting else ''}")
            if not all_:
                print("还没有修正。")
            return 0
        if args.action == "undo":
            found = Corrections.load(folder)
            entries = found.entries()
            if not 1 <= args.number <= len(entries):
                raise CliError(f"没有第 {args.number} 条修正", "用 deepontology fix list 查看编号")
            entry = entries[args.number - 1]
            found.remove(entry)
            found.save(folder)
            print(f"已撤销　{describe(entry)}")
        else:
            m = Map(path)
            try:
                print(f"已记录　{describe(correct(folder, m, args.action, args.values))}")
            finally:
                m.close()
    except CorrectionError as error:
        raise CliError(str(error)) from error
    say("运行 deepontology build 后生效。")
    return 0
