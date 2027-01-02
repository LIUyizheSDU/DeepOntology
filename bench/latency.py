"""Profile the real DeepOntology stdio tools. Usage: python bench/latency.py MAP_DIR > run.jsonl"""

import hashlib
import json
import sys
import time
from pathlib import Path

clock = time.perf_counter


def serve(db, log, source):
    # Keep timers in this child process. No query text or timings enter tool responses.
    sys.path.insert(0, source)
    start = clock()
    from deepontology import cli, mcp_server, views
    from deepontology.embed import FastEmbedder, VectorIndex
    from deepontology.store import Map
    from deepontology.text import Tokenizer

    stats = {"imports": (clock() - start) * 1000}

    def count_sql(statement):
        if "FROM vec v " in statement and "embedding MATCH" in statement:
            stats["vector_sql_n"] = stats.get("vector_sql_n", 0) + 1
        if "ORDER BY bm25(fts," in statement:
            stats["fts_sql_n"] = stats.get("fts_sql_n", 0) + 1

    def wrap(obj, attr, key, emit=False):
        fn = getattr(obj, attr)

        def timed(*args, **kwargs):
            if attr in ("search", "fts"):
                db = args[0].map.db if attr == "search" else args[0].db
                db.set_trace_callback(count_sql)
            t = clock()
            try:
                result = fn(*args, **kwargs)
            finally:
                if attr in ("search", "fts"):
                    db.set_trace_callback(None)
            stats[key] = stats.get(key, 0) + (clock() - t) * 1000
            stats[key + "_n"] = stats.get(key + "_n", 0) + 1
            if attr == "search" and args[0].status != "ready":
                raise RuntimeError(args[0].reason)
            if emit:
                with log.open("a", encoding="utf8") as f:
                    print(json.dumps(stats), file=f)
                stats.clear()
            return result

        setattr(obj, attr, timed)

    for obj, attr, key in [
        (Map, "__init__", "map"),
        (VectorIndex, "__init__", "attach"),
        (FastEmbedder, "__init__", "model"),
        (FastEmbedder, "passages", "encode"),
        (FastEmbedder, "query", "inline_encode"),
        (VectorIndex, "search", "vector"),
        (Map, "fts", "fts"),
        (Map, "_source_stale", "fresh"),
        (Tokenizer, "query_terms", "terms"),
        (views, "render_search", "render"),
        (views, "find_material", "material"),
    ]:
        wrap(obj, attr, key)
    wrap(mcp_server, "run_search", "tool", True)
    wrap(mcp_server, "overview", "tool", True)
    sys.argv = ["deepontology", "serve", "--map", str(db)]
    raise SystemExit(cli.main())


def queries():
    yield "search", "first", "紧急采购要在几天内补齐手续？"
    for tool in ("search", "overview"):
        for topic in ("预算", "合同", "采购", "付款", "销售", "退货"):
            text = (
                f"{topic}审批复核需要几个工作日？"
                if tool == "search"
                else f"核对{topic}流程的审批制度和变更要求。"
            )
            yield tool, "new", text
            yield tool, "repeat", text
    for i in range(3):
        text = "".join(
            f"请核对第{i}组{topic}的审批制度及变更要求，找出审批人、金额门槛和办理期限，"
            "列出原始制度文件与例外条件，核对是否有修订记录。"
            for topic in ("预算", "采购", "销售", "退货", "合同", "物流")
        )
        yield "overview", "long", text
        yield "overview", "repeat_long", text


async def run(db, rep, source, output):
    import tempfile

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "timing.jsonl"
        server = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(__file__).resolve()), "--server", str(db), str(log), str(source)],
        )
        start = clock()
        async with stdio_client(server) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            init = (clock() - start) * 1000
            for i, (tool, kind, query) in enumerate(queries()):
                args = {"query" if tool == "search" else "task": query}
                t = clock()
                response = await client.call_tool(tool, args)
                wall = (clock() - t) * 1000
                if response.isError:
                    raise RuntimeError(response.content)
                stats = json.loads(log.read_text(encoding="utf8").splitlines()[i])
                if bool(stats.get("vector_n")) != db.stem.endswith("-on"):
                    raise RuntimeError("unexpected vector status")
                stats["other"] = wall - stats["tool"]
                if tool == "overview":
                    stats["render"] = stats["tool"] - stats["material"]
                stats["knn"] = (
                    stats.get("vector", 0) - stats.get("model", 0) - stats.get("inline_encode", 0)
                )
                stats["sha256"] = hashlib.sha256(response.content[0].text.encode()).hexdigest()
                stats.update(db=db.stem, rep=rep, i=i, method=tool, kind=kind, wall=wall)
                if not i:
                    stats["init"] = init
                print(
                    json.dumps(
                        {k: round(v, 4) if isinstance(v, float) else v for k, v in stats.items()}
                    ),
                    file=output,
                    flush=True,
                )


async def main(folder, baseline=None):
    current = Path(__file__).resolve().parents[1] / "src"
    if baseline:
        baseline = Path(baseline).resolve()
        if not (baseline / "deepontology/embed.py").is_file() or baseline == current:
            raise ValueError("Expected the baseline checkout's src directory")
        (folder / "paired").mkdir()
    for rep in range(3):
        for name in ("demo", "medium"):
            for mode in ("on", "off") if rep % 2 else ("off", "on"):
                db = folder / f"{name}-{mode}.sqlite"
                if baseline is None:
                    await run(db, rep, current, sys.stdout)
                else:
                    for label in ("after", "before") if rep % 2 else ("before", "after"):
                        source = baseline if label == "before" else current
                        with (folder / "paired" / f"{label}.jsonl").open("a", encoding="utf8") as f:
                            await run(db, rep, source, f)


if __name__ == "__main__":
    if sys.argv[1] == "--server":
        serve(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        import asyncio

        asyncio.run(main(Path(sys.argv[1]).resolve(), *sys.argv[2:]))
