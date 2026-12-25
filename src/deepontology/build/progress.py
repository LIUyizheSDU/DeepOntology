"""Progress of a build: plain lines for logs, one live line on a terminal."""

from __future__ import annotations

import shutil
import sys
import time
import unicodedata
from typing import TextIO


def amount(tokens: int) -> str:
    """Write a number of tokens the way people read it."""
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
        return f"{hours} 小时 {minutes} 分"
    return f"{minutes} 分 {rest} 秒" if minutes else f"{rest} 秒"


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
        self.say(f"{step}：{done} / {total}{trouble}")

    def step(self, name: str, seconds: float, tokens: int) -> None:
        if seconds >= 1:
            self.say(f"完成 {name}，{duration(seconds)}，累计 {amount(tokens)} token")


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
            f"\r\x1b[2K\x1b[32m✓\x1b[0m {name} \x1b[2m{duration(seconds)} · "
            f"累计 {amount(tokens)} token\x1b[0m\n"
        )
        self.stream.flush()


def reporter(stream: TextIO | None = None) -> Reporter:
    """Choose by where the output goes."""
    stream = stream or sys.stderr
    return TerminalReporter(stream) if stream.isatty() else LineReporter(stream)
