"""Compare two complete latency.py runs made with the same instrumented driver."""

import csv
import json
import sys
from pathlib import Path

from latency import queries


def load(path):
    rows = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        row = json.loads(line)
        key = row["db"], row["rep"], row["i"], row["method"], row["kind"]
        if key in rows or bool(row.get("vector_n")) != row["db"].endswith("-on"):
            raise ValueError(f"Duplicate sample or invalid vector state: {key}")
        rows[key] = row
    return rows


def compare(before, after):
    expected = [
        (db, r, i, method, kind)
        for db in ("demo-off", "demo-on", "medium-off", "medium-on")
        for r in range(3)
        for i, (method, kind, _) in enumerate(queries())
    ]
    if set(before) != set(expected) or set(after) != set(expected):
        raise ValueError("Incomplete runs")
    fields = ("wall", "encode_n", "encode", "vector_n", "knn")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "db",
            "rep",
            "i",
            "method",
            "kind",
            "sha256",
            *(f"{side}_{field}" for side in ("before", "after") for field in fields),
        ]
    )
    for key in expected:
        old, new = before[key], after[key]
        if old["sha256"] != new["sha256"]:
            raise ValueError(f"Response changed: {key}")
        writer.writerow(
            [*key, old["sha256"], *(row.get(f, 0) for row in (old, new) for f in fields)]
        )


if __name__ == "__main__":
    compare(load(Path(sys.argv[1])), load(Path(sys.argv[2])))
