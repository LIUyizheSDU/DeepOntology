"""Pack blocks into segments that an agent can read in one call.

A segment follows the document structure: it never crosses a top-level section,
keeps the heading path, and gets an ID derived from its file and its text. An
unchanged passage therefore keeps its ID when other parts of the file change.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter

from pydantic import BaseModel, ConfigDict

from ..i18n import w
from ..model import normalize
from ..text import clip, estimate_tokens
from .blocks import Block, Parsed, join_locators

MAX_TOKENS = 800
MIN_TOKENS = 150
SEGMENT_VERSION = "2"


class Piece(BaseModel):
    """A segment before it is tied to a file."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""
    heading_path: list[str] = []
    locator: str
    text: str
    tokens: int
    kind: str = "text"


def _split_text(text: str, limit: int) -> list[str]:
    """Split at paragraph, line, then sentence ends; cut only as a last resort."""
    if estimate_tokens(text) <= limit:
        return [text]
    for pattern in (r"(?<=\n)\n+", r"(?<=\n)", r"(?<=[。！？!?；;])|(?<=\. )", r"(?<=[，,、 ])"):
        parts = [p for p in re.split(pattern, text) if p]
        if len(parts) > 1:
            break
    else:
        parts = [text[i : i + limit] for i in range(0, len(text), limit)]
    out: list[str] = []
    current, size = "", 0
    for part in parts:
        tokens = estimate_tokens(part)
        if current and size + tokens > limit:
            out.append(current)
            current, size = "", 0
        if tokens > limit:
            out += _split_text(part, limit) if len(parts) > 1 else [part]
            continue
        current += part
        size += tokens
    if current:
        out.append(current)
    return out


def _split_block(block: Block, limit: int) -> list[Block]:
    if estimate_tokens(block.text) <= limit:
        return [block]
    lines = block.text.split("\n")
    if block.kind == "table" and len(lines) > 3 and lines[0].startswith("|"):
        head = "\n".join(lines[:2])
        budget = max(limit - estimate_tokens(head), limit // 2)
        texts = [f"{head}\n{part.strip()}" for part in _split_text("\n".join(lines[2:]), budget)]
    else:
        texts = _split_text(block.text, limit)
    return [block.model_copy(update={"text": t}) for t in texts if t.strip()]


def pieces(parsed: Parsed, limit: int = MAX_TOKENS, minimum: int = MIN_TOKENS) -> list[Piece]:
    """Group the blocks of one document into ordered pieces."""
    out: list[Piece] = []
    path: list[tuple[int, str]] = []
    held: list[Block] = []
    held_path: list[str] = []
    size = 0

    def flush() -> None:
        nonlocal held, size
        body = [b for b in held if b.kind != "heading"]
        if body or size > limit // 4 or (held and not out):
            text = "\n\n".join(b.text for b in held).strip()
            if text:
                title = held_path[-1] if held_path else clip(body[0].text if body else text, 30)
                out.append(
                    Piece(
                        title=clip(title, 80),
                        heading_path=[clip(h, 60) for h in held_path[:-1]],
                        locator=join_locators(b.locator for b in held),
                        text=text,
                        tokens=estimate_tokens(text),
                        kind="table" if all(b.kind == "table" for b in body) and body else "text",
                    )
                )
        held, size = [], 0

    for block in parsed.blocks:
        if block.atomic:
            flush()
            parts = _split_block(block, 2 * limit)
            for n, part in enumerate(parts, 1):
                suffix = w("（{0}/{1}）", n, len(parts)) if len(parts) > 1 else ""
                name = block.title or (path[-1][1] if path else "")
                out.append(
                    Piece(
                        title=clip(name, 80) + suffix,
                        heading_path=[clip(h, 60) for _, h in path],
                        locator=block.locator,
                        text=part.text,
                        tokens=estimate_tokens(part.text),
                        kind=block.kind,
                    )
                )
            continue
        if block.kind == "heading":
            body = any(b.kind != "heading" for b in held)
            # Keep short neighbouring subsections together under their parent.
            deeper = bool(held_path) and block.level > 1 and size < minimum
            if (body and not deeper) or size > limit:
                flush()
            path = [(level, h) for level, h in path if level < block.level]
            path.append((block.level, block.text))
            if not any(b.kind != "heading" for b in held):
                held_path = [h for _, h in path]
            else:
                shared = [h for _, h in path]
                held_path = [a for a, b in zip(held_path, shared, strict=False) if a == b] or (
                    held_path[:1]
                )
            held.append(block)
            size += estimate_tokens(block.text)
            continue
        for part in _split_block(block, limit):
            tokens = estimate_tokens(part.text)
            if size + tokens > limit and any(b.kind != "heading" for b in held):
                flush()
                held_path = [h for _, h in path]
            if not held:
                held_path = [h for _, h in path]
            held.append(part)
            size += tokens
    flush()
    return out


def segment_ids(uid: str, items: list[Piece]) -> list[str]:
    """Derive one stable ID per piece from the file ID and the text."""
    seen: Counter[str] = Counter()
    ids = []
    for item in items:
        key = normalize(item.text)
        seen[key] += 1
        digest = hashlib.sha256(f"{uid}\0{key}\0{seen[key]}".encode()).hexdigest()
        ids.append(f"s_{digest[:14]}")
    return ids
