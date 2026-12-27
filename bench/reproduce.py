"""Reproduce the results in the README with one command.

    python3 bench/reproduce.py                  recompute every number from the recorded sessions (seconds, no key)
    uv run python bench/reproduce.py --full     run the experiment again: download, build the map, answer, judge

The first form needs only Python 3.11+. It checks that all 316 sessions are in results/n2.json,
repeats the statistics, and fails when the README, its chart or the film shows anything else.
The second needs Docker, git and BENCH_API_KEY, asks before it spends tokens, and continues where
it stopped when started again. It fails when a session is missing or has no grade. One task first:

    uv run python bench/reproduce.py --full --tasks 160 --reps 1
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from common import HERE, NONE, Settings
from stats import compare

ROOT = HERE.parent
RECORDED = HERE / "results/n2.json"
ALL = (HERE / "tasks_ops79.txt").read_text(encoding="utf-8").split()
OFFICIAL = "https://github.com/OpenDataBox/Workspace-Bench"
COMMIT = "96cff9c883c2cac51ba96ddfa333b4f7acb307e3"
HUB = "https://huggingface.co"
TASKS = ("Workspace-Bench/Workspace-Bench", "3491f9eb611eaf3bd6753048d94e0e049c07ad30")
FILES = ("Workspace-Bench/Workspace-Bench-Workspaces", "e245d63bfa20cfdb708cd8e78145ffb087155857")
PERSONA = "OperationsManager_Workdir"
#: The archive holds five workspaces. Ours comes first, so its head and its directory are enough.
ARCHIVE, HEAD, TAIL = 18_861_940_415, 774_000_000, 5_000_000
PIECE = 8_000_000
MODEL = "deepseek-v4.1-flash-1214"
EMBEDDING = "bge-small-zh"


def say(*words: object) -> None:
    print(time.strftime("%H:%M:%S"), *words, flush=True)


# ---------------------------------------------------------------- the numbers


def measure(saved: Path, ids: list[str], reps: int) -> dict[str, Any]:
    """The comparison of stats.py, only for a run with every session present and graded."""
    data = json.loads(saved.read_text(encoding="utf-8"))
    rows = data["R"]
    graph = next((x["c"] for x in rows if x["c"] != NONE), "map")
    want = Counter((c, r, t) for c in (NONE, graph) for r in range(1, reps + 1) for t in ids)
    have = Counter((x["c"], x["r"], x["t"]) for x in rows)
    if data.get("bad") or have != want:
        for x in data.get("bad", []):
            print("  no result:", x["c"], x["r"], x["t"], x["err"])
        raise SystemExit(
            f"{saved}: {have.total()} of {want.total()} sessions have a result. "
            "A full run fills the gaps when the same command is started again."
        )
    with contextlib.redirect_stdout(io.StringIO()):
        found = compare(rows, graph)
    return {**found["S"]["全部"], "groups": (found["P"][NONE], found["P"][graph])}


def signed(value: float, digits: int = 1) -> str:
    return f"{value:+.{digits}f}".replace("-", "−")


def lines(m: dict[str, Any], lang: str) -> list[tuple[str, str, str, str]]:
    """Label, files only, files + map, change: as the README shows them."""
    en = lang == "en"
    ok, tokens, seconds, requests = m["ok"], m["tot"], m["sec"], m["req"]
    many = (lambda v: f"{v / 100:.2f} M") if en else (lambda v: f"{v:.0f} 万")
    unit = " s" if en else " 秒"
    label = (
        ("Time per task", "Tokens per task", "Model requests per task", "Rubric items met")
        if en
        else ("每题用时", "每题 token", "每题模型请求数", "评分细则达成率")
    )  # fmt: skip
    return [
        (label[0], f"{seconds[0]:,.0f}{unit}", f"{seconds[1]:,.0f}{unit}", f"{signed(seconds[2] * 100)}%"),
        (label[1], many(tokens[0]), many(tokens[1]), f"{signed(tokens[2] * 100)}%"),
        (label[2], f"{requests[0]:.1f}", f"{requests[1]:.1f}", f"{signed(requests[2] * 100)}%"),
        (label[3], f"{ok[0]:.1%}", f"{ok[1]:.1%}", f"{signed(ok[2] * 100)} {'points' if en else '个百分点'}"),
    ]  # fmt: skip


def shown(m: dict[str, Any], lang: str) -> dict[Path, list[str]]:
    """What the README, its chart and the film have to contain."""
    en, rows = lang == "en", lines(m, lang)
    reps = m["groups"][0]["sessions"] // m["n"]
    head = (
        f"| {m['n']} tasks × {reps} runs | Files only | With DeepOntology | Change |"
        if en
        else f"| {m['n']} 题，每题各跑 {reps} 遍 | 只有文件 | 加上 DeepOntology | 变化 |"
    )
    table = [head, "| --- | ---: | ---: | ---: |", *(f"| {a} | {b} | **{c}** | {d} |" for a, b, c, d in rows)]  # fmt: skip
    drawn = [rows[0], rows[1], rows[3]]
    join = "{} from {} to {}, {}." if en else "{}从 {} 到 {}，{}。"
    pictures = ROOT / "docs/assets"
    return {
        ROOT / ("README.md" if en else "README.zh-CN.md"): [
            "\n".join(table),
            (" " if en else "").join(join.format(*r) for r in drawn),
            f"{sum(g['sessions'] for g in m['groups'])}",
        ],
        pictures / f"results-{lang}.svg": [
            part for r in drawn for part in (*(f">{v}<" for v in r[:3]), f">{r[3].split()[0]}")
        ],
        pictures / "film/copy.js": [json.dumps(r, ensure_ascii=False) for r in drawn],
    }


def show(m: dict[str, Any]) -> None:
    print(
        f"\n{m['n']} task{'s' * (m['n'] > 1)}, {sum(g['sessions'] for g in m['groups'])} sessions\n"
    )
    print(f"{'':<40}{'files only':>12}{'files + map':>14}{'change':>14}{'95% interval':>20}")
    for key, (label, a, b, change) in zip(("sec", "tot", "req", "ok"), lines(m, "en"), strict=True):
        low, high = (signed(v * 100) for v in m[key][3:])
        print(f"{label:<40}{a:>12}{b:>14}{change:>14}{f'{low} … {high}':>20}")
    print()


def replay() -> int:
    """Recompute the results from the recorded sessions and compare what we show with them."""
    m = measure(RECORDED, ALL, 2)
    show(m)
    wrong = 0
    for lang in ("en", "zh"):
        for path, expected in shown(m, lang).items():
            text = "".join(path.read_text(encoding="utf-8").split())  # spacing may differ
            missing = [part for part in expected if "".join(part.split()) not in text]
            wrong += len(missing)
            print(f"{path.relative_to(ROOT)} ({lang}): {'DIFFERENT' if missing else 'matches'}")
            for part in missing:
                print("  expected", part)
    return min(wrong, 1)


# ---------------------------------------------------------------- the whole experiment


def sh(*command: str | Path, cwd: Path | None = None) -> None:
    say("$", *command)
    if code := subprocess.run([str(c) for c in command], cwd=cwd).returncode:
        raise SystemExit(f"stopped: the step above ended with exit code {code}")


def fetch(url: str, first: int | None = None, last: int | None = None) -> bytes:
    """A file, or a range of bytes of it, with a few attempts."""
    want = None if first is None or last is None else last - first + 1
    for attempt in range(8):
        request = urllib.request.Request(url, headers={"User-Agent": "deepontology-bench"})
        if want is not None:
            request.add_header("Range", f"bytes={first}-{last}")
        try:
            with urllib.request.urlopen(request, timeout=120) as answer:
                if want is not None and answer.status != 206:
                    raise OSError("the server ignores ranges")
                data: bytes = answer.read()
            if want is None or len(data) == want:
                return data
        except OSError as e:
            if attempt == 7:
                raise SystemExit(f"download failed: {url}: {e}") from e
        time.sleep(2**attempt)
    raise SystemExit(f"download failed: {url}")


def link(repo: tuple[str, str], path: str) -> str:
    return f"{HUB}/datasets/{repo[0]}/resolve/{repo[1]}/{urllib.parse.quote(path)}"


def official(folder: Path) -> None:
    """The official runner at the commit we used, plus one line that connects the MCP server."""
    if not (folder / ".git").exists():
        sh("git", "init", "-q", folder)
    runner = folder / "evaluation/baselines/ClaudeCode.js"
    if not runner.exists() or "WB_MCP" not in runner.read_text(encoding="utf-8"):
        sh("git", "fetch", "-q", "--depth", "1", OFFICIAL, COMMIT, cwd=folder)
        sh("git", "checkout", "-q", COMMIT, cwd=folder)
        sh("git", "apply", HERE / "mcp.patch", cwd=folder)


def images(folder: Path, image: str) -> None:
    def known(name: str) -> bool:
        return not subprocess.run(
            ["docker", "image", "inspect", name], capture_output=True
        ).returncode

    base, evaluation = "workspace-bench:local", folder / "evaluation"
    if not known(base):
        sh(
            "docker",
            "build",
            "--network",
            "host",
            "-f",
            evaluation / "docker/Dockerfile",
            "-t",
            base,
            folder,
        )
    if not (evaluation / "node_modules").is_dir():
        npm = ("npm", "install", "--no-audit", "--no-fund", "--prefix", "/w/evaluation")
        sh(
            "docker",
            "run",
            "--rm",
            "--network",
            "host",
            "-v",
            f"{folder}:/w",
            "-w",
            "/w/evaluation",
            base,
            *npm,
        )
    if not known(image):
        sh("docker", "build", "--network", "host", "-t", image, HERE)


def download_tasks(folder: Path, ids: list[str]) -> None:
    def files(task: str) -> list[tuple[str, Path, int]]:
        where = f"{HUB}/api/datasets/{TASKS[0]}/tree/{TASKS[1]}/task_clean_cn/{task}?recursive=true"
        found = [f for f in json.loads(fetch(where)) if f["type"] == "file"]
        return [(f["path"], folder / f["path"].split("/", 1)[1], f["size"]) for f in found]

    def save(job: tuple[str, Path, int]) -> None:
        path, target, size = job
        if ".." in Path(path).parts:
            raise SystemExit(f"unexpected path: {path}")
        if not target.exists() or target.stat().st_size != size:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(fetch(link(TASKS, path)))

    done = folder.parent / "tasks_done"
    done.mkdir(parents=True, exist_ok=True)
    ids = [t for t in ids if not (done / t).exists()]
    with cf.ThreadPoolExecutor(8) as pool:
        for task, jobs in zip(ids, pool.map(files, ids), strict=True):
            list(pool.map(save, jobs))
            (done / task).touch()


def download_workspace(folder: Path) -> Path:
    """Only the part of the 19 GB archive that holds our workspace, about 0.8 GB."""
    target = folder / PERSONA
    if target.is_dir():
        return target
    archive, pieces = folder / "filesys_cn.part.zip", folder / "pieces"
    pieces.mkdir(parents=True, exist_ok=True)
    starts = [*range(0, HEAD, PIECE), ARCHIVE - TAIL]
    with archive.open("r+b" if archive.exists() else "w+b") as f:
        f.truncate(ARCHIVE)  # sparse: the middle takes no space

    def piece(start: int) -> None:
        if (pieces / str(start)).exists():
            return
        end = ARCHIVE if start == ARCHIVE - TAIL else min(start + PIECE, HEAD)
        data = fetch(link(FILES, "filesys_cn.zip"), start, end - 1)
        with archive.open("r+b") as f:
            f.seek(start)
            f.write(data)
        (pieces / str(start)).touch()

    with cf.ThreadPoolExecutor(8) as pool:
        for n, _ in enumerate(pool.map(piece, starts), 1):
            if n % 10 == 0 or n == len(starts):
                say(f"workspace {n}/{len(starts)}")
    fresh = folder / "extracting"
    shutil.rmtree(fresh, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:  # checks every file against its checksum
        z.extractall(fresh, [n for n in z.namelist() if n.startswith(f"{PERSONA}/")])
    (fresh / PERSONA).rename(target)
    shutil.rmtree(fresh)
    shutil.rmtree(pieces)
    archive.unlink()
    return target


def build_map(a: argparse.Namespace, work: Path, workspace: Path) -> Path:
    if a.map:
        return Path(a.map).resolve()
    state = work / f"map-{a.build_model}"
    if not (state / "map.sqlite").exists():
        state.mkdir(parents=True, exist_ok=True)
        config = state / "config.toml"
        config.write_text(
            f'[models.default]\nbase_url = "{a.build_url}"\nmodel = "{a.build_model}"\n'
            f'api_key_env = "{build_key()}"\nvision = true\nconcurrency = {a.jobs}\n',
            encoding="utf-8",
        )
        sh(sys.executable, "-m", "deepontology", "build", workspace, "--state", state, "--config", config, "--yes")  # fmt: skip
    return state / "map.sqlite"


def build_key() -> str:
    return "BUILD_API_KEY" if os.environ.get("BUILD_API_KEY") else "BENCH_API_KEY"


def check_map(path: Path) -> None:
    """Every session searches by meaning as well, so the vectors and their model must be there."""
    from deepontology.embed import VectorIndex, download_model, missing_files
    from deepontology.store import Map

    if missing_files(EMBEDDING):
        download_model(EMBEDDING)
    index = VectorIndex(Map(path))
    if index.model != EMBEDDING or not index.search("审批", k=1):
        raise SystemExit(
            f"{path} has no working {EMBEDDING} vectors ({index.reason or index.model}). "
            f"Add them: uv run deepontology embed --map {path} --model {EMBEDDING}"
        )


def label(a: argparse.Namespace, map_path: Path, workspace: Path) -> str:
    """Sessions of different models, maps or workspaces never share a folder."""
    with map_path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return "run-" + hashlib.sha256(f"{a.model} {digest} {workspace}".encode()).hexdigest()[:10]


def configure(a: argparse.Namespace, work: Path, ids: list[str], **paths: Path) -> Path:
    (work / "tasks.txt").write_text("\n".join(ids) + "\n", encoding="utf-8")
    values: dict[str, Any] = {
        "work": work / "sessions", "task_ids": work / "tasks.txt", "code": ROOT / "src", **paths,
        "graph_group": "map", "embedding": EMBEDDING, "model": a.model, "base_url": a.base_url,
        "probe_url": a.probe_url or a.base_url, "key_env": "BENCH_API_KEY", "network": a.network, "image": a.image,
        "bare_request": 21400 if a.model == MODEL else 0,
    }  # fmt: skip
    text = "".join(
        f"{k} = {json.dumps(v if isinstance(v, int) else str(v), ensure_ascii=False)}\n"
        for k, v in values.items()
    )
    (work / "settings.toml").write_text(text, encoding="utf-8")
    Settings.load(work / "settings.toml")
    return work / "settings.toml"


def agree(a: argparse.Namespace, sessions: int) -> None:
    print(
        f"\nAnswer and grade: {sessions} sessions at about 2.9 M tokens each, plus grading"
        f"\n                  {a.model} at {a.base_url}"
    )
    if a.map:
        print(f"Map:              {a.map}")
    elif not (a.dir / f"map-{a.build_model}/map.sqlite").exists():
        print(
            "Build the map:    about 49 M tokens, once"
            f"\n                  {a.build_model} at {a.build_url}, key from {build_key()}"
        )
    print(f"Folder:           {a.dir}\n")
    if a.yes:
        return
    if not sys.stdin.isatty() or input("Continue? [y/N] ").strip().lower() != "y":
        raise SystemExit("Nothing was started. Add --yes to skip this question.")


def full(a: argparse.Namespace) -> int:
    for tool in ("docker", "git"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} is not installed")
    if not os.environ.get("BENCH_API_KEY"):
        raise SystemExit(
            "Set the key of the model service in the environment variable BENCH_API_KEY."
        )
    a.dir = work = a.dir.resolve()
    ids = list(dict.fromkeys(a.tasks.replace(",", " ").split())) if a.tasks else ALL
    if unknown := [t for t in ids if t not in ALL]:
        raise SystemExit(f"not among the 79 tasks in tasks_ops79.txt: {', '.join(unknown)}")
    if a.map and not Path(a.map).is_file():
        raise SystemExit(f"no such map: {a.map}")
    agree(a, 2 * a.reps * len(ids))
    checkout, data = work / "official", work / "data"
    data.mkdir(parents=True, exist_ok=True)
    say("1/5 official runner and images")
    official(checkout)
    images(checkout, a.image)
    say("2/5 tasks and workspace")
    download_tasks(data / "tasks", ids)
    workspace = Path(a.workspace).resolve() if a.workspace else download_workspace(data)
    say("3/5 map")
    built = build_map(a, work, workspace)
    check_map(built)
    tag = label(a, built, workspace)
    settings = configure(a, work, ids, official=checkout, tasks=data / "tasks", workspace=workspace, map=built)  # fmt: skip
    say("4/5 sessions of both groups, then grading")
    sh(sys.executable, HERE / "run.py", "prepare", "--settings", settings)
    sh(sys.executable, HERE / "gate.py", "--settings", settings, "--tag", tag, "--reps", str(a.reps), "--jobs", str(a.jobs))  # fmt: skip
    say("5/5 comparison")
    result = work / "result.json"
    reps = ",".join(str(r) for r in range(1, a.reps + 1))
    sh(sys.executable, HERE / "stats.py", "--settings", settings, "--tag", tag, "--reps", reps, "--json", result)  # fmt: skip
    again = measure(result, ids, a.reps)
    print("\nRecorded run:")
    show(measure(RECORDED, ALL, 2))
    print("This run:")
    show(again)
    say("every session is in", work / "sessions/out" / tag)
    return 0


def count(value: str) -> int:
    if not value.isdigit() or int(value) < 1:
        raise argparse.ArgumentTypeError("needs a whole number above zero")
    return int(value)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    p.add_argument("--full", action="store_true", help="run the whole experiment again")
    p.add_argument("--tasks", help="comma-separated task ids; default: all 79")
    p.add_argument("--reps", type=count, default=2, help="runs per task and group")
    p.add_argument("--jobs", type=count, default=16, help="sessions at the same time")
    p.add_argument(
        "--dir", type=Path, default=ROOT / ".local/reproduce", help="where everything is kept"
    )
    p.add_argument("--model", default=MODEL, help="answers and grades")
    p.add_argument("--build-model", help="builds the map; default: the same model")
    p.add_argument(
        "--base-url",
        default="https://api.deepseek.com/anthropic",
        help="Anthropic-compatible, answers and grades",
    )
    p.add_argument(
        "--probe-url",
        help="the same service as seen from this machine, if that differs from the containers",
    )
    p.add_argument(
        "--build-url",
        default="https://api.deepseek.com",
        help="OpenAI-compatible, builds the map; its key may be given in BUILD_API_KEY",
    )
    p.add_argument("--map", help="use this finished map instead of building one")
    p.add_argument("--workspace", help="use this copy of the workspace instead of downloading it")
    p.add_argument("--network", default="bridge", help="docker network of the sessions")
    p.add_argument("--image", default="workspace-bench-kg:local")
    p.add_argument("-y", "--yes", action="store_true", help="agree to the cost")
    a = p.parse_args()
    a.build_model = a.build_model or a.model
    return full(a) if a.full else replay()


if __name__ == "__main__":
    sys.exit(main())
