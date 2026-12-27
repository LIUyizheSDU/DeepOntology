"""Run official Workspace-Bench tasks with and without a graph, then judge them.

Prompts, harness, limits and judge are the official ones. This script starts the containers itself
because the official launcher needs a checkout at /workspace, and it hands the MCP server to the
harness through WB_MCP (see mcp.patch).

usage: run.py prepare|run|judge|all|report [--tag T] [--reps N] [--jobs N] [--tasks 1,2]
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from common import HERE, LABEL, NONE, Session, Settings, blocks, entries, tokens, transcripts

BENCH = "/workspace/Workspace-Bench"
EVAL = f"{BENCH}/evaluation"
FILES = "filesys/yunying_standard"
TIME_LIMIT = 2000.0
ATTEMPTS = 4
HINT = (
    "工作区已建好知识图谱，可通过 MCP 工具 deepontology 查询。"
    "开始时先调用一次 overview 并传入完整任务，找到相关的文件和规定；"
    "缺规定、口径或数据位置时再用 search。最终以原始文件为准完成任务。\n"
)
Mount = tuple[Path, str, str]


def prepare(cfg: Settings, ids: list[str]) -> None:
    """Write the task copies and one run configuration per group and task."""
    evaluation = cfg.official / "evaluation"
    sys.path.insert(0, str(evaluation / "scripts"))
    import yaml
    from download_hf_assets import _normalize_task_meta
    from run_isolated_benchmark import _agent_visible_metadata

    for name in ("tasks", "tasks_lite", FILES, "output"):  # mount points inside the checkout
        (evaluation / name).mkdir(parents=True, exist_ok=True)
    (cfg.work / "empty").mkdir(parents=True, exist_ok=True)
    kinds = ("raw_work_dir", "standard_work_dir", "work_dir")
    fs_map = json.dumps({k: {"运营人员": FILES} for k in kinds}, ensure_ascii=False)
    for t in ids:
        full, view = cfg.work / "tasks_full" / t, cfg.work / "tasks_view" / t / t
        if not full.exists():
            shutil.rmtree(view, ignore_errors=True)
            fresh = (
                cfg.work / "preparing" / t
            )  # renamed at the end, so an interruption leaves no half task
            shutil.rmtree(fresh, ignore_errors=True)
            shutil.copytree(cfg.tasks / t, fresh)
            meta = json.loads((fresh / "metadata.json").read_text(encoding="utf-8"))
            _normalize_task_meta(meta, task_id=t, expected_language="cn")
            meta["__metadata_path"] = f"{EVAL}/tasks/{t}/metadata.json"
            write_json(fresh / "metadata.json", meta)
            shutil.copytree(cfg.tasks / t, view)
            # The agent never sees the rubrics.
            write_json(view / "metadata.json", _agent_visible_metadata(meta))
            full.parent.mkdir(parents=True, exist_ok=True)
            fresh.rename(full)
        for group in cfg.groups:
            folder = cfg.work / "cfg" / f"{group}_{t}"
            folder.mkdir(parents=True, exist_ok=True)
            run = yaml.safe_dump(run_config(cfg, group, t), allow_unicode=True, sort_keys=False)
            (folder / "run.yaml").write_text(run, encoding="utf-8")
            (folder / "fs_map.json").write_text(fs_map, encoding="utf-8")


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def run_config(cfg: Settings, group: str, task: str) -> dict[str, Any]:
    """Configuration for the official harness; the groups differ only in name and hint."""
    return {
        "agent_name": "ClaudeCode",
        "model_name": "flash",
        "run_name": group,
        "task_path": f"{EVAL}/tasks",
        "output_dir": "/out",
        "fs_map_file": "/cfg/fs_map.json",
        "prompt_language": "auto",
        "prompt_head": None,
        "prompt_tail": None,
        "prompt_head_by_language": {"en": None, "cn": None if group == NONE else HINT},
        "prompt_tail_by_language": {"en": None, "cn": None},
        "timeout_sec": TIME_LIMIT,
        "task_target_output_dir": "model_output",
        "task_parallel": True,
        "task_parallel_workers": 1,
        "task_workdir_cleanup": "failed",
        "task_isolation": "container",
        "task_resources": {"cpus": "2", "memory_mb": 8192, "pids": 512, "storage_mb": 20480},
        "eval_while_running": False,
        "eval_yaml": "runs/judge.yaml",
        "api_provider": {
            "provider_type": "anthropic",
            "baseUrl": cfg.base_url,
            "model": cfg.model,
            "apiKey": "${WB_KEY}",
        },
        "task_ids": [task],
    }


def docker(
    cfg: Settings,
    name: str,
    mounts: list[Mount],
    env: dict[str, str],
    command: list[str],
    log: Path,
    limit: int,
) -> int:
    """Run a command in a fresh read-only container and return its exit code."""
    args = ["docker", "run", "--rm", "--init", "--name", name, "--network", cfg.network]
    args += ["--cpus", "2", "--memory", "8g", "--pids-limit", "512", "--cap-drop", "ALL"]
    args += ["--security-opt", "no-new-privileges", "--read-only"]
    args += ["--tmpfs", "/tmp:rw,size=8g,mode=1777", "-w", EVAL]
    # Keys are passed by name, so they never show up in the process list.
    args += ["-e", "WB_KEY", "-e", "JUDGE_API_KEY"]
    args += ["-e", "HOME=/tmp/home", "-e", "PYTHONDONTWRITEBYTECODE=1"]
    for key, value in env.items():
        args += ["-e", f"{key}={value}"]
    for source, target, mode in mounts:
        args += ["-v", f"{source}:{target}:{mode}"]
    with log.open("w") as f:
        try:
            done = subprocess.run(
                [*args, cfg.image, *command], stdout=f, stderr=subprocess.STDOUT, timeout=limit
            )
            return done.returncode
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            return 124


def graph_access(cfg: Settings) -> tuple[list[Mount], dict[str, str]]:
    """Mounts and environment that give the agent the read-only MCP server."""
    cache = Path(os.environ.get("DEEPONTOLOGY_CACHE", "~/.cache/deepontology")).expanduser()
    model = f"models/{cfg.embedding}"
    server = {
        "type": "stdio",
        "command": "/opt/kg/venv/bin/python",
        "args": ["-m", "deepontology.cli", "serve", "--map", "/opt/kg/map.sqlite"],
        "env": {
            "PYTHONPATH": "/opt/kg/src",
            "PYTHONUTF8": "1",
            "HOME": "/tmp/kg",
            "DEEPONTOLOGY_CACHE": "/opt/kg/cache",
            "TMPDIR": "/tmp",
        },
    }
    mounts = [
        (cfg.code, "/opt/kg/src", "ro"),
        (cfg.map, "/opt/kg/map.sqlite", "ro"),
        (cache / model, f"/opt/kg/cache/{model}", "ro"),
    ]
    return mounts, {"WB_MCP": json.dumps({"deepontology": server})}


def attempt(cfg: Settings, s: Session) -> int:
    """Run the agent once; the original workspace is mounted read-only for both groups."""
    root, output = cfg.root(s), cfg.output(s)
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    mounts: list[Mount] = [
        (cfg.official, BENCH, "ro"),
        (cfg.work / "tasks_view" / s.task, f"{EVAL}/tasks", "ro"),
        (cfg.work / "empty", f"{EVAL}/tasks_lite", "ro"),
        (cfg.workspace, f"{EVAL}/{FILES}", "ro"),
        (cfg.work / "cfg" / f"{s.group}_{s.task}", "/cfg", "ro"),
        (root, "/out", "rw"),
    ]
    env: dict[str, str] = {}
    if s.group != NONE:
        extra, env = graph_access(cfg)
        mounts += extra
    command = ["python3", "-u", "src/task_container_entry.py"]
    command += ["--run-config", "/cfg/run.yaml", "--task-id", s.task]
    name = f"dobench-{s.tag}-{s.group}{s.rep}-{s.task}"
    code = docker(cfg, name, mounts, env, command, root / "run.log", 2200)
    if output.is_dir():
        shutil.copy(cfg.work / "tasks_full" / s.task / "metadata.json", output / "metadata.json")
    return code


def cut_off(output: Path) -> bool:
    """True when the endpoint ended the session in the middle of an answer.

    Such an answer says end_turn, yet reports no output tokens; it holds nothing or half a sentence.
    """
    files = transcripts(output)
    last: dict[str, Any] | None = None
    for f in files:
        for e in entries(f):
            if e.get("type") == "assistant" and not e.get("isSidechain"):
                last = e
    if last is None:
        return bool(files)
    return (last.get("message") or {}).get("stop_reason") == "end_turn" and not tokens(last)[2]


def lost_input(output: Path, smallest: int) -> bool:
    """True when a request of the main session reached the model without the conversation."""
    return any(
        0 < sum(tokens(e)[:2]) < smallest
        for f in transcripts(output)
        for e in entries(f)
        if e.get("type") == "assistant" and not e.get("isSidechain")
    )


def broken(cfg: Settings, s: Session) -> bool:
    """Endpoint faults only; a bad answer is never a reason to run a session again."""
    output = cfg.output(s)
    return cut_off(output) or lost_input(output, cfg.bare_request)


def finished(cfg: Settings, s: Session) -> bool:
    return (cfg.output(s) / "agent.json").exists() and not broken(cfg, s)


def answer(cfg: Settings, s: Session) -> str:
    """Run a session unless a sound one exists; repeat it after an endpoint fault."""
    if finished(cfg, s):
        return "kept"
    for n in range(1, ATTEMPTS + 1):
        code = attempt(cfg, s)
        if n == ATTEMPTS or not broken(cfg, s):
            break
        root = cfg.root(s)
        aside = root.with_name(f"{s.task}.cut{n}")
        shutil.rmtree(aside, ignore_errors=True)
        root.rename(aside)
    return f"exit {code}, attempts {n}"


def graded(output: Path) -> bool:
    """True when the judge finished; a grade cut short or with an error does not count."""
    try:
        j = json.loads(next(output.glob("rubrics_judge--*")).read_text(encoding="utf-8"))
        return bool(j["summary"]["total"]) and not j["judge"].get("error")
    except (StopIteration, ValueError, KeyError):
        return False


def judge(cfg: Settings, s: Session) -> str:
    """Score a session with the official judge."""
    if graded(cfg.output(s)):
        return "kept"
    for old in cfg.output(s).glob("rubrics_judge--*"):
        old.unlink()
    root = cfg.root(s)
    mounts: list[Mount] = [
        (cfg.official, BENCH, "ro"),
        (cfg.work / "tasks_full", f"{EVAL}/tasks", "ro"),
        (root, "/out", "rw"),
    ]
    env = {"JUDGE_MODEL": cfg.model, "JUDGE_BASE_URL": cfg.base_url}
    command = ["python3", "-u", "src/agent_as_a_judge.py"]
    command += ["--task-dir", f"/out/{LABEL}--{s.group}/{s.task}", "--eval-yaml", "runs/judge.yaml"]
    name = f"dobench-judge-{s.tag}-{s.group}{s.rep}-{s.task}"
    return f"exit {docker(cfg, name, mounts, env, command, root / 'judge.log', 3600)}"


def report(cfg: Settings, sessions: list[Session]) -> None:
    """Print passed/total per task, and the totals per group and repetition."""
    columns = list(dict.fromkeys((s.group, s.rep) for s in sessions))
    rows: dict[str, dict[tuple[str, int], str]] = defaultdict(dict)
    totals: dict[tuple[str, int], list[tuple[int, int]]] = defaultdict(list)
    for s in sessions:
        cell = "-"
        for f in list(cfg.output(s).glob("rubrics_judge--*"))[:1]:
            j = json.loads(f.read_text(encoding="utf-8"))
            passed, total = j["summary"]["passed"], j["summary"]["total"]
            cell = f"{passed}/{total}" + ("!" if j["judge"].get("error") else "")
            totals[s.group, s.rep].append((passed, total))
        rows[s.task][s.group, s.rep] = cell
    print("题号", *(f"{g}_{r}" for g, r in columns), sep="\t")
    for task, cells in rows.items():
        print(task, *(cells[c] for c in columns), sep="\t")
    for (group, rep), values in totals.items():
        passed, total = sum(p for p, _ in values), sum(n for _, n in values)
        mean = sum(p / n for p, n in values if n) / len(values)
        print(
            f"{group}_{rep}：评分条 {passed}/{total} = {passed / total:.1%}，"
            f"按题平均 {mean:.1%}，{len(values)} 题"
        )


def tools(cfg: Settings, s: Session) -> int:
    """Number of graph tool calls in a session; a quick check that the server was reachable."""
    return sum(
        b.get("type") == "tool_use" and "deepontology" in b["name"]
        for f in transcripts(cfg.output(s))
        for e in entries(f)
        for b in blocks(e)
    )


def set_keys(cfg: Settings) -> None:
    key = os.environ.get(cfg.key_env)
    if not key:
        raise SystemExit(f"set the API key in the environment variable {cfg.key_env}")
    os.environ["WB_KEY"] = os.environ["JUDGE_API_KEY"] = key


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=["prepare", "run", "judge", "all", "report"])
    p.add_argument("--settings", type=Path, default=HERE / "settings.toml")
    p.add_argument("--tag", default="r1", help="name of this run; results go to out/<tag>")
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--tasks", help="comma-separated task ids; default: the list in the settings")
    p.add_argument("--groups", help="comma-separated; default: both")
    a = p.parse_args()
    cfg = Settings.load(a.settings)
    ids = a.tasks.split(",") if a.tasks else cfg.ids()
    groups = a.groups.split(",") if a.groups else cfg.groups
    if a.what == "prepare":
        prepare(cfg, ids)
        print("prepared", len(ids))
        return
    # Both groups of a task run next to each other, so slow phases of the service hit both.
    sessions = [Session(g, r, t, a.tag) for r in range(1, a.reps + 1) for t in ids for g in groups]
    if a.what == "report":
        report(cfg, sessions)
        return
    set_keys(cfg)

    def work(s: Session) -> str:
        state = answer(cfg, s) if a.what in ("run", "all") else ""
        if a.what in ("judge", "all"):
            state += f" | judge {judge(cfg, s)}"
        used = "" if s.group == NONE else f" | graph calls {tools(cfg, s)}"
        return f"{s.group}_{s.rep} {s.task}: {state}{used}"

    with cf.ThreadPoolExecutor(a.jobs) as pool:
        for f in cf.as_completed([pool.submit(work, s) for s in sessions]):
            print(time.strftime("%H:%M:%S"), f.result(), flush=True)


if __name__ == "__main__":
    main()
