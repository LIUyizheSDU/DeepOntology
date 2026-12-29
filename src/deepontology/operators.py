"""Read a file format of your own: put a script with one operator into ``.deepontology/operators``.

    from deepontology.operators import Document, operator

    @operator(match="*.xmind")
    def read(path, doc):
        doc.heading("Plan", where="sheet 1")
        doc.text("Phase one ends in March.", where="sheet 1 / phase one")
        doc.table("Tasks", ["task", "owner"], [["Survey", "Li"]], where="sheet 1 / tasks")

The build runs the script in a process of its own, with a copy of one file, and never while
answering questions. This module needs only the standard library, because it is also run by
other Python environments when an operator asks for packages.
"""

from __future__ import annotations

import datetime
import json
import math
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Iterable, Mapping, Sequence  # noqa: UP035 - see above

__all__ = ["Document", "operator"]

MAX_CHARS = 20_000_000
MAX_ROWS = 200_000
MAX_COLUMNS = 200

Reader = Callable[[Path, "Document"], Any]
_found: list[Reader] = []


def operator(
    match: str | Sequence[str], *, requires: Sequence[str] = (), timeout: float = 120
) -> Callable[[Reader], Reader]:
    """Mark the function that reads the files matching a pattern in .gitignore syntax.

    All values must be written out: they are read without running the script. *requires*
    names packages to install for this operator with uv, *timeout* is in seconds per file.
    """

    def keep(function: Reader) -> Reader:
        _found.append(function)
        return function

    return keep


def _cell(value: Any) -> Any:
    """Turn a cell into something JSON can hold; missing numbers become empty cells."""
    if isinstance(value, int) and not -(2**63) <= value < 2**63:
        return str(value)  # Longer than numbers in SQL can be.
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, datetime.datetime):
        plain = value.time() == datetime.time(0)
        return value.date().isoformat() if plain else value.isoformat(" ", "minutes")
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if hasattr(value, "item") and not hasattr(value, "__len__"):
        return _cell(value.item())  # A number of numpy or pandas.
    return str(value)


class Document:
    """Collects what an operator finds in one file, in reading order.

    *where* tells a reader where in the original file something stands, for example
    "page 3" or "canvas 1 / node 7". Without it, the parts are numbered.
    """

    def __init__(self) -> None:
        self._title = ""
        self._parts: list[dict[str, Any]] = []
        self._problems: list[str] = []
        self._size = 0

    def _add(self, kind: str, where: str, size: int, **values: Any) -> None:
        self._size += size
        if self._size > MAX_CHARS:
            raise ValueError(f"more than {MAX_CHARS:,} characters from one file")
        self._parts.append({"kind": kind, "where": str(where).strip(), **values})

    def title(self, text: str) -> None:
        """Set the title of the document, if the file name does not tell it."""
        self._title = " ".join(str(text).split())

    def heading(self, text: str, level: int = 1, where: str = "") -> None:
        """Start a section; level 1 is the highest."""
        text = " ".join(str(text).split())
        if text:
            self._add("heading", where, len(text), text=text, level=min(max(int(level), 1), 6))

    def text(self, text: str, where: str = "") -> None:
        """Add a paragraph or any longer text."""
        text = str(text).strip()
        if text:
            self._add("text", where, len(text), text=text)

    def table(
        self,
        name: str,
        columns: Sequence[str],
        rows: Iterable[Sequence[Any] | Mapping[str, Any]],
        where: str = "",
    ) -> None:
        """Add a table; agents can query all its rows with SQL."""
        names = [str(c) for c in columns]
        if not names or len(names) > MAX_COLUMNS:
            raise ValueError(f"table {name!r} must have 1 to {MAX_COLUMNS} columns")
        grid: list[list[Any]] = []
        size = 0
        for row in rows:
            given = [row.get(c) for c in columns] if isinstance(row, Mapping) else list(row)
            if len(given) > len(names):
                raise ValueError(
                    f"table {name!r}: row {len(grid) + 1} has {len(given)} cells "
                    f"for {len(names)} columns"
                )
            grid.append([_cell(v) for v in given] + [None] * (len(names) - len(given)))
            if len(grid) > MAX_ROWS:
                raise ValueError(f"table {name!r} has more than {MAX_ROWS:,} rows")
            size += len(names) + sum(len(str(v)) for v in grid[-1] if v is not None)
            if self._size + size > MAX_CHARS:
                raise ValueError(f"more than {MAX_CHARS:,} characters from one file")
        self._add("table", where, size, name=str(name).strip(), columns=names, rows=grid)

    def problem(self, text: str) -> None:
        """Report content that could not be read; it is shown with the file."""
        self._problems.append(" ".join(str(text).split()))

    def result(self) -> dict[str, Any]:
        """Return everything collected, for the build."""
        return {"title": self._title, "parts": self._parts, "problems": self._problems}


def _run(script: Path, source: Path, output: Path) -> None:
    """Load a script, let its operator read one file and write down the result."""
    here = sys.modules[__name__]
    # The script finds this module under its usual name, wherever it runs.
    package = ModuleType("deepontology")
    package.__path__ = []
    package.operators = here  # type: ignore[attr-defined]
    sys.modules["deepontology"] = package
    sys.modules["deepontology.operators"] = here
    module = ModuleType("operator_script")
    module.__file__ = str(script)
    sys.modules["operator_script"] = module
    exec(compile(script.read_bytes(), script.name, "exec"), module.__dict__)  # noqa: S102
    if len(_found) != 1:
        raise ValueError("a script must have exactly one function with @operator")
    doc = Document()
    _found[0](source, doc)
    result = json.dumps(doc.result(), ensure_ascii=False)
    output.write_text(result, encoding="utf-8", errors="replace")


if __name__ == "__main__":
    _run(*(Path(x) for x in sys.argv[1:4]))
