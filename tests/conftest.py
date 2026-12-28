"""Shared fixtures: the fictional procurement example compiled into a map."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from deepontology import i18n, manage
from deepontology.build import pipeline
from deepontology.cli import main
from deepontology.model import Graph
from deepontology.project import MAP_VARIABLE
from deepontology.store import Map, compile_graph

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "procurement"


@pytest.fixture
def graph_data() -> dict[str, Any]:
    """Return the example graph as a mutable dictionary."""
    data: dict[str, Any] = json.loads((EXAMPLE / "graph.json").read_text(encoding="utf-8"))
    return data


@pytest.fixture
def graph(graph_data: dict[str, Any]) -> Graph:
    """Return the validated example graph."""
    return Graph.model_validate(graph_data)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Copy the example workspace so tests may modify files."""
    target = tmp_path / "workspace"
    shutil.copytree(EXAMPLE / "workspace", target)
    return target


@pytest.fixture
def map_path(graph: Graph, workspace: Path, tmp_path: Path) -> Path:
    """Compile the example into a map file."""
    out = tmp_path / "map.sqlite"
    report = compile_graph(graph, workspace, out)
    assert not report.segment_errors
    return out


@pytest.fixture
def m(map_path: Path) -> Iterator[Map]:
    """Open the compiled example map."""
    opened = Map(map_path)
    yield opened
    opened.close()


@pytest.fixture(autouse=True)
def own_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the saved keys of whoever runs the tests out of them."""
    monkeypatch.setenv("DEEPONTOLOGY_HOME", str(tmp_path / "user"))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def chinese(monkeypatch: pytest.MonkeyPatch) -> None:
    """Most examples are Chinese, and too short to tell their language from."""
    monkeypatch.setenv(i18n.VARIABLE, "zh")
    i18n.use("zh")
    i18n.work_in("zh")
    for module in (pipeline, manage):
        monkeypatch.setattr(module, "language_of_files", lambda root, paths: "zh")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A small workspace with a map made without a model; the current folder is inside it."""
    monkeypatch.delenv(MAP_VARIABLE, raising=False)
    root = tmp_path / "work"
    (root / "制度").mkdir(parents=True)
    (root / "制度" / "采购办法.md").write_text(
        "# 采购办法\n\n## 审批\n\n超过 5 万元的采购由总经理审批。\n", encoding="utf-8"
    )
    monkeypatch.chdir(root)
    assert main(["init", "--no-model"]) == 0
    assert main(["build", "--no-vector", "--jobs", "1"]) == 0
    monkeypatch.chdir(root / "制度")
    return root
