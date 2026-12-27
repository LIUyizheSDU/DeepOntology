"""We may only show benchmark numbers that follow from a complete set of recorded sessions."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "bench"


def test_shown_numbers_match_the_records() -> None:
    done = subprocess.run(
        [sys.executable, str(BENCH / "reproduce.py")], capture_output=True, text=True
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count(": matches") == 6


@pytest.mark.parametrize("kind", ["missing", "repeated", "failed"])
def test_incomplete_runs_are_refused(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(BENCH))
    reproduce = importlib.import_module("reproduce")
    data = json.loads(reproduce.RECORDED.read_text(encoding="utf-8"))
    row = data["R"][0]
    if kind != "repeated":
        data["R"].pop(0)
    if kind == "repeated":
        data["R"].append(row)
    if kind == "failed":
        data["bad"] = [{"c": row["c"], "r": row["r"], "t": row["t"], "err": "not judged"}]
    saved = tmp_path / "result.json"
    saved.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit, match="sessions have a result"):
        reproduce.measure(saved, reproduce.ALL, 2)
