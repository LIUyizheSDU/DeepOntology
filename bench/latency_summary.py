"""Summarize a complete sequential latency run. Times are in milliseconds."""

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from latency import queries


def summarize(path):
    groups = defaultdict(list)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]
    expected = {
        (db, rep, i, method, kind)
        for db in ("demo-off", "demo-on", "medium-off", "medium-on")
        for rep in range(3)
        for i, (method, kind, _) in enumerate(queries())
    }
    for row in rows:
        key = (row["db"], row["rep"], row["i"], row["method"], row["kind"])
        if key not in expected or bool(row.get("vector_n")) != row["db"].endswith("-on"):
            raise ValueError(f"Unexpected sample or vector state {key}")
        expected.remove(key)
        if row["i"] == 0:
            row["total"] = row["wall"] + row["init"]
        groups[row["db"], row["method"], row["kind"]].append(row)
    if expected:
        raise ValueError(f"Missing {len(expected)} samples")
    for (db, method, kind), group in groups.items():
        keys = (
            "init imports map attach terms model wall total"
            if kind == "first"
            else "wall tool other encode knn fts fresh terms vector_n encode_n"
        )
        result = {k: round(statistics.median(r.get(k, 0) for r in group), 2) for k in keys.split()}
        wall = sorted(r["wall"] for r in group)
        result["wall_p95"] = round(wall[math.ceil(0.95 * len(wall)) - 1], 2)
        result["wall_range"] = [round(wall[0], 2), round(wall[-1], 2)]
        print(db, method, kind, len(group), result)


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
