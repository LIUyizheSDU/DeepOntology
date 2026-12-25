"""The example that ships with the package: a fictional company and its finished map."""

from __future__ import annotations

import shutil
from importlib.resources import as_file, files
from pathlib import Path

from .model import Graph
from .project import FOLDER, MAP
from .store import compile_graph
from .text import cache_dir


def prepare(folder: Path | None = None) -> Path:
    """Copy the example to *folder* and compile its map; return the workspace."""
    root = folder or cache_dir() / "demo"
    home = root / FOLDER
    home.mkdir(parents=True, exist_ok=True)
    with as_file(files(__package__) / "example") as example:
        shutil.copytree(example / "workspace", root, dirs_exist_ok=True)
        graph = Graph.model_validate_json((example / "graph.json").read_text(encoding="utf-8"))
    compile_graph(graph, root, home / MAP)
    return root
