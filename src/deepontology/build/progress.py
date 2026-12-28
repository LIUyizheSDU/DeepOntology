"""Progress of a build: plain lines for logs, one live line on a terminal."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, TextIO

from ..i18n import interface, t


def amount(tokens: int) -> str:
    """Write a number of tokens the way people read it."""
    if interface() == "en":
        if tokens >= 1_000_000:
            return f"{tokens / 1e6:.1f}M"
        return f"{tokens / 1e3:,.0f}K" if tokens >= 10_000 else f"{tokens:,}"
    if tokens >= 100_000_000:
        return f"{tokens / 1e8:.1f} 亿"
    if tokens >= 10_000:
        return f"{tokens / 1e4:,.0f} 万" if tokens >= 100_000 else f"{tokens / 1e4:.1f} 万"
    return f"{tokens:,}"


def duration(seconds: float) -> str:
    """Write a time span in minutes and seconds."""
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return t("{0} 小时 {1} 分", hours, minutes)
    return t("{0} 分 {1} 秒", minutes, rest) if minutes else t("{0} 秒", rest)


class Reporter:
    """Receives what a build does; this one keeps quiet."""

    #: Seconds between two calls of :meth:`tick` while requests are running.
    every = 30.0

    def say(self, line: str) -> None:
        """Report one fact."""

    def tick(self, step: str, done: int, total: int, tokens: int, trouble: str = "") -> None:
        """Report how far a step is."""

    def step(self, name: str, seconds: float, tokens: int) -> None:
        """Report that a step is finished; *tokens* counts the whole build so far."""


class LineReporter(Reporter):
    """Writes plain lines, for logs and pipes."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self.stream = stream or sys.stderr

    def say(self, line: str) -> None:
        print(line, file=self.stream, flush=True)

    def tick(self, step: str, done: int, total: int, tokens: int, trouble: str = "") -> None:
        self.say(t("{0}：{1} / {2}{3}", step, done, total, trouble))

    def step(self, name: str, seconds: float, tokens: int) -> None:
        if seconds >= 1:
            self.say(t("完成 {0}，{1}，累计 {2} token", name, duration(seconds), amount(tokens)))


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


class TerminalReporter(LineReporter):
    """Keeps one line up to date and leaves a short history above it."""

    every = 0.5

    def __init__(self, stream: TextIO | None = None) -> None:
        super().__init__(stream)
        self.started: dict[str, float] = {}

    def _live(self, line: str) -> None:
        # A line that wraps could not be erased again.
        room = shutil.get_terminal_size().columns - 1
        while _width(line) > room:
            line = line[:-1]
        self.stream.write(f"\r\x1b[2K{line}")
        self.stream.flush()

    def say(self, line: str) -> None:
        self.stream.write(f"\r\x1b[2K  {line}\n")
        self.stream.flush()

    def tick(self, step: str, done: int, total: int, tokens: int, trouble: str = "") -> None:
        spent = time.monotonic() - self.started.setdefault(step, time.monotonic())
        full = round(24 * done / total) if total else 0
        bar = "━" * full + "╌" * (24 - full)
        self._live(
            f"  {step} {bar} {done}/{total} · {duration(spent)} · {amount(tokens)} token{trouble}"
        )

    def step(self, name: str, seconds: float, tokens: int) -> None:
        self.started.clear()
        if seconds < 1:
            return
        self.stream.write(
            t(
                "\r\u001b[2K\u001b[32m✓\u001b[0m {0} \u001b[2m{1} · 累计 {2} token\u001b[0m\n",
                name,
                duration(seconds),
                amount(tokens),
            )
        )
        self.stream.flush()


def reporter(stream: TextIO | None = None) -> Reporter:
    """Choose by where the output goes."""
    stream = stream or sys.stderr
    return TerminalReporter(stream) if stream.isatty() else LineReporter(stream)


class Recorder(Reporter):
    """Passes everything on and keeps the latest state in a file, for ``status``."""

    #: Seconds between two writes while requests are running.
    pause = 1.0

    def __init__(self, inner: Reporter, path: Path) -> None:
        self.inner = inner
        self.path = path
        self.every = inner.every if inner.every < 5 else 5.0
        self._written = 0.0
        self._told = 0.0
        self.data: dict[str, Any] = {
            "pid": os.getpid(),
            "state": "running",
            "started": round(time.time()),
            "step": "",
            "done": 0,
            "total": 0,
            "tokens": 0,
            "message": "",
        }
        self.write()

    def write(self, **changes: Any) -> None:
        """Replace the file in one step."""
        self.data.update(changes, updated=round(time.time()))
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        os.replace(part, self.path)
        self._written = time.monotonic()

    def say(self, line: str) -> None:
        self.inner.say(line)
        self.write(message=line)

    def tick(self, step: str, done: int, total: int, tokens: int, trouble: str = "") -> None:
        now = time.monotonic()
        if now - self._told >= self.inner.every:
            self._told = now
            self.inner.tick(step, done, total, tokens, trouble)
        if now - self._written >= self.pause:
            self.write(step=step, done=done, total=total, tokens=tokens)

    def step(self, name: str, seconds: float, tokens: int) -> None:
        self.inner.step(name, seconds, tokens)
        # The next step has not said anything yet.
        self.write(step="", done=0, total=0, tokens=tokens)
