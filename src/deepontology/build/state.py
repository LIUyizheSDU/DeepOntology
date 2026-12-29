"""Persistent build state: files, parsed contents, groups and model answers.

The state is what makes builds incremental. The graph and the map are derived
from it and can be deleted at any time.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from .content import CONTENT_VERSION, Content
from .grouping import Group
from .parsers import converter

STATE_VERSION = "1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY, uid TEXT, size INTEGER, mtime_ns INTEGER, sha256 TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS contents(
  key TEXT PRIMARY KEY, version TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS groups(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS answers(
  key TEXT PRIMARY KEY, task TEXT, model TEXT, body TEXT, usage TEXT
);
CREATE TABLE IF NOT EXISTS results(key TEXT PRIMARY KEY, kind TEXT, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS labels(label TEXT PRIMARY KEY, node TEXT NOT NULL);
"""


@dataclass
class FileRow:
    """A workspace file as recorded by the last build."""

    path: str
    uid: str
    size: int
    mtime_ns: int
    sha256: str
    reason: str = ""


def content_key(sha256: str, suffix: str, operator: str = "") -> str:
    """Identify parsed content by file bytes, extension and the code of a user's operator."""
    return f"{sha256}{suffix}" + (f"+{operator[:16]}" if operator else "")


def new_uid(path: str, taken: set[str]) -> str:
    """Create a file ID from its first path, avoiding IDs in use."""
    for n in range(len(taken) + 1):
        uid = "f_" + hashlib.sha256(f"{path}\0{n}".encode()).hexdigest()[:12]
        if uid not in taken:
            return uid
    raise RuntimeError("no free file ID")


class State:
    """A SQLite file in the build directory."""

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self.db = sqlite3.connect(folder / "state.sqlite")
        self.db.executescript(SCHEMA)
        found = self.get("state_version")
        if found is None:
            self.put("state_version", STATE_VERSION)
        elif found != STATE_VERSION:
            raise ValueError(f"build state {folder} has version {found}, expected {STATE_VERSION}")

    def close(self) -> None:
        """Close the database."""
        self.db.close()

    def get(self, key: str) -> str | None:
        """Read a metadata value."""
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row[0]) if row else None

    def put(self, key: str, value: str) -> None:
        """Write a metadata value."""
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
        self.db.commit()

    def files(self) -> dict[str, FileRow]:
        """Return the files of the last build by path."""
        rows = self.db.execute("SELECT path, uid, size, mtime_ns, sha256, reason FROM files")
        return {r[0]: FileRow(*r) for r in rows}

    def cached(self) -> set[str]:
        """Return keys of contents parsed by the current parser version."""
        # Files that waited for a converter are tried again once there is one.
        waiting = '%"needs":"convert"%' if converter() else ""
        rows = self.db.execute(
            # An operator may fail for a passing reason, such as a missing program.
            "SELECT key FROM contents WHERE version = ? AND body NOT LIKE ? "
            "AND NOT (key LIKE '%+%' AND body LIKE '%\"failed\":true%')",
            (CONTENT_VERSION, waiting),
        )
        return {r[0] for r in rows}

    def content(self, key: str) -> Content:
        """Load one parsed content."""
        row = self.db.execute("SELECT body FROM contents WHERE key = ?", (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return Content.model_validate_json(row[0])

    def save_content(self, key: str, body: str) -> None:
        """Store parsed content; the caller commits."""
        row = (key, CONTENT_VERSION, body)
        self.db.execute("INSERT OR REPLACE INTO contents VALUES (?,?,?)", row)

    def groups(self) -> list[Group]:
        """Return the groups of the last build."""
        return [Group(**json.loads(r[0])) for r in self.db.execute("SELECT body FROM groups")]

    def commit_build(
        self, files: Iterable[FileRow], groups: Iterable[Group], used: Iterable[str] = ()
    ) -> None:
        """Replace files and groups in one transaction and drop unused contents.

        *used* names contents that cannot be told from the files alone.
        """
        rows = list(files)
        with self.db:
            self.db.execute("DELETE FROM files")
            self.db.executemany(
                "INSERT INTO files VALUES (?,?,?,?,?,?)",
                [(f.path, f.uid, f.size, f.mtime_ns, f.sha256, f.reason) for f in rows],
            )
            self.db.execute("DELETE FROM groups")
            self.db.executemany(
                "INSERT INTO groups VALUES (?,?)",
                [(g.id, json.dumps(asdict(g), ensure_ascii=False)) for g in groups],
            )
            live = {content_key(f.sha256, Path(f.path).suffix.casefold()) for f in rows if f.uid}
            live.update(used)
            stored = {r[0] for r in self.db.execute("SELECT key FROM contents")}
            self.db.executemany("DELETE FROM contents WHERE key = ?", [(k,) for k in stored - live])

    def answer(self, key: str) -> str | None:
        """Return a cached model answer."""
        row = self.db.execute("SELECT body FROM answers WHERE key = ?", (key,)).fetchone()
        return str(row[0]) if row else None

    def save_answer(self, key: str, task: str, model: str, body: str, usage: str) -> None:
        """Store a validated model answer at once, so an interrupted run keeps it."""
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?)", (key, task, model, body, usage)
            )

    def result(self, key: str) -> str | None:
        """Return the stored result of one unit of work, such as one batch."""
        row = self.db.execute("SELECT body FROM results WHERE key = ?", (key,)).fetchone()
        return str(row[0]) if row else None

    def save_result(self, key: str, kind: str, body: str) -> None:
        """Keep the result of one unit of work for good."""
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO results VALUES (?,?,?)", (key, kind, body))

    def labels(self) -> dict[str, str]:
        """Return the node ID every known name was given."""
        return dict(self.db.execute("SELECT label, node FROM labels").fetchall())

    def save_labels(self, labels: dict[str, str]) -> None:
        """Remember node IDs by name; old names keep pointing to their node."""
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO labels VALUES (?,?)", labels.items())
