"""Compare two complete latency.py runs made with the same instrumented driver."""

import csv
import json
import random
import statistics
import sys
from collections import defaultdict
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
    if any("vector_sql_n" in row for row in before.values()):
        fields += ("vector_sql_n",)
    if any("fts_sql_n" in row for row in before.values()):
        fields += ("fts_sql_n", "fts", "fresh_n", "fresh", "terms_n", "terms", "render")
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


def summarize(path):
    """Keep repetitions of the same question together in paired bootstrap draws."""
    groups = defaultdict(lambda: defaultdict(list))
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["kind"] != "first":
                group = groups[row["db"], row["method"], row["kind"]]
                group[row["i"]].append((float(row["before_wall"]), float(row["after_wall"])))

    def medians(blocks):
        pairs = [pair for block in blocks for pair in block]
        return statistics.median(a for a, _ in pairs), statistics.median(b for _, b in pairs)

    print("map tool kind before_ms after_ms reduction_pct low95 high95")
    for key, group in groups.items():
        blocks = list(group.values())
        before, after = medians(blocks)
        rng = random.Random(1)
        changes = []
        for _ in range(5000):
            a, b = medians(rng.choices(blocks, k=len(blocks)))
            changes.append(100 * (1 - b / a))
        changes.sort()
        print(
            *key,
            f"{before:.2f} {after:.2f} {100 * (1 - after / before):.1f}",
            f"{changes[125]:.1f} {changes[4874]:.1f}",
        )


if __name__ == "__main__":
    if sys.argv[1] == "--summary":
        summarize(Path(sys.argv[2]))
    else:
        compare(load(Path(sys.argv[1])), load(Path(sys.argv[2])))
