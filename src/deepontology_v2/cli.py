"""Command line: check, compile, embed, inspect, browse and serve a knowledge map."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import ValidationError

from .model import Graph

if TYPE_CHECKING:
    from .embed import Embedder, VectorIndex
    from .store import Map


def _load_graph(path: Path) -> Graph:
    try:
        return Graph.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as error:
        raise SystemExit(f"invalid graph {path}:\n{error}") from error


def _vector(map_path: Path, root: Path | None, model: str | None) -> tuple[Map, VectorIndex | None]:
    from .mcp_server import vector_index
    from .store import Map

    m = Map(map_path, root)
    embedder: Embedder | None = None
    if model:
        from .embed import EmbeddingUnavailable, FastEmbedder

        try:
            embedder = FastEmbedder(model)
        except EmbeddingUnavailable as error:
            print(f"warning: {error}", file=sys.stderr)
    return m, vector_index(m, embedder)


def _build(args: argparse.Namespace) -> int:
    """Build the knowledge graph of a workspace and compile the map."""
    import asyncio
    import tomllib

    from .build.config import Config, ConfigError
    from .build.enrich import enrich, report_lines
    from .build.llm import LLM, LLMError
    from .build.pipeline import build, evidence_graph, summary, take_inventory, write_report
    from .build.state import State
    from .build.work import BuildStopped
    from .store import compile_graph

    root: Path = args.workspace.resolve()
    folder: Path = args.state.resolve()
    if not root.is_dir():
        raise SystemExit(f"not a directory: {root}")
    if folder == root or root in folder.parents:
        raise SystemExit("--state must be outside the workspace, or the build would read itself")
    try:
        config = Config.load(args.config)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise SystemExit(f"cannot use config {args.config}: {error}") from error

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    state = State(folder)
    try:
        if args.plan:
            _, changes = take_inventory(root, state, config, rehash=args.rehash)
            plan = {"changes": changes.counts(), "excluded": changes.excluded}
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 0
        result = build(root, state, config, workers=args.jobs, rehash=args.rehash, progress=say)
        graph = evidence_graph(result, root.name)
        lines: list[str] = []
        more: dict[str, object] = {}
        if config.models and not args.no_model:
            done = asyncio.run(
                enrich(
                    root,
                    state,
                    config,
                    LLM(config, state),
                    result,
                    root.name,
                    until=args.until,
                    refresh_skeleton=args.refresh_skeleton,
                    say=say,
                )
            )
            graph, more, lines = done.graph, done.stats, report_lines(done)
        else:
            say("没有配置模型，只建立全文索引")
    except (BuildStopped, ConfigError, LLMError) as error:
        raise SystemExit(str(error)) from error
    finally:
        state.close()
    report = write_report(result, folder, lines)
    stats = {**summary(result), **more}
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
    say("正在编译地图")
    output = args.out or folder / "map.sqlite"
    compiled = compile_graph(graph, root, output)
    for line in compiled.segment_errors:
        say(f"segment error: {line}")
    shown = {**stats, "report": str(report), "map": str(output)}
    print(json.dumps(shown, ensure_ascii=False, indent=2))
    return 0


def _llm_check(path: Path) -> int:
    """Send one tiny request per configured model."""
    import asyncio

    from .build.config import Config, ConfigError
    from .build.llm import LLM, LLMError
    from .build.schemas import Verdicts

    config = Config.load(path)
    material = {
        "待核验": "编号 c1\n结论：金额超过 5 万元需总经理审批\n引句：超过 5 万元的由总经理审批"
    }

    async def check() -> int:
        from openai import OpenAIError

        failed = 0
        for role in config.models:
            llm = LLM(config.model_copy(update={"models": {"default": config.models[role]}}))
            name = f"{role} ({config.models[role].model})"
            try:
                answer = await llm.run("verify", material, Verdicts)
                print(f"{name}: ok, {answer.results[0].verdict if answer.results else 'empty'}")
            except (ConfigError, LLMError, OpenAIError) as error:
                failed += 1
                print(f"{name}: {error}")
        return failed

    if not config.models:
        raise SystemExit("no models configured")
    return 1 if asyncio.run(check()) else 0


def main(argv: list[str] | None = None) -> int:
    """Run the deepontology-v2 command line."""
    parser = argparse.ArgumentParser(prog="deepontology-v2", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build", help="build or update the knowledge map of a workspace")
    p.add_argument("workspace", type=Path)
    p.add_argument("--state", type=Path, required=True, help="build directory to keep and reuse")
    p.add_argument("--config", type=Path, help="TOML file with scan rules and models")
    p.add_argument(
        "--out", type=Path, help="map file, by default map.sqlite in the build directory"
    )
    p.add_argument("--jobs", type=int, help="parser processes")
    p.add_argument("--rehash", action="store_true", help="hash all files, not only touched ones")
    p.add_argument("--plan", action="store_true", help="only show what changed")
    p.add_argument("--no-model", action="store_true", help="only build the full-text index")
    p.add_argument(
        "--until",
        choices=["groups", "skeleton", "plan", "graph"],
        default="graph",
        help="stop after a model step to check its result or the expected cost",
    )
    p.add_argument(
        "--refresh-skeleton", action="store_true", help="choose domains and core entities again"
    )

    p = sub.add_parser("llm-check", help="send one small request to each configured model")
    p.add_argument("config", type=Path)

    p = sub.add_parser("check", help="validate a graph document and list warnings")
    p.add_argument("graph", type=Path)

    p = sub.add_parser("compile", help="compile a graph document into a map")
    p.add_argument("graph", type=Path)
    p.add_argument("--root", type=Path, help="workspace root for segment locators")
    p.add_argument("--out", type=Path, required=True, help="output .sqlite file")

    p = sub.add_parser("embed", help="add a vector index to a compiled map")
    p.add_argument("map", type=Path)
    p.add_argument("--model", default=None, help="model key, see the models command")

    p = sub.add_parser("models", help="list embedding models, optionally download one")
    p.add_argument("--download", metavar="KEY", help="download a model by key")
    p.add_argument("--mirror", help="URL template with {file} overriding the built-in mirrors")

    p = sub.add_parser("ui", help="browse a map: ontology above, source files below")
    p.add_argument("map", type=Path)
    p.add_argument("--root", type=Path, help="override the workspace root")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8790)
    p.add_argument("--tasks", type=Path, metavar="JSON", help="also show benchmark tasks")
    p.add_argument(
        "--export",
        type=Path,
        metavar="HTML",
        help="write one offline page and exit; it holds all texts",
    )

    for name, help_text in (
        ("overview", "print the workspace overview"),
        ("search", "search nodes, relations and segments"),
        ("get", "show a node, relation or domain"),
        ("read", "read a file or a segment"),
        ("serve", "run the read-only MCP server over stdio"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("map", type=Path)
        p.add_argument("--root", type=Path, help="override the workspace root")
        if name == "overview":
            p.add_argument("--task", default="")
        if name == "search":
            p.add_argument("query")
            p.add_argument("--limit", type=int, default=10)
        if name == "get":
            p.add_argument("id")
            p.add_argument("--with-text", action="store_true")
        if name == "read":
            p.add_argument("target", help="path of a workspace file, or a segment ID")
            p.add_argument("--page", type=int, default=1)
            p.add_argument("--sheet", default="", help="show this worksheet row by row")
            p.add_argument("--sql", default="", help="query the tables of a workbook")
        if name in {"overview", "search"}:
            p.add_argument("--model", default=None, help="query with this embedding model")

    args = parser.parse_args(argv)

    if args.command == "build":
        return _build(args)

    if args.command == "llm-check":
        return _llm_check(args.config)

    if args.command == "check":
        graph = _load_graph(args.graph)
        for line in graph.warnings():
            print(f"warning: {line}")
        print(f"ok: {len(graph.nodes)} nodes, {len(graph.edges)} edges")
        return 0

    if args.command == "compile":
        from .store import compile_graph

        graph = _load_graph(args.graph)
        report = compile_graph(graph, args.root, args.out)
        for line in report.warnings:
            print(f"warning: {line}")
        for line in report.missing_sources:
            print(f"missing source: {line}")
        for line in report.segment_errors:
            print(f"segment error: {line}")
        print(json.dumps({"output": str(report.output), **report.counts}, ensure_ascii=False))
        return 1 if report.segment_errors else 0

    if args.command == "models":
        from .embed import describe_models, download_model

        if args.download:
            download_model(args.download, args.mirror)
        print(describe_models())
        return 0

    if args.command == "embed":
        from .embed import DEFAULT_MODEL, FastEmbedder, build_vectors

        embedder = FastEmbedder(args.model or DEFAULT_MODEL)
        count = build_vectors(args.map, embedder)
        print(json.dumps({"map": str(args.map), "model": embedder.key, "units": count}))
        return 0

    if args.command == "serve":
        from .mcp_server import serve

        serve(args.map, args.root)
        return 0

    if args.command == "ui":
        from . import ui
        from .store import Map

        m = Map(args.map, args.root)
        tasks = json.loads(args.tasks.read_text(encoding="utf-8")) if args.tasks else None
        if args.export:
            args.export.write_text(ui.page(m, offline=True, tasks=tasks), encoding="utf-8")
            print(args.export)
            return 0
        with ui.server(m, args.host, args.port, tasks) as httpd:
            print(f"http://{args.host}:{httpd.server_address[1]}/", flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
        return 0

    from .files import read_target
    from .views import get_view, overview, run_search

    if args.command in {"overview", "search"}:
        m, vector = _vector(args.map, args.root, args.model)
        if args.command == "overview":
            print(overview(m, args.task, vector=vector), end="")
        else:
            print(run_search(m, args.query, args.limit, vector=vector), end="")
        return 0

    from .store import Map

    m = Map(args.map, args.root)
    if args.command == "get":
        print(get_view(m, args.id, args.with_text), end="")
    else:
        print(read_target(m, args.target, args.page, args.sheet, args.sql), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
