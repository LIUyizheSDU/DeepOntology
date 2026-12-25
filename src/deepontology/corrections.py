"""Corrections by a person: kept next to the build state and applied to every build."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, ValidationError

from .model import normalize

FILE = "corrections.json"
Kind = Literal["merge", "separate", "rename", "drop", "wrong", "current"]
KINDS: tuple[Kind, ...] = get_args(Kind)
PAIRS = {"merge", "separate", "rename"}


class CorrectionError(ValueError):
    """Raised for an unusable corrections file or an impossible correction."""


@dataclass(frozen=True)
class Entry:
    """One correction, for example merge ("采购申请", "请购单")."""

    kind: Kind
    args: tuple[str, ...]


class Corrections(BaseModel):
    """Decisions by a person; they outweigh those of the model."""

    model_config = ConfigDict(extra="forbid")

    #: [name to keep, name to absorb]
    merge: list[tuple[str, str]] = []
    separate: list[tuple[str, str]] = []
    rename: dict[str, str] = {}
    #: Names of nodes to leave out.
    drop: list[str] = []
    #: Texts of statements that are wrong.
    wrong: list[str] = []
    #: Paths of files that are the current version of their group.
    current: list[str] = []

    @classmethod
    def load(cls, folder: Path) -> Corrections:
        """Read the corrections of a build directory, if there are any."""
        path = folder / FILE
        if not path.is_file():
            return cls()
        try:
            return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, ValidationError) as error:
            raise CorrectionError(f"{path} 格式有误：{error}") from error

    def save(self, folder: Path) -> None:
        """Replace the file in one step, so that a build never reads half of it."""
        path = folder / FILE
        part = path.with_suffix(".part")
        part.write_text(self.body(), encoding="utf-8")
        os.replace(part, path)

    def body(self) -> str:
        """Return the file content; equal corrections give equal text."""
        return self.model_dump_json(exclude_defaults=True, indent=2) + "\n"

    def entries(self) -> list[Entry]:
        """List all corrections in a fixed order."""
        out: list[Entry] = []
        for kind in KINDS:
            values = getattr(self, kind)
            for value in values.items() if kind == "rename" else values:
                out.append(Entry(kind, tuple(value) if kind in PAIRS else (value,)))
        return out

    def _first_name(self, name: str) -> str:
        """Return the name a renamed node had; the build merges before it renames."""
        for old, new in self.rename.items():
            if normalize(new) == normalize(name):
                return old
        return name

    def add(self, kind: Kind, *args: str) -> Entry:
        """Record a correction given with the names that the map shows."""
        values = [a.strip() for a in args]
        if len(values) != (2 if kind in PAIRS else 1) or not all(values):
            raise CorrectionError(f"{kind} 的参数不完整")
        if kind in PAIRS and normalize(values[0]) == normalize(values[1]):
            raise CorrectionError("两个名称相同")
        if kind == "rename":
            values[0] = self._first_name(values[0])
            self.rename[values[0]] = values[1]
        elif kind in {"merge", "separate"}:
            a, b = (self._first_name(v) for v in values)
            pair = {normalize(a), normalize(b)}
            # The latest decision about two names replaces the earlier one.
            for name in ("merge", "separate"):
                kept = [p for p in getattr(self, name) if {normalize(x) for x in p} != pair]
                setattr(self, name, kept)
            getattr(self, kind).append((a, b))
            values = [a, b]
        elif values[0] not in getattr(self, kind):
            getattr(self, kind).append(values[0])
        return Entry(kind, tuple(values))

    def remove(self, entry: Entry) -> bool:
        """Take a correction back; return whether it was there."""
        if entry not in self.entries():
            return False
        if entry.kind == "rename":
            del self.rename[entry.args[0]]
        elif entry.kind in PAIRS:
            getattr(self, entry.kind).remove(entry.args)
        else:
            getattr(self, entry.kind).remove(entry.args[0])
        return True
