"""Compare the graph group with the group without a graph, task by task.

Every task counts once: its repetitions are averaged first. Ranges are 95% paired bootstrap ranges
over tasks (4,000 resamples, fixed seed).

usage: stats.py --tag T [--reps 1,2] [--json FILE]     read sessions from the work folder
       stats.py --from results/n2.json                 recompute from saved per-session numbers
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import random
import statistics as st
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from common import (
    HERE,
    NONE,
    Session,
    Settings,
    blocks,
    entries,
    is_subagent,
    result_text,
    tokens,
    transcripts,
)

Row = dict[str, Any]
#: key in a row, label, divisor
MEASURES = (
    ("tot", "总 token（万）", 1e4),
    ("new", "未命中缓存的输入（万）", 1e4),
    ("hit", "命中缓存的输入（万）", 1e4),
    ("out", "输出（万）", 1e4),
    ("sec", "用时（秒）", 1),
    ("req", "请求数", 1),
)


def tool_name(name: str) -> str:
    short = name.split("__")[-1]
    return f"kg:{short}" if "deepontology" in name else short


def read_session(output: Path, group: str, rep: int, task: str) -> Row:
    """Score, tokens, time and tool use of one session, or an "err" entry."""
    row: Row = {"c": group, "r": rep, "t": task}
    if not (output / "agent.json").exists():
        return {**row, "err": "no agent.json"}
    usage: dict[str, tuple[int, int, int]] = {}
    calls: Counter[str] = Counter()
    graph_ids: set[str] = set()
    compactions = largest = too_long = graph_chars = 0
    for f in transcripts(output):
        main = not is_subagent(f)
        for e in entries(f):
            compactions += e.get("subtype") == "compact_boundary"
            for b in blocks(e):
                if main and b.get("type") == "tool_result" and b.get("tool_use_id") in graph_ids:
                    graph_chars += len(result_text(b))
            if e.get("type") != "assistant":
                continue
            # One request spans several entries with the same id; the last one has the final counts.
            usage[e["message"]["id"]] = used = tokens(e)
            if main:
                largest = max(largest, used[0] + used[1])
                text = "".join(b.get("text", "") for b in blocks(e))
                too_long = too_long or int("Prompt is too long" in text[:200])
            for b in blocks(e):
                if b.get("type") == "tool_use":
                    calls[tool_name(b["name"])] += 1
                    if "deepontology" in b["name"]:
                        graph_ids.add(b["id"])
    made = output / "output"
    agent = json.loads((output / "agent.json").read_text(encoding="utf-8"))
    new, hit, out = (sum(u[i] for u in usage.values()) for i in range(3))
    row |= {
        "new": new,
        "hit": hit,
        "out": out,
        "tot": new + hit + out,
        "sec": agent["durationMs"] / 1000,
        "req": len(usage),
        "comp": compactions,
        "maxctx": largest,
        "long": too_long,
        "gchars": graph_chars,
        "files": sum(p.is_file() for p in made.rglob("*")) if made.is_dir() else 0,
        "calls": dict(calls),
    }
    judged = list(output.glob("rubrics_judge--*"))
    if not judged:
        return {**row, "err": "not judged"}
    try:
        j = json.loads(judged[0].read_text(encoding="utf-8"))
    except ValueError:
        return {**row, "err": "grade cut short"}
    passed, total = j["summary"]["passed"], j["summary"]["total"]
    if not total or j["judge"].get("error"):
        return {**row, "err": f"judge: {str(j['judge'].get('error'))[:80]}"}
    return {**row, "ok": passed / total, "p": passed, "n": total}


def bootstrap(f: Callable[[list[str]], float], tasks: list[str]) -> tuple[float, float]:
    values = sorted(f(random.choices(tasks, k=len(tasks))) for _ in range(4000))
    return values[100], values[3899]


def compare(rows: list[Row], graph: str) -> dict[str, Any]:
    """Print the comparison and return the numbers."""
    random.seed(1)
    cells: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for x in rows:
        cells[x["t"], x["c"]].append(x)
    tasks = sorted({t for t, _ in cells if (t, NONE) in cells and (t, graph) in cells}, key=int)
    if not tasks:
        raise SystemExit("no task has a graded session in both groups")
    keys = ("ok", *(k for k, _, _ in MEASURES))
    mean = {(t, c, k): st.mean(x[k] for x in v) for (t, c), v in cells.items() for k in keys}

    def table(tasks: list[str], name: str) -> dict[str, Any]:
        def gain(q: list[str]) -> float:
            return st.mean(mean[t, graph, "ok"] - mean[t, NONE, "ok"] for t in q)

        low, high = bootstrap(gain, tasks)
        a, b = (st.mean(mean[t, c, "ok"] for t in tasks) for c in (NONE, graph))
        found: dict[str, Any] = {"n": len(tasks), "ok": [a, b, gain(tasks), low, high]}
        print(f"== {name}：{len(tasks)} 题")
        print(
            f"通过率：无图谱 {a:.1%}，图谱 {b:.1%}，"
            f"差 {gain(tasks) * 100:+.1f} 点 [{low * 100:+.1f}, {high * 100:+.1f}]"
        )
        for key, label, unit in MEASURES:

            def change(q: list[str], key: str = key) -> float:
                return sum(mean[t, graph, key] for t in q) / sum(mean[t, NONE, key] for t in q) - 1

            low, high = bootstrap(change, tasks)
            a, b = (st.mean(mean[t, c, key] for t in tasks) / unit for c in (NONE, graph))
            found[key] = [a, b, change(tasks), low, high]
            print(
                f"{label}：无图谱 {a:.1f}，图谱 {b:.1f}，"
                f"变化 {change(tasks):+.1%} [{low:+.1%}, {high:+.1%}]"
            )
        return found

    solvable = [t for t in tasks if max(mean[t, NONE, "ok"], mean[t, graph, "ok"]) > 0.1]
    tables = {"全部": table(tasks, "全部")}
    if solvable:
        tables["去掉两组都≤10%的题"] = table(solvable, "去掉两组都≤10%的题")
    groups = {}
    for c in (NONE, graph):
        mine = [x for x in rows if x["c"] == c]
        calls = sum((Counter(x["calls"]) for x in mine), Counter[str]())
        groups[c] = {
            "sessions": len(mine),
            "timeout": sum(x["sec"] >= 1990 for x in mine),
            "nofile": sum(x["files"] == 0 for x in mine),
            "zero": sum(x["ok"] == 0 for x in mine),
            "comp": sum(x["comp"] > 0 for x in mine),
            "long": sum(x.get("long", 0) for x in mine),
            "gchars": round(st.mean(x.get("gchars", 0) for x in mine)),
            "calls": {k: round(v / len(mine), 2) for k, v in calls.most_common(14)},
        }
        print(c, groups[c])
    gains = [mean[t, graph, "ok"] - mean[t, NONE, "ok"] for t in tasks]
    better, worse = sum(g > 1e-9 for g in gains), sum(g < -1e-9 for g in gains)
    print(f"图谱更好 {better} 题，相同 {len(gains) - better - worse} 题，更差 {worse} 题")
    return {"S": tables, "P": groups}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--settings", type=Path, default=HERE / "settings.toml")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--tag")
    source.add_argument("--from", dest="saved", type=Path)
    p.add_argument("--reps", default="1,2")
    p.add_argument("--json", type=Path, help="save per-session numbers and the comparison")
    a = p.parse_args()
    if a.saved:
        rows = json.loads(a.saved.read_text(encoding="utf-8"))["R"]
        bad: list[Row] = []
        graph = next(x["c"] for x in rows if x["c"] != NONE)
    else:
        cfg = Settings.load(a.settings)
        graph = cfg.graph_group
        reps = [int(r) for r in a.reps.split(",")]
        sessions = [Session(g, r, t, a.tag) for g in cfg.groups for r in reps for t in cfg.ids()]
        jobs = [(cfg.output(s), s.group, s.rep, s.task) for s in sessions]
        with cf.ProcessPoolExecutor() as pool:
            found = list(pool.map(read_session, *zip(*jobs, strict=True), chunksize=4))
        rows, bad = [x for x in found if "err" not in x], [x for x in found if "err" in x]
        print("会话", len(found), "无效", [(x["c"], x["r"], x["t"], x["err"]) for x in bad])
    result = compare(rows, graph)
    if a.json:
        a.json.write_text(json.dumps({**result, "R": rows, "bad": bad}, ensure_ascii=False))


if __name__ == "__main__":
    main()
