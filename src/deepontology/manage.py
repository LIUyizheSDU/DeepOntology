"""Commands that prepare and build a map: init, build, status, doctor and fix."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shlex
import signal
import sqlite3
import sys
import tomllib
from collections import Counter
from collections.abc import Callable
from getpass import getpass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from . import jobs
from .corrections import KINDS, CorrectionError, Corrections, Entry
from .credentials import find_key, key_source, save_key
from .i18n import interface, language_of_files, preferred, t, use, w, work_in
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
    language_at,
)
from .text import clip

if TYPE_CHECKING:
    from .build.operators import Operator
    from .build.pipeline import Changes
    from .build.state import FileRow, State

#: Tokens per file and per image before passages are chosen, measured on a build of 1,244 files.
TOKENS_PER_FILE = 2000
#: What the current map was made from: corrections, files with their hashes, settings.
APPLIED, BUILT, SETTINGS = "corrections_applied", "files_built", "settings_built"

CONFIG_TEXT = """\
# DeepOntology 配置。可以直接编辑，也可以用 deepontology config 和 deepontology rule 修改。
# 全部选项和说明见项目仓库里的 docs/zh-CN/customize.md。

# 图谱用的语言，zh 或 en：名称、条目和给 agent 的回答都用它。不写时按文件内容判断。
{language}

[scan]
# 不参与建图的文件，.gitignore 语法。
ignore = []

[guide]
# 用一两句话说明这是谁的工作区、做什么。
about = {about}
# 特别关心的内容会读得更细，例如 ["审批权限和金额门槛", "指标口径"]。
focus = {focus}
# 不需要的内容。
skip = {skip}

# 内部用语的含义。
[guide.terms]
# "GMV" = "含退款，不含运费"

# 文件规则，可以写多条，后面的优先。用 deepontology rule add 添加更方便。
# [[files]]
# match = "法规/**"
# read = "full"      # full 细读，search 只供搜索，ignore 不参与，auto 由程序判断
# type = "policy"
# note = "国家标准，必须遵守"
# send = true        # false 表示建图时不发给模型
"""
MODEL_TEXT = """
[models.default]
base_url = {base_url}
model = {model}
api_key_env = {key}  # 密钥的名称，用 deepontology auth set 保存；密钥本身不要写在这里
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
    sys.stderr.write(t("{0}{1}：", question, f" [{default}]" if default else ""))
    sys.stderr.flush()
    line = sys.stdin.readline()
    if not line:
        raise CliError(t("已取消"))
    return line.strip() or default


def agree(question: str, default: bool = True) -> bool:
    """Ask a yes-or-no question."""
    return ask(t("{0}（y/n）", question), "y" if default else "n").casefold() in {"y", "yes", "是"}


# ------------------------------------------------------------------ init


def init(args: argparse.Namespace) -> int:
    """Create the project folder and its configuration."""
    from .build.inventory import scan

    root: Path = args.workspace.expanduser().resolve()
    if not root.is_dir():
        raise CliError(t("不是文件夹：{0}", root), code=USAGE)
    project = Project(root, root / FOLDER)
    if project.config.exists() and not args.force:
        raise CliError(t("已经初始化过：{0}", project.config), t("直接编辑它，或加 --force 重写"))
    about, focus, skip = args.about, list(args.focus), list(args.skip)
    use(preferred(args.lang))
    text = ""
    chosen = not args.no_model and bool(args.base_url or args.model)
    if not args.no_model and not chosen and interactive():
        say(
            t(
                "建图需要一个兼容 OpenAI 接口的模型。没有模型时只建全文索引，可以搜索，"
                "但没有知识图谱。"
            )
        )
        chosen = agree(t("现在配置模型吗"))
    if chosen:
        base = args.base_url or "https://api.deepseek.com"
        model, key, vision = args.model, args.api_key_env, args.vision
        if interactive() and not args.model:
            base = ask(t("接口地址"), base)
            model = ask(t("模型名称"), "deepseek-flash" if "deepseek" in base else "")
            key = ask(t("密钥的名称（环境变量名）"), key)
            vision = agree(t("模型能读图片吗"), "deepseek" in base)
        if not model:
            raise CliError(t("还缺模型名称"), t("加上 --model 名称"), USAGE)
        if not key.isidentifier():
            raise CliError(
                t("这里要填密钥的名称，不是密钥本身"),
                t("例如 DEEPSEEK_API_KEY；密钥用 deepontology auth set 保存"),
                USAGE,
            )
        text += t(MODEL_TEXT).format(
            base_url=json.dumps(base),
            model=json.dumps(model),
            key=json.dumps(key),
            vision=str(vision).lower(),
            thinking=json.dumps("deepseek" if "deepseek" in f"{base}{model}" else "none"),
        )
        if interactive() and not find_key(key):
            secret = getpass(t("密钥（输入时不显示，直接回车可以跳过）："), sys.stderr).strip()
            if secret:
                save_key(key, secret)
    if interactive() and not (about or args.json):
        say(t("下面两项可以直接回车跳过，以后随时能改。"))
        about = ask(t("用一两句话说明这个工作区"))
        if not focus:
            wanted = ask(t("最关心哪些内容，用逗号隔开"))
            focus = [x for x in re.split(r"[，,；;]\s*", wanted) if x]
    language = args.lang or language_of_files(
        root, [f.path for f in scan(root, []) if not f.reason]
    )
    use(preferred(language))
    head = t(CONFIG_TEXT).replace("{language}", f'language = "{language}"')
    for name, value in (("about", about), ("focus", focus), ("skip", skip)):
        head = head.replace(f"{{{name}}}", json.dumps(value, ensure_ascii=False))
    project.folder.mkdir(exist_ok=True)
    project.config.write_text(head + text, encoding="utf-8")
    _load_config(project.config)
    # The map holds the text of the workspace and must not slip into a repository.
    (project.folder / ".gitignore").write_text("*\n", encoding="utf-8")
    if args.json:
        dump({"workspace": str(root), "config": str(project.config), "model": chosen})
        return 0
    say(t("已创建 {0}", project.config))
    if chosen and not find_key(key):
        say(t("接下来先保存密钥：deepontology auth set {0}", key))
    say(t("可选：用 deepontology rule add 指定某些文件怎么处理"))
    say(t("然后运行：deepontology build --dry-run 看预计花费，再运行 deepontology build"))
    return 0


# ----------------------------------------------------------------- build


def _load_config(path: Path | None) -> Any:
    from .build.config import Config

    try:
        return Config.load(path)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise CliError(t("配置文件有误 {0}：{1}", path, error)) from error


def _place(args: argparse.Namespace) -> Project:
    """Find workspace and build folder from the arguments or the current folder."""
    if args.workspace is None:
        found = find_project(Path.cwd())
        root = found.root if found else Path.cwd().resolve()
    else:
        root = args.workspace.expanduser().resolve()
    if not root.is_dir():
        raise CliError(t("不是文件夹：{0}", root), code=USAGE)
    folder: Path = args.state.expanduser().resolve() if args.state else root / FOLDER
    if folder == root or (root in folder.parents and folder != root / FOLDER):
        raise CliError(
            t("--state 不能放在工作区里，否则建图会读到自己的产物"),
            t("不写 --state 时使用工作区里的 {0}/，它会被自动排除", FOLDER),
            USAGE,
        )
    project = Project(root, folder)
    language = language_at(project)
    use(preferred(language))
    work_in(language or interface())
    return project


def add_vectors(map_path: Path, *, download: bool, note: Callable[[str], None] = say) -> bool:
    """Add semantic search when the extra is installed; a failure never spoils the map."""
    try:
        import fastembed  # noqa: F401
        import sqlite_vec  # noqa: F401
    except ImportError:
        note(t("没有安装语义检索，只用关键词检索。需要时运行 pip install 'deepontology[vector]'"))
        return False
    from .embed import (
        EmbeddingUnavailable,
        FastEmbedder,
        build_vectors,
        default_model,
        download_model,
        missing_files,
    )

    model = default_model()
    try:
        if missing_files(model):
            if not download:
                note(t("语义模型还没有下载，运行 deepontology models --download {0}", model))
                return False
            note(t("正在下载语义模型（约 0.1 GB，只需一次）"))
            download_model(model)
        note(t("正在计算向量"))
        build_vectors(map_path, FastEmbedder(model))
    except (EmbeddingUnavailable, OSError) as error:
        note(t("没能加入语义检索，关键词检索不受影响：{0}", error))
        return False
    return True


def _consent(project: Project, config: Any) -> None:
    """Run code from the workspace only if the user has agreed to exactly this code."""
    from .build.operators import Operators

    operators = Operators.load(project.folder, config)
    strange = operators.untrusted()
    if not strange:
        return
    for item in strange:
        say(t("算子 {0}（{1}）　{2}", item.name, t("、").join(item.match), described(item)))
    names = " ".join(o.name for o in strange)
    if not interactive() or not agree(
        t("这些算子是会在本机运行的代码，新加入或改过。看过并同意运行吗"), default=False
    ):
        raise CliError(
            t("还没有同意运行这些算子：{0}", names),
            t("看过代码后运行 deepontology operator trust {0}", names),
            NEEDS_APPROVAL,
        )
    operators.trust(strange)


def described(item: Operator) -> str:
    """Tell what an operator runs."""
    command = re.sub(r"'(\{\w+\})'", r"\1", shlex.join(item.command))
    return item.script or f"{command} → {item.output}"


def _tell_unsupported(kinds: dict[str, int]) -> None:
    if kinds:
        shown = t("、").join(f"{k} {n}" for k, n in list(kinds.items())[:6])
        say(t("有 {0} 份文件的格式还读不了（{1}）", sum(kinds.values()), shown))
        say(t('可以为它们写算子：deepontology operator new 名称 --match "*.扩展名"'))


def build(args: argparse.Namespace) -> int:
    """Build or update the map of a workspace."""
    project = _place(args)
    if args.stop:
        stopped = jobs.stop(project.folder)
        say(t("已停止，完成的部分都已保存") if stopped else t("没有正在运行的构建"))
        return 0
    if args.detach:
        return _detach(args, project)

    def leave(*_: object) -> None:
        raise KeyboardInterrupt

    before = signal.signal(signal.SIGTERM, leave) if _main_thread() else None
    # The system releases the lock when the process ends, however it ends.
    try:
        with jobs.lock(project.folder):
            return _dry_run(args, project) if args.dry_run else _build(args, project)
    finally:
        if before is not None:
            signal.signal(signal.SIGTERM, before)


def _main_thread() -> bool:
    import threading

    return threading.current_thread() is threading.main_thread()


def _detach(args: argparse.Namespace, project: Project) -> int:
    """Run the same command in the background; it cannot ask, so consent comes first."""
    config = _load_config(_config_path(args, project))
    _consent(project, config)
    agreed = args.yes or args.max_tokens is not None
    if config.models and not args.no_model and not agreed:
        raise CliError(
            t("后台运行时不能询问花费"),
            t("先用 --dry-run 看预计用量，同意后加 --yes 或 --max-tokens N"),
            NEEDS_APPROVAL,
        )
    command = [str(project.root), "--state", str(project.folder), "--until", args.until]
    if project.folder == project.root / FOLDER:
        del command[1:3]
    for name in ("max_tokens", "config", "out", "jobs"):
        value = getattr(args, name)
        if value is not None:
            path = value.expanduser().resolve() if isinstance(value, Path) else value
            command += [f"--{name.replace('_', '-')}", str(path)]
    for name in ("yes", "no_model", "no_vector", "rehash", "refresh_skeleton"):
        command += [f"--{name.replace('_', '-')}"] if getattr(args, name) else []
    started = jobs.detach(project.folder, command)
    if args.json:
        dump({**started, "workspace": str(project.root)})
    elif started["finished"]:
        say(t("构建已完成"))
    else:
        say(t("已在后台开始，记录在 {0}", started["log"]))
        say(t("用 deepontology status 看进度，用 deepontology build --stop 停止"))
    return 0


def _config_path(args: argparse.Namespace, project: Project) -> Path | None:
    given: Path | None = args.config
    return given or (project.config if project.config.is_file() else None)


def _files_of(rows: list[FileRow]) -> dict[str, str]:
    return {r.path: r.sha256 for r in rows if r.uid}


def _since_built(state: State, rows: list[FileRow]) -> Changes:
    """Compare the workspace with what the current map was made from.

    The build state is ahead of the map when a build was stopped or not approved.
    """
    from .build.pipeline import Changes

    body = state.get(BUILT)
    old = json.loads(body) if body is not None else _files_of(list(state.files().values()))
    now = _files_of(rows)
    out = Changes(unchanged=sum(old.get(p) == sha for p, sha in now.items()))
    gone: dict[str, list[str]] = {}
    for path in sorted(old.keys() - now.keys()):
        gone.setdefault(old[path], []).append(path)
    for path, sha in sorted(now.items()):
        if path in old:
            out.changed += [path] if old[path] != sha else []
        elif gone.get(sha):
            out.moved.append((gone[sha].pop(0), path))
        else:
            out.added.append(path)
    out.removed = sorted(p for paths in gone.values() for p in paths)
    return out


def _open_state(folder: Path) -> State:
    """Open the build state and make sure it says what the map was made from."""
    from .build.state import State

    state = State(folder)
    if state.get(BUILT) is None:
        # A state from an earlier version, or a new one.
        state.put(BUILT, json.dumps(_files_of(list(state.files().values())), ensure_ascii=False))
    return state


def _open_work(stats: dict[str, Any]) -> int:
    """Count the files, pages and groups the model has not seen yet."""
    return sum(stats["open"].values())


def _dry_run(args: argparse.Namespace, project: Project) -> int:
    """Tell what a build would do and cost, without asking the model anything."""
    from .build import pipeline
    from .build.enrich import enrich
    from .build.llm import LLM
    from .build.progress import Reporter, amount

    config = _load_config(_config_path(args, project))
    _consent(project, config)
    state = _open_state(project.folder)
    try:
        result = pipeline.build(
            project.root, state, config, workers=args.jobs, rehash=args.rehash, progress=say
        )
        changes = _since_built(state, result.files)
        shown = [d for d in result.documents if d.treatment.send]
        size = sum(p.tokens for d in shown for p in d.content.pieces)
        filled = sum(bool(d.content.pieces) for d in shown)
        data: dict[str, Any] = {
            "workspace": str(project.root),
            "changes": changes.counts(),
            "files": len(result.documents),
            "text_tokens": size,
            "not_sent": sum(not d.treatment.send for d in result.documents),
            "excluded": result.changes.excluded,
            "unsupported": result.unsupported,
            "model": bool(config.models) and not args.no_model,
        }
        if data["model"]:
            done = asyncio.run(
                enrich(
                    project.root,
                    state,
                    config,
                    LLM(config, state, dry=True),
                    result,
                    project.root.name,
                    until="plan",
                    refresh_skeleton=args.refresh_skeleton,
                    report=Reporter(),
                )
            )
            first = _open_work(done.stats) * TOKENS_PER_FILE
            data["to_organize"] = done.stats["open"]
            data["organize_tokens"] = first
            reading: Any = done.stats.get("to_read")
            data["read_tokens"] = reading["expected_usage"] if reading else None
            data["most_tokens"] = None if reading else first + _ceiling(config, size, filled)
            data["exact"] = reading is not None and not first
            data["skeleton_outdated"] = bool(done.stats.get("skeleton_outdated"))
    finally:
        state.close()
    if args.json:
        dump(data)
        return 0
    c = data["changes"]
    moves = t("新增 {0}，修改 {1}，删除 {2}", c["added"], c["changed"], c["removed"])
    print(t("文件　　{0:,} 份，{1}", data["files"], moves))
    _tell_unsupported(data["unsupported"])
    if data["not_sent"]:
        print(t("不发送　{0} 份按规则不发给模型", data["not_sent"]))
    if not data["model"]:
        print(t("没有使用模型，不产生费用。"))
        return 0
    print(t("整理　　最多约 {0} token", amount(data["organize_tokens"])))
    if data["read_tokens"] is not None:
        note = "" if data["exact"] else t("，整理完还会变化")
        print(t("细读　　预计 {0} token{1}", amount(data["read_tokens"]), note))
    else:
        print(t("细读　　整理完才能估算；全程估计最多 {0} token", amount(data["most_tokens"])))
    if data["skeleton_outdated"]:
        print(t("[guide] 改过。要按新的要求重新划分业务域，加 --refresh-skeleton。"))
    print(t("都是粗略估算，没有调用模型。"))
    return 0


def _ceiling(config: Any, size: int, files: int) -> int:
    """Return the most a first build can use for reading: all text, or the budget."""
    from .build.enrich import TOKENS_PER_BATCH, TOKENS_PER_CHOSEN
    from .build.select import BATCH_TOKENS

    text = min(size, config.limits.extract_tokens)
    # Batches are rarely full; half full is typical. They never join two files.
    batches = max(text / (BATCH_TOKENS / 2), files)
    return int(text * TOKENS_PER_CHOSEN + batches * TOKENS_PER_BATCH)


def _build(args: argparse.Namespace, project: Project) -> int:
    from .build import pipeline
    from .build.config import ConfigError
    from .build.enrich import enrich, report_lines
    from .build.guidance import fingerprint
    from .build.llm import LLM, LLMError
    from .build.progress import Recorder, amount, duration, reporter
    from .build.work import BuildStopped
    from .store import compile_graph

    root, folder = project.root, project.folder
    config = _load_config(_config_path(args, project))
    use_model = bool(config.models) and not args.no_model
    if not use_model and not args.plan and _knows_something(args.out or project.map):
        raise CliError(
            t("已有一份完整的图谱，不用模型重建会把它换成只有全文索引的版本"),
            t("用 --out 写到别处；确实要替换时先移走 map.sqlite"),
        )
    if not args.plan:
        _consent(project, config)
    show = Recorder(reporter(), folder / jobs.PROGRESS)

    def approve(question: str, tokens: int, known: bool) -> bool:
        """Let the user decide before tokens are spent."""
        if args.max_tokens is not None and known and tokens > args.max_tokens:
            show.say(
                t("预计 {0} token，超过 --max-tokens {1}", amount(tokens), amount(args.max_tokens))
            )
            return False
        if args.yes or args.max_tokens is not None:
            return True
        return interactive() and agree(question)

    state = _open_state(folder)
    if folder.name == FOLDER and not (folder / ".gitignore").exists():
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    llm: LLM | None = None
    stopped = False
    try:
        if args.plan:
            rows, _ = pipeline.take_inventory(root, state, config, rehash=args.rehash)
            dump({"changes": _since_built(state, rows).counts()})
            show.write(state="done")
            return 0
        result = pipeline.build(
            root, state, config, workers=args.jobs, rehash=args.rehash, progress=show.say
        )
        graph = pipeline.evidence_graph(result, root.name)
        lines: list[str] = []
        more: dict[str, object] = {}
        applied = Corrections.load(folder).body()
        if use_model:
            for model in config.models.values():
                model.key()
            look = LLM(config, state, dry=True)
            seen = asyncio.run(
                enrich(root, state, config, look, result, root.name, until="cards")
            ).stats
            work = _open_work(seen)
            hosts = t("、").join(
                dict.fromkeys(urlsplit(m.base_url).netloc for m in config.models.values())
            )
            if work:
                private = sum(not d.treatment.send for d in result.documents)
                but = t("，其中 {0} 份按规则不发送", private) if private else ""
                show.say(t("文件内容会发送给 {0}{1}", hosts, but))
                show.say(
                    t(
                        "第一阶段整理文件，最多约 {0} token；选出要细读的材料后，会再报一次总量",
                        amount(work * TOKENS_PER_FILE),
                    )
                )
                if not approve(t("开始吗"), work * TOKENS_PER_FILE, known=False):
                    raise CliError(
                        t("没有开始调用模型，文件已解析并保存"),
                        t("同意花费时加 --yes，或用 --max-tokens 设上限；--no-model 只建全文索引"),
                        NEEDS_APPROVAL,
                    )
            llm = LLM(config, state)

            def go_on(expected: int, reading: bool) -> bool:
                what = t("细读这些材料") if reading else t("比较还没比过的相近说法")
                show.say(t("{0}预计再用 {1} token（粗略估算）", what, amount(expected)))
                return approve(t("继续吗"), expected, known=True)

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
            stopped = bool(done.stats.get("stopped"))
        else:
            show.say(t("没有使用模型，只建全文索引。运行 deepontology init 可以配置模型"))
        report = pipeline.write_report(result, folder, lines)
        stats = {**pipeline.summary(result), **more}
        (folder / "report.json").write_text(
            json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        output: Path = args.out.expanduser().resolve() if args.out else project.map
        partial = use_model and (stopped or args.until != "graph")
        used = llm.tokens() if llm else 0
        if partial and _knows_something(output):
            show.write(state="needs_approval" if stopped else "done", tokens=used)
            if args.json:
                dump({**stats, "tokens_used": used, "report": str(report), "map": None})
            say(t("原来的图谱没有改动。报告在 {0}", report))
            if stopped:
                say(t("细读没有得到同意。加 --yes 或提高 --max-tokens 重新运行，会接着做。"))
            return NEEDS_APPROVAL if stopped else 0
        # Segment text is in the map; the graph document stays readable.
        (folder / "graph.json").write_text(
            graph.model_dump_json(
                exclude_defaults=True, exclude={"segments": {"__all__": {"text"}}}, indent=1
            ),
            encoding="utf-8",
        )
        show.say(t("正在编译地图"))
        output.parent.mkdir(parents=True, exist_ok=True)
        sheets = {d.path: d.content.sheets for d in result.documents if d.content.sheets}
        compiled = compile_graph(graph, root, output, sheets)
        for line in compiled.segment_errors:
            show.say(t("段落有误：{0}", line))
        vectors = not args.no_vector and add_vectors(output, download=True, note=show.say)
        if not partial:
            state.put(BUILT, json.dumps(_files_of(result.files), ensure_ascii=False))
            state.put(SETTINGS, fingerprint(config, folder))
            if use_model:
                state.put(APPLIED, applied)
        show.write(state="needs_approval" if stopped else "done", tokens=used, message="")
    except (BuildStopped, ConfigError, CorrectionError, LLMError) as error:
        show.write(state="failed", message=str(error))
        raise CliError(str(error)) from error
    except KeyboardInterrupt:
        show.write(state="stopped", message="")
        raise CliError(
            t("已中断，完成的部分都已保存"), t("重新运行同一条命令会接着做"), 130
        ) from None
    except CliError as error:
        waiting = error.code == NEEDS_APPROVAL
        show.write(state="needs_approval" if waiting else "failed", message=str(error))
        raise
    except Exception as error:
        show.write(state="failed", message=t("{0}：{1}", type(error).__name__, error))
        raise
    finally:
        state.close()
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
            t(
                "图谱已就绪：{0:,} 个节点，{1:,} 条关系，{2:,} 份文件",
                len(graph.nodes),
                len(graph.edges),
                len(graph.sources),
            )
        )
        say(t("  位置　{0}", output))
        say(t("  报告　{0}", report))
        if graph.disputes:
            say(t("  冲突　{0} 处说法对不上，在 ui 的“冲突”页选定以哪条为准", len(graph.disputes)))
        merging = stats.get("merging")
        if isinstance(merging, dict) and (cleared := merging.get(w("复核后排除的冲突"))):
            say(t("  复核　排除了 {0} 处，两边说的不是同一件事，理由见报告", cleared))
        _tell_unsupported(result.unsupported)
        if used:
            say(t("  用量　{0} token，{1}", amount(used), duration(sum(_seconds(more)))))
        say()
        say(t("接下来："))
        say(t("  deepontology ui                    在浏览器里查看"))
        say(t("  deepontology files                 看每份文件是怎么处理的"))
        say(t("  deepontology install claude-code   接入 agent（还有 cursor、codex 等）"))
    if stopped:
        say(t("还没有细读材料，图谱里只有文件和业务域。加 --yes 或提高 --max-tokens 重新运行。"))
        return NEEDS_APPROVAL
    return 0


def _knows_something(path: Path) -> bool:
    """Whether there is a map with nodes, which an unfinished build must not replace."""
    from .store import Map

    if not path.is_file():
        return False
    try:
        m = Map(path)
    except (OSError, ValueError, sqlite3.DatabaseError):
        return False
    try:
        return bool(m.nodes)
    finally:
        m.close()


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


def _progress_line(p: dict[str, Any]) -> str:
    from .build.progress import amount, duration

    names = {
        "running": t("正在构建"),
        "done": t("已完成"),
        "failed": t("失败"),
        "stopped": t("已停止"),
        "needs_approval": t("等待同意花费"),
    }
    parts = [names.get(p["state"], p["state"])]
    if p["state"] == "running":
        parts += [f"{p['step']} {p['done']}/{p['total']}" if p["total"] else p["step"]]
        parts += [t("已用 {0}", duration(p["updated"] - p["started"]))]
    parts += [f"{amount(p['tokens'])} token"] if p["tokens"] else []
    parts += [p["message"]] if p["message"] else []
    return t("，").join(x for x in parts if x)


def status(args: argparse.Namespace) -> int:
    """Tell what the map holds, whether it is up to date and how far a build is."""
    from .build.guidance import fingerprint
    from .build.pipeline import take_inventory
    from .store import Map

    try:
        path = find_map(args.map)
    except CliError:
        project = find_project(Path.cwd()) if args.map is None else None
        latest = jobs.progress(project.folder) if project else None
        if project is None or latest is None:
            raise
        # The first build is under way, or it ended before there was a map.
        if args.json:
            dump({"map": None, "workspace": str(project.root), "build": latest})
        else:
            print(t("工作区　{0}\n还没有图谱\n构建　　{1}", project.root, _progress_line(latest)))
        return 0 if latest["state"] == "running" else NO_MAP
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
        "conflicts": dict(Counter(d.kind for d in g.disputes)),
        "vectors": meta.get("vector_model"),
    }
    folder = path.parent
    latest = jobs.progress(folder)
    if latest:
        data["build"] = latest
    if (folder / "state.sqlite").is_file() and root and root.is_dir():
        file = folder / CONFIG
        config = _load_config(file if file.is_file() else None)
        state = _open_state(folder)
        try:
            rows, _ = take_inventory(root, state, config)
            counts = _since_built(state, rows).counts()
            settings = state.get(SETTINGS)
        finally:
            state.close()
        data["changes"] = {k: counts[k] for k in ("added", "changed", "moved", "removed")}
        data["corrections_pending"] = len(pending(folder))
        data["settings_changed"] = settings is not None and settings != fingerprint(config, folder)
        data["up_to_date"] = not (
            any(data["changes"].values()) or data["corrections_pending"] or data["settings_changed"]
        )
    if args.json:
        dump(data)
        return 0
    print(t("工作区　{0}", data["workspace"] or t("（未记录）")))
    print(t("图谱　　{0}", path))
    print(t("编译于　{0}", data["compiled"]))
    print(
        t(
            "内容　　{0:,} 个节点，{1:,} 条关系，{2:,} 条知识，{3:,} 份文件",
            data["nodes"],
            data["edges"],
            data["notes"],
            data["files"],
        )
    )
    if g.disputes:
        n = data["conflicts"]
        print(
            t(
                "冲突　　{0} 处互相矛盾，{1} 处可能有出入，用 deepontology conflicts 或 ui 查看",
                n.get("conflict", 0),
                n.get("unclear", 0),
            )
        )
    print(
        t(
            "检索　　{0}",
            t("关键词 + 语义（") + data["vectors"] + t("）") if data["vectors"] else t("关键词"),
        )
    )
    if latest and latest["state"] != "done":
        print(t("构建　　{0}", _progress_line(latest)))
    if "changes" in data:
        names = {"added": t("新增"), "changed": t("修改"), "moved": t("移动"), "removed": t("删除")}
        moved = t("，").join(f"{names[k]} {v}" for k, v in data["changes"].items() if v)
        print(t("文件变化　{0}", moved or t("没有")))
        if data["corrections_pending"]:
            print(t("修正　　{0} 条还没生效", data["corrections_pending"]))
        if data["settings_changed"]:
            print(t("配置　　建图要求或文件规则改过，还没生效"))
        if not data["up_to_date"]:
            print(t("运行 deepontology build 更新，只处理变化的部分。"))
    return 0


# ---------------------------------------------------------------- doctor


def _check_model(config: Any) -> list[tuple[str, bool, str]]:
    """Send one tiny request per configured model."""
    from openai import OpenAIError

    from .build.config import ConfigError
    from .build.llm import LLM, LLMError
    from .build.schemas import Verdicts

    work_in(config.language or interface())
    material = {
        w("待核验"): w(
            "编号 c1\n结论：金额超过 5 万元需总经理审批\n引句：超过 5 万元的由总经理审批"
        )
    }

    async def check() -> list[tuple[str, bool, str]]:
        out = []
        for role, model in config.models.items():
            llm = LLM(config.model_copy(update={"models": {"default": model}}))
            try:
                await llm.run("verify", material, Verdicts)
                out.append((t("模型 {0}", role), True, t("{0} 可用", model.model)))
            except (ConfigError, LLMError, OpenAIError) as error:
                out.append((t("模型 {0}", role), False, t("{0}：{1}", model.model, error)))
        return out

    return asyncio.run(check())


def doctor(args: argparse.Namespace) -> int:
    """Check the installation, the configuration and the model service."""
    from .build.parsers import converter
    from .embed import default_model, missing_files

    rows: list[tuple[str, bool | None, str]] = []
    rows.append(("Python", True, sys.version.split()[0]))
    try:
        import fastembed  # noqa: F401
        import sqlite_vec  # noqa: F401

        ready = not missing_files(default_model())
        rows.append(
            (
                t("语义检索"),
                True if ready else None,
                t("已就绪") if ready else t("模型会在建图时下载（约 0.1 GB）"),
            )
        )
    except ImportError:
        rows.append((t("语义检索"), None, t("未安装，可选：pip install 'deepontology[vector]'")))
    office = converter()
    rows.append(
        ("LibreOffice", bool(office) or None, office or t("未安装，可选：读取 doc、ppt 时需要"))
    )
    project = find_project(Path.cwd())
    path = args.config or (project.config if project and project.config.is_file() else None)
    if path is None:
        rows.append((t("配置"), None, t("这里还没有配置，运行 deepontology init")))
    else:
        config = _load_config(path)
        rows.append((t("配置"), True, str(path)))
        if not config.models:
            rows.append((t("模型"), None, t("没有配置，只能建全文索引")))
        elif args.offline:
            for role, model in config.models.items():
                source = key_source(model.api_key_env)
                where = {
                    "env": t("来自环境变量"),
                    "saved": t("已保存"),
                    "": t("没有，用 auth set 保存"),
                }
                text = f"{model.api_key_env} {where[source]}"
                rows.append((t("密钥 {0}", role), bool(source), text))
        else:
            rows += _check_model(config)
    try:
        rows.append((t("图谱"), True, str(find_map())))
    except CliError as error:
        rows.append((t("图谱"), None, str(error)))
    failed = any(ok is False for _, ok, _ in rows)
    if args.json:
        dump(
            {"ok": not failed, "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in rows]}
        )
    else:
        for name, ok, text in rows:
            print(t("{0} {1}：{2}", {True: "✓", False: "✗", None: "–"}[ok], name, text))
    return FAILED if failed else 0


# ------------------------------------------------------------------- fix

LABELS = {
    "merge": "合并",
    "separate": "分开",
    "rename": "改名",
    "drop": "删除节点",
    "wrong": "条目有误",
    "current": "现行版本",
    "prefer": "以这条为准",
    "both": "都成立",
}


def describe(entry: Entry) -> str:
    """Write a correction as one line."""
    a = entry.args
    if entry.kind == "prefer":
        cut = a.index("")
        rest = t("；").join(clip(x, 60) for x in a[cut + 1 :])
        return t(
            "{0}：{1}（不采用：{2}）",
            t(LABELS["prefer"]),
            t("；").join(clip(x, 60) for x in a[:cut]),
            rest,
        )
    text = {
        "merge": lambda: t("“{0}”并入“{1}”", a[1], a[0]),
        "separate": lambda: t("“{0}”和“{1}”是两回事", a[0], a[1]),
        "rename": lambda: t("“{0}”改名为“{1}”", a[0], a[1]),
        "both": lambda: t("；").join(clip(x, 60) for x in a),
    }.get(entry.kind, lambda: a[0])()
    return t("{0}：{1}", t(LABELS[entry.kind]), text)


def correct(folder: Path, m: Any, kind: str, args: list[str]) -> Entry:
    """Record a correction; IDs of the map are accepted instead of names and texts."""
    if kind not in KINDS:
        raise CorrectionError(t("没有这种修正：{0}", kind))
    values = list(args)
    if kind in {"prefer", "both"}:
        values = _decision(m, kind, values)
    elif kind == "wrong" and values and values[0] in m.notes:
        values[0] = m.notes[values[0]][1].text
    elif kind == "wrong" and values:
        if not any(note.text == values[0] for _, note in m.notes.values()):
            raise CorrectionError(t("图谱里没有这条知识，请传条目 ID 或完整的原文"))
    elif kind == "current" and values:
        if values[0] not in m.sources:
            raise CorrectionError(t("图谱里没有这份文件：{0}", values[0]))
    else:
        known = {name for n in m.nodes.values() for name in (n.name, *n.aliases)}
        # The new name of a node is free, and a separated name may no longer be a node.
        checked = {"merge": 2, "rename": 1, "drop": 1}.get(kind, 0)
        for i, value in enumerate(values):
            values[i] = m.nodes[value].name if value in m.nodes else value
            if i < checked and values[i] not in known:
                raise CorrectionError(t("图谱里没有这个节点：{0}", value))
    all_ = Corrections.load(folder)
    entry = all_.add(kind, *values)
    all_.save(folder)
    return entry


def _decision(m: Any, kind: str, ids: list[str]) -> list[str]:
    """Turn a chosen statement, or a contradiction whose sides all hold, into texts.

    *ids* name a note, or a contradiction and one of its notes.
    """
    ident, chosen = ids[0] if ids else "", ids[-1] if ids else ""
    found = m.disputes.get(ident) or next(iter(m.disputed.get(chosen, [])), None)
    if found is None:
        raise CorrectionError(t("没有这处冲突：{0}", ident))

    def texts(notes: list[str]) -> list[str]:
        return list(dict.fromkeys(m.notes[i][1].text for i in notes))

    if kind == "both":
        return texts([i for side in found.sides for i in side])
    side = next((s for s in found.sides if chosen in s), None)
    if side is None:
        raise CorrectionError(t("请给出要采用的那条的 ID，用 deepontology conflicts 查看"))
    hold = texts(side)
    rest = texts([i for s in found.sides if s is not side for i in s])
    return [*hold, "", *(x for x in rest if x not in hold)]


def conflicts(args: argparse.Namespace) -> int:
    """List the contradictions that a person still has to decide."""
    from .store import Map
    from .views import conflict_lines, conflict_rows

    m = Map(find_map(args.map))
    try:
        if args.json:
            dump(conflict_rows(m))
            return 0
        rows = [d for d in m.graph.disputes if args.all or d.kind == "conflict"]
        for d in rows:
            print("\n".join(conflict_lines(m, d)) + "\n")
        other = len(m.graph.disputes) - len(rows)
        if not m.graph.disputes:
            print(t("没有待处理的冲突。"))
        else:
            say(t("选定一条：deepontology fix prefer 条目ID；都成立：deepontology fix both 冲突ID"))
        if other:
            say(t("另有 {0} 处可能有出入，加 --all 查看", other))
        if m.graph.uncompared:
            say(t("还有 {0} 组相近说法没有比较，见 limits.conflicts", m.graph.uncompared))
    finally:
        m.close()
    return 0


def fix(args: argparse.Namespace) -> int:
    """List, add or take back corrections."""
    from .store import Map

    path = find_map(args.map)
    folder = path.parent
    if not (folder / "state.sqlite").is_file():
        raise CliError(t("这份图谱旁边没有构建状态，不能修正"), t("请在建图的目录里操作"), NO_MAP)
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
                print(f"{i}. {describe(e)}{t('（还没生效）') if e in waiting else ''}")
            if not all_:
                print(t("还没有修正。"))
            return 0
        if args.action == "undo":
            found = Corrections.load(folder)
            entries = found.entries()
            if not 1 <= args.number <= len(entries):
                raise CliError(
                    t("没有第 {0} 条修正", args.number), t("用 deepontology fix list 查看编号")
                )
            entry = entries[args.number - 1]
            found.remove(entry)
            found.save(folder)
            print(t("已撤销　{0}", describe(entry)))
        else:
            m = Map(path)
            try:
                print(t("已记录　{0}", describe(correct(folder, m, args.action, args.values))))
            finally:
                m.close()
    except CorrectionError as error:
        raise CliError(str(error)) from error
    say(t("运行 deepontology build 后生效。"))
    return 0
