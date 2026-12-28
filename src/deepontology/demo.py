"""The examples that ship with the package: a fictional company and its finished map."""

from __future__ import annotations

import shutil
from importlib.resources import as_file, files
from pathlib import Path

from .i18n import Language
from .model import Graph
from .project import FOLDER, MAP
from .store import compile_graph
from .text import cache_dir


def prepare(folder: Path | None = None, language: Language = "zh") -> Path:
    """Copy the example in a language to *folder* and compile its map; return the workspace."""
    root = folder or cache_dir() / ("demo" if language == "zh" else f"demo-{language}")
    home = root / FOLDER
    home.mkdir(parents=True, exist_ok=True)
    with as_file(files(__package__) / "example" / language) as example:
        shutil.copytree(example / "workspace", root, dirs_exist_ok=True)
        graph = Graph.model_validate_json((example / "graph.json").read_text(encoding="utf-8"))
    compile_graph(graph, root, home / MAP)
    return root


def questions(language: Language = "zh") -> list[str]:
    """Return the questions that the home page suggests for the example."""
    file = files(__package__) / "example" / language / "questions.txt"
    return file.read_text(encoding="utf-8").splitlines()
