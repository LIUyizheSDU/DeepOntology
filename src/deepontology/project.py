"""Where a workspace keeps its map: a ``.deepontology`` folder, found like ``.git``."""

from __future__ import annotations

import os
import sqlite3
import tomllib
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .i18n import Language, t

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


def language_at(project: Project | None) -> Language | None:
    """Return the language of a workspace: what its configuration or its last build says."""
    if project is None:
        return None
    found: object = None
    try:
        found = tomllib.loads(project.config.read_text(encoding="utf-8")).get("language")
    except (OSError, ValueError):
        pass
    state = project.folder / "state.sqlite"
    if not found and state.is_file():
        try:
            with closing(sqlite3.connect(f"file:{state}?mode=ro", uri=True)) as db:
                row = db.execute("SELECT value FROM meta WHERE key = 'language'").fetchone()
        except sqlite3.DatabaseError:
            row = None
        # Builds from before there was a choice were Chinese.
        found = row[0] if row else "zh"
    return "en" if found == "en" else "zh" if found == "zh" else None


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
        raise CliError(
            t("没有找到图谱：{0}", given), t("检查路径，或先运行 deepontology build"), NO_MAP
        )
    project = find_project(Path.cwd())
    if project is None:
        raise CliError(
            t("当前目录和上级目录都没有图谱"),
            t("在工作区里运行 deepontology init，或用 --map 指定图谱；deepontology demo 可看示例"),
            NO_MAP,
        )
    if not project.map.is_file():
        raise CliError(t("{0} 还没有建图", project.root), t("运行 deepontology build"), NO_MAP)
    return project.map
