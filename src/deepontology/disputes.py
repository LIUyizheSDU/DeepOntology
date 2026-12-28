"""Say which side of an open contradiction to work with until a person has decided.

The answer is worked out from the map alone, without a model: who wrote the files and since
when they hold. Where that settles nothing, there is no default and the reader gets all sides.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import TYPE_CHECKING, NamedTuple

from .i18n import w

if TYPE_CHECKING:
    from .model import Dispute, Source
    from .store import Map

INTERNAL = "内部制度"
CONTRACT = "合同或协议"
LAW = "外部法规或政府文件"
#: Files that inform or serve as a form, but do not bind the people of the workspace.
_LOOSE_KINDS = {"参考资料", "模板"}
_LOOSE_ROLES = {"example", "draft", "template"}

_DATE = re.compile(
    r"(20\d\d)\s*[-./年]\s*(1[0-2]|0?[1-9])(?!\d)(?:\s*[-./月]\s*(3[01]|[12]\d|0?[1-9])(?!\d))?"
)
_ENGLISH_DATE = re.compile(
    r"(?:(\d{1,2})\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
    r"\s+(?:(\d{1,2}),?\s+)?(20\d\d)",
    re.I,
)
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


class Reading(NamedTuple):
    """The side to work with, or none, and why."""

    side: int | None
    why: str


def _kind(source: Source) -> str:
    kind = source.applies.split("；")[0]
    return "" if "：" in kind else kind


def _said(source: Source, name: str) -> str:
    """Return one of the facts a source states about itself."""
    return next(
        (x.split("：", 1)[1] for x in source.applies.split("；") if x.startswith(name + "：")), ""
    )


def since(source: Source) -> str:
    """Return the date a source names for itself, as year-month or year-month-day."""
    text = source.applies.partition("时间：")[2]
    if found := _DATE.search(text):
        return "-".join(x.zfill(2) for x in found.groups() if x)
    if found := _ENGLISH_DATE.search(text):
        month = f"{_MONTHS.index(found[2].lower()) + 1:02}"
        day = found[1] or found[3]
        return f"{found[4]}-{month}" + (f"-{int(day):02}" if day else "")
    return ""


def _binds(source: Source) -> bool:
    kind = _kind(source)
    if kind in _LOOSE_KINDS:
        return False
    return bool(kind) or source.role not in _LOOSE_ROLES


def _latest(sides: dict[int, list[Source]]) -> tuple[int, str] | None:
    """Return the side that holds since the latest date, when the dates can be compared."""
    issuers = {name for files in sides.values() for s in files if (name := _said(s, "发布"))}
    kinds = {_kind(s) for files in sides.values() for s in files}
    # Contracts and papers of different authors stand beside each other: none replaces another.
    if len(issuers) > 1 or CONTRACT in kinds:
        return None
    dates = {n: max(map(since, files)) for n, files in sides.items()}
    order = sorted(dates, key=lambda n: dates[n], reverse=True)
    last, before = dates[order[0]], dates[order[1]]
    if not all(dates.values()) or last.startswith(before) or last > dt.date.today().isoformat():
        return None
    return order[0], last


def reading(m: Map, d: Dispute) -> Reading:
    """Choose the side to work with until somebody decides."""
    if d.kind == "unclear":
        return Reading(None, w("可能只是适用情形不同，按任务涉及的那份文件选"))
    files = {
        n: [m.sources[m.segments[r.segment].source] for i in ids for r in m.notes[i][1].evidence]
        for n, ids in enumerate(d.sides)
    }
    paths = [{s.path for s in found} for found in files.values()]
    none = Reading(None, w("文件没有写明以哪条为准，按任务涉及的那份文件选"))
    if not all(paths) or set.intersection(*paths):
        return none
    binding = {n: found for n, found in files.items() if any(map(_binds, found))}
    if len(binding) == 1:
        (side,) = binding
        # A law is not this workspace's own rule, so it is no default against one of its forms.
        if all(_kind(s) == LAW for s in binding[side]):
            return none
        return Reading(side, w("另一边是参考资料、模板或草稿"))
    if len(binding) < 2:
        return none
    if found := _latest(binding):
        return Reading(found[0], w("日期较新，{0}", found[1]))
    internal = [n for n, found in binding.items() if any(_kind(s) == INTERNAL for s in found)]
    if len(internal) == 1 and not any(_kind(s) == LAW for x in binding.values() for s in x):
        return Reading(internal[0], w("出自内部制度"))
    return none
