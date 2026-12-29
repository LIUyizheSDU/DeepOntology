"""Shared state of the model steps: segments, stored results, errors, progress."""

from __future__ import annotations

import asyncio
import hashlib
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ..i18n import w
from .config import Config, ConfigError, Task
from .grouping import Group
from .llm import LLM, LLMError, NotAsked
from .pipeline import Document
from .progress import Reporter
from .segment import Piece, segment_ids
from .state import State

M = TypeVar("M", bound=BaseModel)
A = TypeVar("A")
B = TypeVar("B")

#: Stop when this many calls failed and they are the majority.
MAX_FAILURES = 20
#: Tokens of one comparison of statements, measured on 1,216 of them.
TOKENS_PER_COMPARISON = 3000
#: Comparisons up to this size belong to any build and are made without asking.
FREE_TOKENS = 300_000


class BuildStopped(RuntimeError):
    """Raised when the model service fails too often to go on."""


@dataclass(frozen=True)
class Seg:
    """One segment with its file and position."""

    id: str
    uid: str
    path: str
    index: int
    piece: Piece

    @property
    def text(self) -> str:
        """Return the text of the segment."""
        return self.piece.text

    @property
    def label(self) -> str:
        """Return heading path and title without repeating the title."""
        path = list(self.piece.heading_path)
        if self.piece.title and self.piece.title not in path:
            path.append(self.piece.title)
        return " / ".join(path)


class Work:
    """What every model step needs."""

    def __init__(
        self,
        root: Path,
        state: State,
        config: Config,
        llm: LLM,
        documents: Sequence[Document],
        groups: Sequence[Group],
        report: Reporter | None = None,
    ) -> None:
        self.root = root
        self.state = state
        self.config = config
        self.llm = llm
        #: Everything a prompt can be made of. Files that must not be sent are not in it.
        self.docs = {d.uid: d for d in documents if d.treatment.send}
        self.all_paths = [d.path for d in documents]
        self.private_notes = {d.path: d.treatment.note for d in documents if not d.treatment.send}
        self.groups = list(groups)
        self.report = report or Reporter()
        self.say = self.report.say
        #: Work that failed or was left out, by step, for the report.
        self.problems: list[tuple[str, str]] = []
        #: Groups of similar statements and pairs of documents that were not compared.
        self.uncompared = 0
        #: Asked before many comparisons that nobody has agreed to pay for yet.
        self.approve: Callable[[int], bool] | None = None
        #: Units of work a dry run found to be open, by step.
        self.open: Counter[str] = Counter()
        self.of_doc: dict[str, list[Seg]] = {}
        self.segs: dict[str, Seg] = {}
        self.index()

    def index(self) -> None:
        """Rebuild the segment tables after documents changed."""
        self.of_doc = {}
        for d in self.docs.values():
            idents = segment_ids(d.uid, d.content.pieces)
            self.of_doc[d.uid] = [
                Seg(ident, d.uid, d.path, n, piece)
                for n, (ident, piece) in enumerate(zip(idents, d.content.pieces, strict=True))
            ]
        self.segs = {s.id: s for segs in self.of_doc.values() for s in segs}

    def problem(self, step: str, text: str) -> None:
        """Record something the user should know."""
        self.problems.append((step, text))

    def agreed(self, expected: int) -> bool:
        """Whether this many tokens may be spent; asks once, and only for large amounts."""
        if self.approve is None or expected <= FREE_TOKENS:
            return True
        if self.approve(expected):
            self.approve = None
            return True
        return False

    def affordable(self, step: str, count: int) -> bool:
        """Whether *count* new comparisons may be made; the user is asked when there are many."""
        if self.agreed(count * TOKENS_PER_COMPARISON):
            return True
        self.uncompared += count
        self.problem(step, w("没有同意花费，{0} 组没有比较", count))
        return False

    def key(self, task: Task, output: type[BaseModel], parts: Iterable[str]) -> str:
        """Identify a unit of work by what decides its result.

        Hints such as the list of known entities stay out of the key, so that a
        new skeleton does not repeat extractions that are already paid for.
        """
        text = "\0".join([task, self.llm.signature(task, output), *parts])
        return hashlib.sha256(text.encode()).hexdigest()

    def recall(self, key: str, output: type[M]) -> M | None:
        """Load a stored result, ignoring one an older version wrote."""
        body = self.state.result(key)
        if body is None:
            return None
        try:
            return output.model_validate_json(body)
        except ValidationError:
            return None

    def keep(self, key: str, kind: str, result: BaseModel) -> None:
        """Store a result permanently."""
        self.state.save_result(key, kind, result.model_dump_json())

    async def each(
        self, step: str, items: Sequence[A], run: Callable[[A], Awaitable[B]]
    ) -> list[B | None]:
        """Run one coroutine per item; a failure costs only its own item."""
        from openai import OpenAIError

        done = failed = 0

        async def one(item: A) -> B | None:
            nonlocal done, failed
            try:
                return await run(item)
            except NotAsked:
                self.open[step] += 1
                return None
            except (LLMError, OpenAIError) as error:
                failed += 1
                reason = str(error).split("\n")[0][:200]
                self.problem(step, w("{0}：{1}", type(error).__name__, reason))
                if failed >= MAX_FAILURES and failed * 2 > done + 1:
                    raise BuildStopped(
                        w(
                            "{0}：{1} 次调用失败，已停止。已完成的结果都已保存，"
                            "排除问题后重新运行会接着做。最后一次错误：{2}",
                            step,
                            failed,
                            reason,
                        )
                    ) from error
                return None
            finally:
                done += 1

        async def heartbeat() -> None:
            while True:
                await asyncio.sleep(self.report.every)
                self.report.tick(step, done, len(items), self.llm.tokens(), self.llm.trouble())

        tasks = [asyncio.ensure_future(one(i)) for i in items]
        pulse = asyncio.ensure_future(heartbeat())
        try:
            return list(await asyncio.gather(*tasks))
        except (BuildStopped, ConfigError):
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        finally:
            pulse.cancel()
