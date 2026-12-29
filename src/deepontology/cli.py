"""The command line: build a map of a workspace, connect agents, and look things up."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, get_args

from pydantic import ValidationError

from . import __version__, manage, settings
from .corrections import KINDS, PAIRS
from .i18n import LANGUAGES, interface, preferred, t, use, work_in
from .manage import LABELS, dump, say
from .model import Graph, SourceRole
from .project import FAILED, FOLDER, USAGE, CliError, find_map, find_project, language_at

if TYPE_CHECKING:
    from .embed import Embedder, VectorIndex
    from .store import Map

ABOUT = """\
把工作区变成 agent 能查询的知识图谱。

在工作区里依次运行 init、build，再用 install 接入 agent，或直接用 overview、search 查询。
查询命令会自动使用当前目录或上级目录的图谱。
"""
EPILOG = """\
常用流程：
  deepontology demo                 不用密钥，先看示例
  deepontology auth set deepseek    保存密钥，输入时不显示
  cd 工作区 && deepontology init    生成配置
  deepontology build --dry-run      看预计花费，不调用模型
  deepontology build                建图；以后重新运行只处理变化
  deepontology install claude-code  接入 agent
  deepontology overview "任务描述"   在终端里查询

每个命令前都可以加 -C 路径，表示在那个工作区里运行。
退出码：0 成功，1 出错，2 参数不对，3 还没有图谱，4 需要确认花费
"""


def _open(args: argparse.Namespace) -> Map:
    from .mcp_server import find_root
    from .store import Map

    m = Map(find_map(args.map), args.root)
    if args.root is None:
        m.root = find_root(m)
    return m


def _vector(m: Map, model: str | None) -> VectorIndex | None:
    from .mcp_server import vector_index

    embedder: Embedder | None = None
    if model:
        from .embed import EmbeddingUnavailable, FastEmbedder

        try:
            embedder = FastEmbedder(model)
        except EmbeddingUnavailable as error:
            say(t("语义检索不可用：{0}", error))
    return vector_index(m, embedder)


def _text(value: str) -> str:
    """Return an argument, or standard input for "-"."""
    return sys.stdin.read().strip() if value == "-" else value


# ----------------------------------------------------------------- queries


def _overview(args: argparse.Namespace) -> int:
    from .views import find_material, overview

    m, task = _open(args), _text(args.task)
    vector = _vector(m, args.model)
    text = overview(m, task, vector=vector)
    if not args.json:
        print(text, end="")
        return 0
    data: dict[str, Any] = {"task": task, "text": text}
    if task:
        found = find_material(m, task, vector)
        data["files"] = [{"path": p, "about": m.purpose(p)} for h in found.files for p in h.paths]
        data["folders"] = [{"path": f.path, "files": f.files} for f in found.folders]
        data["nodes"] = [
            {"id": i, "name": m.nodes[i].name, "summary": m.nodes[i].summary} for i in found.nodes
        ]
    dump(data)
    return 0


def _search(args: argparse.Namespace) -> int:
    from .search import search, search_files
    from .views import run_search

    m, query = _open(args), _text(args.query)
    vector = _vector(m, args.model)
    if not args.json:
        print(run_search(m, query, args.limit, vector=vector), end="")
        return 0
    result = search(m, query, args.limit, vector=vector)
    nodes = [h.target for h in result.hits if h.kind == "node"][:3]
    hits = []
    for h in result.hits:
        hit: dict[str, Any] = {"id": h.target, "kind": h.kind, "score": round(h.score, 4)}
        if h.kind == "node":
            hit["name"] = m.nodes[h.target].name
        elif h.kind == "edge":
            hit["name"] = m.edges[h.target].name
        else:
            hit["file"] = m.segments[h.target].source
        hit["notes"] = [{"id": n, "text": m.notes[n][1].text} for n in h.notes if n in m.notes]
        hits.append(hit)
    files = search_files(m, query, 8, vector=vector, nodes=nodes)
    dump(
        {
            "query": query,
            "direct": result.direct,
            "leads": [
                {"id": i, "text": m.notes[i][1].text, "owner": m.notes[i][0]} for i in result.leads
            ],
            "hits": hits,
            "files": [{"path": f.best, "score": round(f.score, 4)} for f in files],
        }
    )
    return 0


def _get(args: argparse.Namespace) -> int:
    from .ui import item
    from .views import get_view

    m = _open(args)
    # Agents write several IDs with commas, as in the MCP tool, or with spaces.
    ids = [i for i in re.split(r"[,，\s]+", " ".join(args.ids)) if i]
    if args.json:
        found = [item(m, m.former.get(i, i)) for i in ids]
        for ident, one in zip(ids, found, strict=True):
            if one is None:
                raise CliError(
                    t("没有这个节点、关系或文件：{0}", ident), t("用 deepontology search 查找")
                )
        dump(found[0] if len(found) == 1 else found)
        return 0
    print(get_view(m, ",".join(ids), args.with_text, about=args.about), end="")
    known = [i for i in ids if m.kind_of(m.former.get(i, i))]
    return 0 if known else FAILED


def _read(args: argparse.Namespace) -> int:
    from .files import read_target

    m = _open(args)
    print(read_target(m, args.target, args.page, args.sheet, args.sql), end="")
    return 0


# ------------------------------------------------------------ use the map


def _serve(args: argparse.Namespace) -> int:
    from .mcp_server import serve

    serve(find_map(args.map), args.root)
    return 0


def _run_ui(
    m: Map,
    args: argparse.Namespace,
    tasks: dict[str, Any] | None = None,
    questions: list[str] | None = None,
) -> int:
    from . import ui

    vector = _vector(m, None)
    try:
        httpd = ui.server(m, args.host, args.port or 8790, tasks, vector, questions)
    except OSError as error:
        if args.port:
            raise CliError(
                t("端口 {0} 不可用：{1}", args.port, error), t("换一个 --port")
            ) from error
        httpd = ui.server(m, args.host, 0, tasks, vector, questions)
    with httpd:
        address = f"http://{args.host}:{httpd.server_address[1]}/"
        print(address, flush=True)
        if not args.no_open and sys.stdout.isatty():
            say(t("按 Ctrl+C 停止"))
            webbrowser.open(address)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def _export(
    m: Map, output: Path, questions: list[str] | None, tasks: dict[str, Any] | None = None
) -> int:
    """Write the page with everything in it, for a browser without a server."""
    from . import ui

    page = ui.page(m, offline=True, tasks=tasks, questions=questions, vector=_vector(m, None))
    output.write_text(page, encoding="utf-8")
    print(output)
    return 0


def _ui(args: argparse.Namespace) -> int:
    m = _open(args)
    tasks = json.loads(args.tasks.read_text(encoding="utf-8")) if args.tasks else None
    if args.export:
        return _export(m, args.export, args.ask, tasks)
    return _run_ui(m, args, tasks, args.ask)


def _demo(args: argparse.Namespace) -> int:
    from .demo import prepare, questions
    from .project import MAP
    from .store import Map

    language = args.lang or interface()
    use(preferred(language))
    root = prepare(args.dir, language)
    path = root / FOLDER / MAP
    manage.add_vectors(path, download=False)
    say(t("示例在 {0}", root))
    say(t('也可以在终端里查询：cd "{0}" && deepontology overview "整理采购审批规定"', root))
    if args.export:
        return _export(Map(path, root), args.export, questions(language))
    if args.no_ui:
        print(path)
        return 0
    return _run_ui(Map(path, root), args, questions=questions(language))


def _install(args: argparse.Namespace) -> int:
    from .clients import CLIENTS, install, install_skill, skill_files, snippet

    if args.client is None:
        for c in CLIENTS.values():
            print(t("{0:<13}{1}：写入 {2}", c.key, c.title, c.path))
        print(t("{0:<13}教 agent 建图、查询和维护：写入 .claude/skills/", "skill"))
        say(t("Codex 等读取 .agents/skills/ 的客户端，加 --to agents"))
        return 0
    if args.client == "skill":
        if args.print:
            print(skill_files()["SKILL.md"], end="")
            return 0
        # Useful before there is a map: the skill also explains how to make one.
        project = find_project(Path.cwd())
        here = Path.home() if args.user else project.root if project else Path.cwd()
        done = install_skill(args.dir or here, args.to)
        say(t("agent 重新启动后会读到它"))
    else:
        client = CLIENTS[args.client]
        path = find_map(args.map)
        if args.print:
            print(snippet(client, path), end="")
            return 0
        done = install(client, args.dir or _home(path), path)
        if client.note:
            say(t(client.note))
    print(t("已写入 {0}", done))
    return 0


def _home(path: Path) -> Path:
    """Return the folder in which the agent will be started."""
    return path.parent.parent if path.parent.name == FOLDER else Path.cwd()


# ---------------------------------------------------------- building blocks


def _load_graph(path: Path) -> Graph:
    try:
        return Graph.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as error:
        raise CliError(t("图谱文档有误 {0}：\n{1}", path, error)) from error


def _check(args: argparse.Namespace) -> int:
    graph = _load_graph(args.graph)
    for line in graph.warnings():
        print(f"warning: {line}")
    print(f"ok: {len(graph.nodes)} nodes, {len(graph.edges)} edges")
    return 0


def _compile(args: argparse.Namespace) -> int:
    from .store import compile_graph

    report = compile_graph(_load_graph(args.graph), args.root, args.out)
    for title, lines in (
        ("warning", report.warnings),
        ("missing source", report.missing_sources),
        ("segment error", report.segment_errors),
    ):
        for line in lines:
            print(f"{title}: {line}")
    print(json.dumps({"output": str(report.output), **report.counts}, ensure_ascii=False))
    return FAILED if report.segment_errors else 0


def _models(args: argparse.Namespace) -> int:
    from .embed import EmbeddingUnavailable, describe_models, download_model

    if args.download:
        try:
            download_model(args.download, args.mirror)
        except EmbeddingUnavailable as error:
            raise CliError(str(error), t("需要代理时设置 https_proxy，或用 --mirror")) from error
    print(describe_models())
    return 0


def _embed(args: argparse.Namespace) -> int:
    from .embed import EmbeddingUnavailable, FastEmbedder, build_vectors, default_model
    from .store import Map

    path = find_map(args.map)
    Map(path).close()  # Tells the language, and with it the model.
    try:
        embedder = FastEmbedder(args.model or default_model())
        count = build_vectors(path, embedder)
    except EmbeddingUnavailable as error:
        raise CliError(str(error)) from error
    print(json.dumps({"map": str(path), "model": embedder.key, "units": count}))
    return 0


# ---------------------------------------------------------------- arguments


def _operator(args: argparse.Namespace) -> int:
    from .operator_commands import operator

    return operator(args)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="deepontology",
        description=t(ABOUT),
        epilog=t(EPILOG),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"deepontology {__version__}")
    parser.add_argument(
        "-C", dest="folder", type=Path, metavar=t("路径"), help=t("先进入这个工作区")
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar=t("命令"))

    def command(name: str, run: Callable[[argparse.Namespace], int], text: str) -> Any:
        p = sub.add_parser(name, help=text, description=text)
        p.set_defaults(run=run)
        return p

    def with_map(p: Any, *, root: bool = True) -> None:
        p.add_argument("-m", "--map", type=Path, help=t("图谱文件或工作区，默认自动查找"))
        if root:
            p.add_argument("--root", type=Path, help=t("工作区挪了位置时，指定新位置"))

    def with_json(p: Any) -> None:
        p.add_argument("--json", action="store_true", help=t("输出 JSON"))

    def with_server(p: Any) -> None:
        p.add_argument("--host", default="127.0.0.1", help=t("监听地址"))
        p.add_argument("--port", type=int, help=t("端口，默认 8790"))
        p.add_argument("--no-open", action="store_true", help=t("不自动打开浏览器"))

    p = command("demo", _demo, t("打开自带示例，不需要密钥"))
    p.add_argument("--dir", type=Path, help=t("示例放在哪里，默认在缓存目录"))
    p.add_argument("--no-ui", action="store_true", help=t("只准备示例并输出图谱路径"))
    p.add_argument("--export", type=Path, metavar="HTML", help=t("把示例导出成单个离线网页"))
    p.add_argument("--lang", choices=LANGUAGES, help=t("示例的语言，默认同界面"))
    with_server(p)

    p = command("init", manage.init, t("在工作区里生成配置"))
    p.add_argument("workspace", type=Path, nargs="?", default=Path("."))
    p.add_argument("--base-url", help=t("兼容 OpenAI 的接口地址，默认 DeepSeek"))
    p.add_argument("--model", help=t("模型名称"))
    p.add_argument("--api-key-env", default="DEEPSEEK_API_KEY", help=t("密钥的名称，不是密钥本身"))
    p.add_argument("--vision", action="store_true", help=t("模型能读图片"))
    p.add_argument("--no-model", action="store_true", help=t("不配置模型，只用全文索引"))
    p.add_argument("--lang", choices=LANGUAGES, help=t("图谱用的语言，默认按文件内容判断"))
    p.add_argument("--about", default="", help=t("用一两句话说明这个工作区"))
    p.add_argument("--focus", action="append", default=[], help=t("特别关心的内容，可以写多次"))
    p.add_argument("--skip", action="append", default=[], help=t("不需要的内容，可以写多次"))
    p.add_argument("--force", action="store_true", help=t("重写已有配置"))
    with_json(p)

    p = command("build", manage.build, t("建图，或更新变化的部分"))
    p.add_argument("workspace", type=Path, nargs="?", help=t("默认是当前所在的工作区"))
    p.add_argument("-y", "--yes", action="store_true", help=t("同意模型花费，不再询问"))
    p.add_argument("--max-tokens", type=int, metavar="N", help=t("预计超过 N 个 token 就停下"))
    p.add_argument("--no-model", action="store_true", help=t("不调用模型，在本机建全文和语义索引"))
    p.add_argument("--no-vector", action="store_true", help=t("不计算语义检索的向量"))
    p.add_argument("--dry-run", action="store_true", help=t("估算花费和工作量，不调用模型"))
    p.add_argument("--detach", action="store_true", help=t("在后台运行，用 status 看进度"))
    p.add_argument("--stop", action="store_true", help=t("停止正在运行的构建，已完成的保留"))
    p.add_argument("--plan", action="store_true", help=t("只看文件有哪些变化"))
    p.add_argument(
        "--until",
        choices=["groups", "cards", "skeleton", "plan", "graph"],
        default="graph",
        help=t("做到某一步停下，检查结果或花费"),
    )
    p.add_argument("--state", type=Path, help=t("构建目录，默认是工作区里的 {0}/", FOLDER))
    p.add_argument("--config", type=Path, help=t("配置文件，默认用构建目录里的 config.toml"))
    p.add_argument("--out", type=Path, help=t("图谱文件，默认放在构建目录"))
    p.add_argument("--jobs", type=int, help=t("解析文件的进程数"))
    p.add_argument("--rehash", action="store_true", help=t("重新核对所有文件的内容"))
    p.add_argument("--refresh-skeleton", action="store_true", help=t("重新确定业务域和核心实体"))
    with_json(p)

    p = command("auth", settings.auth, t("保存模型服务的密钥，所有工作区共用"))
    actions = p.add_subparsers(dest="action", required=True, metavar=t("操作"))
    q = actions.add_parser("set", help=t("保存密钥；输入时不显示"))
    q.add_argument("name", nargs="?", help=t("名称，例如 deepseek；默认用当前工作区配置里的"))
    q.add_argument("--from-file", type=Path, metavar=t("文件"), help=t("从文件读取"))
    q.add_argument("--stdin", action="store_true", help=t("从标准输入读取"))
    with_json(q)
    q = actions.add_parser("list", help=t("有哪些密钥，来自哪里；不显示内容"))
    with_json(q)
    q = actions.add_parser("remove", help=t("删除保存的密钥"))
    q.add_argument("name")
    with_json(q)

    p = command("config", settings.config, t("查看或修改工作区的配置"))
    actions = p.add_subparsers(dest="action", required=True, metavar=t("操作"))
    with_json(actions.add_parser("list", help=t("列出全部选项")))
    actions.add_parser("path", help=t("配置文件在哪里"))
    q = actions.add_parser("get", help=t("查看一项"))
    q.add_argument("key", metavar=t("名称"))
    q = actions.add_parser("set", help=t("修改一项或几项"))
    q.add_argument("pairs", nargs="+", metavar=t("名称 值"))
    with_json(q)
    q = actions.add_parser("add", help=t("往列表里加内容，例如 add guide.focus 审批权限"))
    q.add_argument("key", metavar=t("名称"))
    q.add_argument("values", nargs="+", metavar=t("值"))
    with_json(q)
    q = actions.add_parser("unset", help=t("恢复默认；写上值时只从列表里去掉它"))
    q.add_argument("key", metavar=t("名称"))
    q.add_argument("values", nargs="*", metavar=t("值"))
    with_json(q)

    p = command("rule", settings.rule, t("指定某些文件怎么处理，重新建图后生效"))
    actions = p.add_subparsers(dest="action", required=True, metavar=t("操作"))
    with_json(actions.add_parser("list", help=t("列出规则和匹配的文件数")))
    q = actions.add_parser("add", help=t("添加规则；后面的规则优先"))
    q.add_argument("match", nargs="+", metavar=t("匹配"), help=t('.gitignore 写法，例如 "法规/**"'))
    q.add_argument(
        "--read",
        choices=["auto", "full", "search", "ignore"],
        help=t("full 细读，search 只供搜索，ignore 不参与，auto 由程序判断"),
    )
    q.add_argument("--type", choices=get_args(SourceRole), help=t("文件类型，代替模型的判断"))
    q.add_argument(
        "--authority",
        choices=["official", "draft", "personal", "external", "unknown"],
        help=t("效力，代替模型的判断"),
    )
    q.add_argument("--note", help=t("文件里没写的事实，例如单位、一行代表什么"))
    q.add_argument(
        "--send",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=t("建图时是否发给模型；--no-send 只在本地建索引"),
    )
    with_json(q)
    q = actions.add_parser("remove", help=t("删除一条规则"))
    q.add_argument("number", type=int, help=t("rule list 里的编号"))
    with_json(q)

    p = command("files", settings.files, t("每份文件是怎么处理的，为什么"))
    p.add_argument("pattern", nargs="?", default="", help=t("文件夹、文件或 *.xlsx，默认全部"))
    p.add_argument("--only", choices=list(settings.LABELS), help=t("只看某一类"))
    p.add_argument("--all", action="store_true", help=t("不限制显示的数量"))
    with_json(p)

    p = command("operator", _operator, t("用自己的脚本或命令读取更多格式"))
    actions = p.add_subparsers(dest="action", required=True, metavar=t("操作"))
    with_json(actions.add_parser("list", help=t("有哪些算子，各读什么文件")))
    match = {"nargs": "+", "required": True, "metavar": t("匹配")}
    q = actions.add_parser("new", help=t("新建一个 Python 脚本算子，再填写内容"))
    q.add_argument("name", metavar=t("名称"))
    q.add_argument("--match", **match, help=t('.gitignore 写法，例如 "*.xmind"'))
    with_json(q)
    q = actions.add_parser("add", help=t("用一条命令把文件转成支持的格式"))
    q.add_argument("name", metavar=t("名称"))
    q.add_argument("--match", **match, help=t('.gitignore 写法，例如 "*.xmind"'))
    q.add_argument(
        "--command",
        dest="run_command",
        required=True,
        metavar=t("命令"),
        help=t("用 {input}、{output} 或 {outdir} 代表原文件、结果文件和结果目录"),
    )
    q.add_argument("--output", required=True, metavar=t("扩展名"), help=t("转成什么，例如 .docx"))
    q.add_argument("--timeout", type=float, metavar=t("秒"), help=t("每份文件最多运行多久"))
    with_json(q)
    q = actions.add_parser("test", help=t("运行算子并显示提取结果，不改动图谱，不调用模型"))
    q.add_argument("files", nargs="+", type=Path, metavar=t("文件"))
    q.add_argument("--name", metavar=t("名称"), help=t("用这个算子，默认按 match 选择"))
    with_json(q)
    q = actions.add_parser("trust", help=t("看过代码后，同意建图时运行它"))
    q.add_argument("names", nargs="*", metavar=t("名称"))
    q.add_argument("--all", action="store_true", help=t("同意全部算子"))
    with_json(q)

    p = command("status", manage.status, t("图谱里有什么，是否需要更新"))
    with_map(p, root=False)
    with_json(p)

    p = command("doctor", manage.doctor, t("检查安装、配置和模型服务"))
    p.add_argument("--config", type=Path, help=t("检查这份配置"))
    p.add_argument("--offline", action="store_true", help=t("不向模型发请求"))
    with_json(p)

    p = command("install", _install, t("接入 agent；不带参数时列出支持的客户端"))
    p.add_argument(
        "client",
        nargs="?",
        choices=["claude-code", "cursor", "vscode", "gemini", "codex", "skill"],
        metavar=t("客户端"),
    )
    p.add_argument("--dir", type=Path, help=t("写入哪个项目目录，默认是工作区"))
    p.add_argument("--print", action="store_true", help=t("只显示要写入的内容"))
    p.add_argument(
        "--to",
        choices=["claude", "agents"],
        default="claude",
        help=t("skill 写到哪里：claude 是 .claude/skills，agents 是 .agents/skills（Codex 等）"),
    )
    p.add_argument("--user", action="store_true", help=t("skill 装给当前用户，所有项目都能用"))
    with_map(p, root=False)

    p = command("overview", _overview, t("传入任务，列出可能要用的文件、注意事项和节点"))
    p.add_argument("task", nargs="?", default="", help=t("完整的任务描述；- 表示从标准输入读取"))
    p.add_argument("--model", help=t("用指定的语义模型查询"))
    with_map(p)
    with_json(p)

    p = command("search", _search, t("查一个具体问题"))
    p.add_argument("query", help=t("关键词或问题；- 表示从标准输入读取"))
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--model", help=t("用指定的语义模型查询"))
    with_map(p)
    with_json(p)

    p = command("get", _get, t("查看节点、关系或业务域，可以写几个 ID"))
    p.add_argument("ids", nargs="+", metavar="ID")
    p.add_argument("--about", default="", help=t("关心的问题，相关条目排在前面"))
    p.add_argument("--with-text", action="store_true", help=t("附上原文"))
    with_map(p)
    with_json(p)

    p = command("read", _read, t("读文件或段落"))
    p.add_argument("target", help=t("文件路径、段落 ID、文件夹或通配符"))
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--sheet", default="", help=t("按行显示这个工作表"))
    p.add_argument("--sql", default="", help=t("用 SQL 从表格里取数"))
    with_map(p)

    p = command("ui", _ui, t("在浏览器里查看图谱"))
    p.add_argument("--export", type=Path, metavar="HTML", help=t("导出单个离线网页，含全部原文"))
    p.add_argument(
        "--ask", action="append", metavar=t("问题"), help=t("首页列出的示例问题，可以写多次")
    )
    p.add_argument("--tasks", type=Path, metavar="JSON", help=t("同时显示评测题目"))
    with_server(p)
    with_map(p)

    p = command("conflicts", manage.conflicts, t("列出互相矛盾、等人裁定的说法"))
    p.add_argument("--all", action="store_true", help=t("也列出依据不足、可能有出入的"))
    with_map(p, root=False)
    with_json(p)

    p = command("fix", manage.fix, t("修正图谱，下次建图时生效"))
    actions = p.add_subparsers(dest="action", required=True, metavar=t("操作"))
    q = actions.add_parser("list", help=t("列出已有的修正"))
    with_map(q, root=False)
    with_json(q)
    q = actions.add_parser("undo", help=t("撤销一条修正"))
    q.add_argument("number", type=int, help=t("fix list 里的编号"))
    with_map(q, root=False)
    names = {
        "merge": (t("保留的节点"), t("并入的节点")),
        "separate": (t("节点"), t("另一个节点")),
        "rename": (t("节点"), t("新名称")),
        "drop": (t("节点"),),
        "wrong": (t("条目ID"),),
        "current": (t("文件"),),
        "prefer": (t("条目ID"),),
        "both": (t("冲突ID"),),
    }
    for kind in KINDS:
        q = actions.add_parser(kind, help=t(LABELS[kind]))
        q.add_argument("values", nargs=2 if kind in PAIRS else 1, metavar=names[kind])
        with_map(q, root=False)

    p = command("serve", _serve, t("运行 MCP 服务，由客户端启动"))
    with_map(p)

    p = command("embed", _embed, t("给图谱加上语义检索"))
    p.add_argument("--model", help=t("模型，见 models 命令"))
    with_map(p, root=False)

    p = command("models", _models, t("列出或下载语义模型"))
    p.add_argument("--download", metavar="KEY")
    p.add_argument("--mirror", help=t("下载地址模板，用 {file} 代表文件名"))

    p = command("check", _check, t("校验手写的图谱文档"))
    p.add_argument("graph", type=Path)

    p = command("compile", _compile, t("把图谱文档编译成图谱文件"))
    p.add_argument("graph", type=Path)
    p.add_argument("--root", type=Path, help=t("工作区目录，用来读取段落"))
    p.add_argument("--out", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    words = sys.argv[1:] if argv is None else argv
    place = words[words.index("-C") + 1] if "-C" in words[:-1] else "."
    language = language_at(find_project(Path(place).expanduser()))
    use(preferred(language))
    work_in(language or interface())
    args = _parser().parse_args(argv)
    try:
        if args.folder is not None:
            if not args.folder.expanduser().is_dir():
                raise CliError(t("不是文件夹：{0}", args.folder), code=USAGE)
            os.chdir(args.folder.expanduser())
        return int(args.run(args))
    except CliError as error:
        problem, hint, code = str(error), error.hint, error.code
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        # The reader, for example head, has seen enough.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except (OSError, ValueError, sqlite3.DatabaseError) as error:
        if os.environ.get("DEEPONTOLOGY_DEBUG"):
            raise
        problem, hint, code = str(error), t("设置 DEEPONTOLOGY_DEBUG=1 可以看到详细位置"), FAILED
    say(t("错误：{0}", problem))
    if hint:
        say(t("提示：{0}", hint))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
