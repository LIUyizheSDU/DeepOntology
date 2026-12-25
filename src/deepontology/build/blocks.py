"""Common intermediate form shared by every parser."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

_RANGE = re.compile(r"^(lines|rows|paragraphs|slides|pages):(\d+)(?:-(\d+))?$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Block(_Strict):
    """A piece of a document in reading order, with its place in the file."""

    kind: Literal["heading", "text", "table", "code"] = "text"
    text: str
    locator: str = "all"
    level: int = 0
    #: An atomic block always becomes its own segment (a slide, a sheet region).
    atomic: bool = False
    title: str = ""


class Column(_Strict):
    """Statistics of one table column."""

    name: str
    type: str = "text"
    filled: float = 1.0
    distinct: int = 0
    unique: bool = False
    values: list[str] = []
    low: str = ""
    high: str = ""
    formula: str = ""


class Table(_Strict):
    """A detected table region and its column statistics."""

    name: str
    locator: str
    rows: int
    header_row: int | None = None
    columns: list[Column] = []
    #: Smallest row hashes and the number of distinct rows, for comparing tables.
    row_hashes: list[int] = []
    distinct_rows: int = 0


class Parsed(_Strict):
    """Everything one parser learned about one file."""

    blocks: list[Block] = []
    tables: list[Table] = []
    title: str = ""
    #: Why some or all content is missing; empty when the file was read fully.
    issue: str = ""
    #: What the missing content needs: a vision model, a transcript or a converter.
    needs: Literal["", "vision", "audio", "convert"] = ""
    #: Pages or slides that need the vision model.
    vision_pages: list[int] = []
    meta: dict[str, Any] = {}


def join_locators(locators: Iterable[str]) -> str:
    """Merge neighbouring ranges of the same unit and join the rest with ``;``."""
    merged: list[tuple[str, int, int] | str] = []
    for locator in locators:
        match = _RANGE.match(locator)
        if not match:
            if locator not in merged:
                merged.append(locator)
            continue
        unit, start = match.group(1), int(match.group(2))
        end = int(match.group(3) or start)
        last = merged[-1] if merged else None
        if isinstance(last, tuple) and last[0] == unit and start >= last[1]:
            merged[-1] = (unit, last[1], max(last[2], end))
        else:
            merged.append((unit, start, end))
    parts = []
    for item in merged:
        if isinstance(item, str):
            parts.append(item)
        else:
            unit, start, end = item
            parts.append(f"{unit}:{start}" if start == end else f"{unit}:{start}-{end}")
    return ";".join(parts) or "all"
