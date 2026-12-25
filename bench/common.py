"""Settings, folder layout and transcript reading shared by the benchmark scripts."""

from __future__ import annotations

import json
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
NONE = "none"
#: Part of the official output path; every group uses the same agent and model label.
LABEL = "ClaudeCode--flash"


@dataclass(frozen=True)
class Session:
    """One run of one task: group, repetition, task id and run tag."""

    group: str
    rep: int
    task: str
    tag: str


@dataclass(frozen=True)
class Settings:
    work: Path
    official: Path
    tasks: Path
    workspace: Path
    task_ids: Path
    graph_group: str
    map: Path
    code: Path
    embedding: str
    model: str
    base_url: str
    probe_url: str
    key_env: str
    network: str
    image: str
    bare_request: int

    @classmethod
    def load(cls, path: Path) -> Settings:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        for name in ("work", "official", "tasks", "workspace", "task_ids", "map", "code"):
            data[name] = (path.resolve().parent / Path(data[name]).expanduser()).resolve()
        return cls(**data)

    @property
    def groups(self) -> tuple[str, str]:
        return NONE, self.graph_group

    def ids(self) -> list[str]:
        return self.task_ids.read_text(encoding="utf-8").split()

    def root(self, s: Session) -> Path:
        """Folder of a session: logs, and the official output below it."""
        return self.work / "out" / s.tag / f"{s.group}_{s.rep}" / s.task

    def output(self, s: Session) -> Path:
        """The official output folder of a session."""
        return output_of(self.root(s), s.group, s.task)


def output_of(root: Path, group: str, task: str) -> Path:
    return root / f"{LABEL}--{group}" / task


def transcripts(output: Path) -> list[Path]:
    return list(output.glob("claude_config/.claude/projects/*/*.jsonl"))


def is_subagent(path: Path) -> bool:
    return "agent-" in path.name


def entries(path: Path) -> Iterator[dict[str, Any]]:
    """Transcript entries; half-written lines are skipped."""
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def blocks(entry: dict[str, Any]) -> list[dict[str, Any]]:
    content = (entry.get("message") or {}).get("content") or []
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)]


def result_text(block: dict[str, Any]) -> str:
    """Text of a tool result block."""
    content = block.get("content") or []
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


def tokens(entry: dict[str, Any]) -> tuple[int, int, int]:
    """Uncached input, cached input and output tokens reported for a request."""
    u = (entry.get("message") or {}).get("usage") or {}
    new = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
    return new, u.get("cache_read_input_tokens") or 0, u.get("output_tokens") or 0
