"""Where a workspace keeps its map: a ``.deepontology`` folder, found like ``.git``."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

FOLDER = ".deepontology"
MAP = "map.sqlite"
CONFIG = "config.toml"
MAP_VARIABLE = "DEEPONTOLOGY_MAP"

#: Exit codes, so that scripts and agents can tell what to do next.
FAILED, USAGE, NO_MAP, NEEDS_APPROVAL = 1, 2, 3, 4


class CliError(Exception):
    """An expected problem: shown as one line with a hint, never as a traceback."""

    def __init__(self, message: str, hint: str = "", code: int = FAILED) -> None:
        super().__init__(message)
        self.hint = hint
        self.code = code


@dataclass(frozen=True)
class Project:
    """A workspace and the folder that holds its configuration, state and map."""

    root: Path
    folder: Path

    @property
    def map(self) -> Path:
        return self.folder / MAP

    @property
    def config(self) -> Path:
        return self.folder / CONFIG


def find_project(start: Path) -> Project | None:
    """Look for a project folder here and in the folders above."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / FOLDER).is_dir():
            return Project(folder, folder / FOLDER)
    return None


def find_map(given: Path | None = None) -> Path:
    """Return the map to use: the given one, the environment's, or the nearest project's."""
    if given is None and os.environ.get(MAP_VARIABLE):
        given = Path(os.environ[MAP_VARIABLE])
    if given is not None:
        given = given.expanduser()
        choices = [given / FOLDER / MAP, given / MAP] if given.is_dir() else [given]
        for path in choices:
            if path.is_file():
                return path.resolve()
        raise CliError(f"没有找到图谱：{given}", "检查路径，或先运行 deepontology build", NO_MAP)
    project = find_project(Path.cwd())
    if project is None:
        raise CliError(
            "当前目录和上级目录都没有图谱",
            "在工作区里运行 deepontology init，或用 --map 指定图谱；deepontology demo 可看示例",
            NO_MAP,
        )
    if not project.map.is_file():
        raise CliError(f"{project.root} 还没有建图", "运行 deepontology build", NO_MAP)
    return project.map
