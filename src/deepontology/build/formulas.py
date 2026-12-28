"""Describe the formulas of a sheet by the range they fill, not cell by cell.

A formula copied down a column is one rule: its references move with the cell.
Two cells hold the same rule when their formulas agree relative to where they stand.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from ..i18n import w

_TOKEN = re.compile(
    r"\"[^\"]*\""  # Text in a formula is no reference.
    r"|'[^']*'!|\[[^\]]*\]"
    r"|(?<![A-Za-z0-9_.])(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})(?![A-Za-z0-9_(.])"
)


@dataclass(frozen=True)
class Filled:
    """One rule and the block of cells it fills; rows and columns count from 0."""

    top: int
    bottom: int
    left: int
    right: int
    #: The formula as written in the first cell.
    formula: str
    #: The formula as written in the last cell.
    last: str = ""

    @property
    def cells(self) -> int:
        """Return how many cells the block has."""
        return (self.bottom - self.top + 1) * (self.right - self.left + 1)

    @property
    def place(self) -> str:
        """Return the block the way a spreadsheet names it."""
        first = f"{letters(self.left)}{self.top + 1}"
        return first if self.cells == 1 else f"{first}:{letters(self.right)}{self.bottom + 1}"

    def __str__(self) -> str:
        if self.cells == 1:
            return f"{self.place} {self.formula}"
        if self.last == self.formula:
            return w("{0} {1}（都相同）", self.place, self.formula)
        # Without the last formula a block reads as one formula for all of its cells.
        end = f"{letters(self.right)}{self.bottom + 1}"
        return w(
            "{0} {1}（引用随单元格移动，{2} 为 {3}）", self.place, self.formula, end, self.last
        )


def letters(column: int) -> str:
    """Return the letters of a column counted from 0."""
    out = ""
    column += 1
    while column:
        column, rest = divmod(column - 1, 26)
        out = chr(65 + rest) + out
    return out


def _number(name: str) -> int:
    value = 0
    for letter in name.upper():
        value = value * 26 + ord(letter) - 64
    return value - 1


def relative(formula: str, row: int, column: int) -> str:
    """Write the references of a formula as distances from its own cell."""

    def swap(found: re.Match[str]) -> str:
        if found[4] is None:
            return found[0]
        across = f"${found[2].upper()}" if found[1] else f"[{_number(found[2]) - column}]"
        down = f"${found[4]}" if found[3] else f"[{int(found[4]) - 1 - row}]"
        return f"C{across}R{down}"

    return _TOKEN.sub(swap, formula)


def references(text: str) -> set[str]:
    """Return the cells a formula or a sentence about it names, without dollar signs."""
    return {f"{x[2]}{x[4]}".upper() for x in _TOKEN.finditer(text) if x[4] is not None}


def filled(formulas: Mapping[tuple[int, int], str]) -> list[Filled]:
    """Join cells with the same rule into blocks, in reading order."""
    runs: dict[tuple[int, int, str], list[int]] = defaultdict(list)
    first: dict[tuple[int, int], str] = {}
    columns: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for (r, c), formula in sorted(formulas.items()):
        columns[c].append((r, relative(formula, r, c)))
        first[(r, c)] = formula
    for c, cells in columns.items():
        start = 0
        for i in range(1, len(cells) + 1):
            last = cells[i - 1]
            if i < len(cells) and cells[i] == (last[0] + 1, last[1]):
                continue
            runs[(cells[start][0], last[0], last[1])].append(c)
            start = i
    out: list[Filled] = []
    for (top, bottom, _), found in runs.items():
        found.sort()
        left = found[0]
        for i, c in enumerate(found):
            if i + 1 == len(found) or found[i + 1] != c + 1:
                out.append(Filled(top, bottom, left, c, first[(top, left)], first[(bottom, c)]))
                left = found[i + 1] if i + 1 < len(found) else 0
    return sorted(out, key=lambda x: (x.top, x.left))
