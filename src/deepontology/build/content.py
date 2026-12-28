"""Parse one file into the cached form used by the later steps."""

from __future__ import annotations

import hashlib
import re
import signal
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..i18n import w
from ..model import normalize
from .blocks import Parsed, Table
from .parsers import PARSER_VERSION, parse
from .segment import SEGMENT_VERSION, Piece, pieces
from .sketch import shingles, sketch

CONTENT_VERSION = f"{PARSER_VERSION}.{SEGMENT_VERSION}.2"
PARSE_SECONDS = 180
_DIGITS = re.compile(r"\d+")
#: Shorter texts are too generic to prove that two files are the same.
MIN_DIGEST = 40


class Features(BaseModel):
    """What the grouping step compares between files."""

    model_config = ConfigDict(extra="forbid")

    text: list[int] = []
    text_size: int = 0
    #: The same text with digits masked, so filled-in templates look alike.
    masked: list[int] = []
    masked_size: int = 0
    rows: list[int] = []
    rows_size: int = 0
    headers: list[str] = []
    headings: list[str] = []
    keys: list[str] = []
    #: Equal for files whose words and rows are equal, whatever their format.
    digest: str = ""


class Content(BaseModel):
    """The parsed, segmented and sketched content of one distinct file."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""
    issue: str = ""
    needs: str = ""
    failed: bool = False
    vision_pages: list[int] = []
    meta: dict[str, Any] = {}
    tables: list[Table] = []
    outline: list[str] = []
    pieces: list[Piece] = []
    features: Features = Features()
    seconds: float = 0.0


def _digest(text: str, rows: list[int], row_count: int) -> str:
    words = re.sub(r"[\W_]+", "", normalize(text))
    if len(words) < MIN_DIGEST:
        return ""
    return hashlib.sha256(f"{words}\0{rows}\0{row_count}".encode()).hexdigest()[:24]


def features(parsed: Parsed) -> Features:
    """Compute comparison features from parsed blocks."""
    text = "\n".join(b.text for b in parsed.blocks)
    windows = shingles(text)
    plain, plain_size = sketch(windows)
    masked, masked_size = sketch(shingles(_DIGITS.sub("#", text)))
    headers = sorted({normalize(f"{c.name}") for t in parsed.tables for c in t.columns})
    rows: list[int] = sorted({h for t in parsed.tables for h in t.row_hashes})[:400]
    row_count = sum(t.distinct_rows for t in parsed.tables)
    headings = [_DIGITS.sub("#", normalize(b.text)) for b in parsed.blocks if b.kind == "heading"]
    return Features(
        text=plain,
        text_size=plain_size,
        masked=masked,
        masked_size=masked_size,
        rows=rows,
        rows_size=row_count,
        headers=headers[:200],
        headings=headings[:100],
        keys=[_DIGITS.sub("#", k) for k in parsed.meta.get("keys", [])],
        digest=_digest(text, rows, row_count),
    )


def _expired(signum: int, frame: Any) -> None:
    raise TimeoutError(w("解析超过 {0} 秒", PARSE_SECONDS))


def read_content(path: Path, suffix: str) -> Content:
    """Parse a file; a failure becomes an issue, never an exception."""
    started = time.monotonic()
    timed = hasattr(signal, "SIGALRM")
    try:
        if timed:
            signal.signal(signal.SIGALRM, _expired)
            signal.alarm(PARSE_SECONDS)
        parsed = parse(path, suffix)
        items = pieces(parsed)
        found = features(parsed)
    except Exception as error:  # noqa: BLE001 - third-party readers raise anything
        reason = str(error).strip().split("\n")[0][:200] or type(error).__name__
        return Content(issue=w("解析失败：{0}", reason), failed=True)
    finally:
        if timed:
            signal.alarm(0)
    # Row samples have done their work; keep the cache small.
    tables = [t.model_copy(update={"row_hashes": []}) for t in parsed.tables]
    meta = {k: v for k, v in parsed.meta.items() if k != "keys"}
    return Content(
        title=parsed.title,
        issue=parsed.issue,
        needs=parsed.needs,
        vision_pages=parsed.vision_pages,
        meta=meta,
        tables=tables,
        outline=[f"{'  ' * max(b.level - 1, 0)}{b.text}" for b in parsed.blocks if b.level][:200],
        pieces=items,
        features=found,
        seconds=round(time.monotonic() - started, 3),
    )


def read_job(job: tuple[str, str, str]) -> tuple[str, str]:
    """Process-pool entry point: (key, path, suffix) to (key, content JSON)."""
    key, path, suffix = job
    return key, read_content(Path(path), suffix).model_dump_json(exclude_defaults=True)
