"""Shared fixtures: the fictional procurement example compiled into a map."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from deepontology_v2.model import Graph
from deepontology_v2.store import Map, compile_graph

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
