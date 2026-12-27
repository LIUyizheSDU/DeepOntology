"""Run both groups only while the model service is healthy, and redo pairs run while it was slow.

The rule uses timestamps, never results: a pair (task, repetition) is redone when the median model
waiting time of either of its two sessions exceeds --slow seconds.

usage: gate.py --tag T [--reps N] [--jobs N]
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import statistics as st
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import run
from common import HERE, Session, Settings, entries, is_subagent, transcripts

ROUNDS = 3


def median_wait(output: Path) -> float | None:
    """Median seconds between a request of the main session and the first piece of its answer."""
    waits: list[float] = []
    seen: set[str] = set()
    asked: float | None = None
    for f in transcripts(output):
        if is_subagent(f):
            continue
        for e in entries(f):
            if "timestamp" not in e:
                continue
            now = dt.datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).timestamp()
            if e.get("type") == "user":
                asked = now
            elif e.get("type") == "assistant" and asked and e["message"]["id"] not in seen:
                seen.add(e["message"]["id"])
                waits.append(now - asked)
    return st.median(waits) if waits else None


class Gate:
    """Lets sessions through one by one, seconds apart, and none while the service is slow."""

    def __init__(self, cfg: Settings, fast: float, patience: float) -> None:
        self.cfg, self.fast, self.patience = cfg, fast, patience
        self.closed = ""  # why no more sessions may start
        self.lock = threading.Lock()
        self.good_until = 0.0

    def probe(self, _: int = 0) -> float:
        """Seconds for a tiny request; 60 when it fails. A refused request closes the gate."""
        body = {
            "model": self.cfg.model,
            "stream": True,
            "messages": [{"role": "user", "content": "1+1=?"}],
            "max_tokens": 50,
        }
        headers = {
            "x-api-key": os.environ["WB_KEY"],
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        url = f"{self.cfg.probe_url}/v1/messages"
        start = time.time()
        try:
            request = urllib.request.Request(url, json.dumps(body).encode(), headers)
            with urllib.request.urlopen(request, timeout=60) as answer:
                answer.read()
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code not in (408, 409, 425, 429):
                self.closed = (
                    f"{url} refused the request: HTTP {e.code} {e.reason}. "
                    "Check the key, address and model."
                )
            return 60.0
        except OSError:
            return 60.0
        return time.time() - start

    def wait(self) -> None:
        with self.lock:
            start = time.time()
            while time.time() > self.good_until:
                if not self.closed:
                    with cf.ThreadPoolExecutor(3) as pool:
                        seconds = st.median(pool.map(self.probe, range(3)))
                    if seconds > self.fast and time.time() - start > self.patience * 60:
                        self.closed = (
                            "the model service stayed slow or unreachable "
                            f"for {self.patience:.0f} minutes"
                        )
                if self.closed:
                    raise SystemExit(self.closed)
                if seconds <= self.fast:
                    self.good_until = time.time() + 60
                    break
                say(f"等待模型服务恢复，探测 {seconds:.1f} 秒")
                time.sleep(90)
            time.sleep(4)


def say(*words: object) -> None:
    print(time.strftime("%H:%M:%S"), *words, flush=True)


def slow_pairs(
    cfg: Settings, tag: str, reps: int, ids: list[str], slow: float
) -> list[tuple[int, str]]:
    found = []
    for rep in range(1, reps + 1):
        for t in ids:
            waits = [median_wait(cfg.output(Session(g, rep, t, tag))) for g in cfg.groups]
            if any(w is not None and w > slow for w in waits):
                found.append((rep, t))
    return found


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--settings", type=Path, default=HERE / "settings.toml")
    p.add_argument("--tag", required=True)
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--jobs", type=int, default=30)
    p.add_argument("--slow", type=float, default=20.0)
    p.add_argument("--fast", type=float, default=10.0, help="probe time that counts as healthy")
    p.add_argument("--patience", type=float, default=120, help="minutes to wait for the service")
    p.add_argument("--list", action="store_true", help="only list the slow pairs")
    a = p.parse_args()
    cfg = Settings.load(a.settings)
    ids = cfg.ids()
    if a.list:
        print(slow_pairs(cfg, a.tag, a.reps, ids, a.slow))
        return
    run.set_keys(cfg)
    gate = Gate(cfg, a.fast, a.patience)
    gate.wait()  # a wrong key or address shows before any session starts

    def session(s: Session) -> str:
        if not run.finished(cfg, s):
            gate.wait()
        state = run.answer(cfg, s)
        return f"{s.group}_{s.rep} {s.task}: {state} | judge {run.judge(cfg, s)}"

    for _ in range(ROUNDS):
        pairs = slow_pairs(cfg, a.tag, a.reps, ids, a.slow)
        say("因服务过慢重做的配对", len(pairs), pairs)
        for rep, t in pairs:
            for g in cfg.groups:
                root = cfg.root(Session(g, rep, t, a.tag))
                if root.exists():
                    aside = cfg.work / "out" / f"{a.tag}_slow" / f"{g}_{rep}"
                    aside.mkdir(parents=True, exist_ok=True)
                    root.rename(aside / f"{t}.{time.time_ns()}")
        todo = [
            Session(g, r, t, a.tag) for r in range(1, a.reps + 1) for t in ids for g in cfg.groups
        ]
        with cf.ThreadPoolExecutor(a.jobs) as pool:
            for f in cf.as_completed([pool.submit(session, s) for s in todo]):
                say(f.result())
        if not slow_pairs(cfg, a.tag, a.reps, ids, a.slow):
            break
    say("结束，仍偏慢的配对", slow_pairs(cfg, a.tag, a.reps, ids, a.slow))


if __name__ == "__main__":
    main()
