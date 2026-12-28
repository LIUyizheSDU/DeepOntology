"""Check quotes and numbers against the source without a model."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence

from ..i18n import pick
from ..text import pairs, sentences
from .work import Seg

#: Marks that models drop or add when they copy text.
_IGNORED = set("*|`#_\"'“”‘’「」")
_GAP = re.compile(r"…+|\.{3,}|⋯+")
_CN_DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}
_COUNTED = "个日天月年元人次份级倍周名条项家层台种小时分钟工作季度万亿折成"
_CN_NUMBER = re.compile(rf"[零〇一二两三四五六七八九十百千]+(?=[{_COUNTED}])")
_NUMBER = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_EN_DIGITS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "sixty": 60, "ninety": 90,
}  # fmt: skip
_EN_NUMBER = re.compile(rf"\b(?:{'|'.join(_EN_DIGITS)})\b", re.IGNORECASE)
_SCALE = {"万": 10_000.0, "亿": 100_000_000.0, "千": 1000.0}


def _flat(text: str) -> tuple[str, list[int]]:
    """Fold a text for matching and keep the original position of each character."""
    out: list[str] = []
    where: list[int] = []
    for n, raw in enumerate(text):
        for ch in unicodedata.normalize("NFKC", raw).casefold():
            if ch.isspace() or ch in _IGNORED:
                continue
            out.append(ch)
            where.append(n)
    return "".join(out), where


def find_quote(quote: str, text: str) -> str:
    """Return the passage of *text* that a quote copies, or an empty string."""
    needle, _ = _flat(quote)
    if len(needle) < 2:
        return ""
    flat, where = _flat(text)
    at = flat.find(needle)
    if at < 0:
        return ""
    return text[where[at] : where[at + len(needle) - 1] + 1].strip()


def place_quote(quote: str, segments: Sequence[Seg], first: str = "") -> list[tuple[str, str]]:
    """Locate a quote as (segment ID, exact text) pairs; empty when it is made up.

    A quote with an ellipsis is split and every part must be found.
    """
    parts = [p for p in _GAP.split(quote) if len(_flat(p)[0]) >= 2]
    ordered = sorted(segments, key=lambda s: s.id != first)
    out: list[tuple[str, str]] = []
    for part in parts:
        for seg in ordered:
            found = find_quote(part, seg.piece.text)
            if found:
                out.append((seg.id, found))
                break
        else:
            return []
    return out


_DUTY = re.compile(
    r"应当|应该|应在|应于|须|必须|不得|不予|严禁|禁止|方可|一律|不超过|超过|至少|最多|不低于"
    r"|不少于|以内|以上|以下|负责|审批|批准|有权|为准|包干|标准"
    r"|\bmust\b|\bshall\b|\brequired\b|\bnot allowed\b",
    re.IGNORECASE,
)
_DUTY_EN = re.compile(
    _DUTY.pattern
    + r"|\bshould\b|\bmay not\b|\bmay only\b|\bprohibited\b|\brequires?\b|\bresponsible\b"
    r"|\bapprov(?:al|es?|ed)\b|\bno (?:more|less|later) than\b|\bat least\b|\bat most\b|\bup to\b"
    r"|\bmore than\b|\bless than\b|\bexceed(?:s|ing)?\b|\bwithin\b|\bprevails?\b",
    re.IGNORECASE,
)
_MARKER = re.compile(r"^\W*(?:第?[\d一二三四五六七八九十]+(?:\.\d+)*[条章节款项、.．)）]\W*)+")


def uncited(
    text: str, quotes: Iterable[str], claims: Sequence[str], *, strict: bool, limit: int = 40
) -> list[str]:
    """Return sentences that look like rules and that no quote or claim covers.

    *strict* is for official documents: it also returns every line with a number
    that no claim states, even if the line was quoted. A table of limits is
    easily quoted once and summed up as "limits depend on the rank".
    """
    parts = [_flat(s)[0] for s in [*quotes, *claims]]
    known = {x for s in [*quotes, *claims] for x in pairs(pick(_flat(s)[0], s))}
    out: list[str] = []
    for raw in sentences(text):
        sentence = raw.strip()
        flat = _flat(sentence)[0]
        if len(flat) > 400:
            continue
        if strict and missing_numbers(_MARKER.sub("", sentence), claims):
            out.append(sentence)
            continue
        if len(flat) < 8 or sentence.startswith("|") or not pick(_DUTY, _DUTY_EN).search(sentence):
            continue
        if any(flat in p for p in parts):
            continue
        said = pairs(pick(flat, sentence))
        if len(said & known) < 0.6 * len(said):
            out.append(sentence)
    return out[:limit]


def _chinese(text: str) -> int:
    total, digit = 0, 0
    for ch in text:
        if ch in _CN_UNITS:
            total += (digit or 1) * _CN_UNITS[ch]
            digit = 0
        else:
            digit = digit * 10 + _CN_DIGITS[ch] if digit else _CN_DIGITS[ch]
    return total + digit


def numbers(text: str, *, articles: bool = True) -> list[set[float]]:
    """Return each number of a text with its possible readings, scaled or not.

    Without *articles* a lone 一 is skipped, since 一个 is usually no number.
    """
    text = unicodedata.normalize("NFKC", text)

    def convert(m: re.Match[str]) -> str:
        word = m.group(0)
        return word if word == "一" and not articles else f" {_chinese(word)}"

    text = _CN_NUMBER.sub(convert, text)
    text = pick(text, _EN_NUMBER.sub(lambda m: str(_EN_DIGITS[m.group(0).casefold()]), text))
    out = []
    for match in _NUMBER.finditer(text):
        value = float(match.group(0).replace(",", ""))
        readings = {value}
        after = text[match.end() : match.end() + 1]
        if after in _SCALE:
            readings.add(round(value * _SCALE[after], 6))
        if after == "%":
            readings.add(round(value / 100, 9))
        out.append(readings)
    return out


def missing_numbers(claim: str, sources: Iterable[str]) -> list[float]:
    """Return numbers of a claim that none of the source texts contain."""
    known: set[float] = set()
    for text in sources:
        for readings in numbers(text):
            known |= readings
    return [min(r) for r in numbers(claim, articles=False) if not r & known]


def widen(missing: Sequence[float], segment: Seg) -> str:
    """Return the line of a segment that holds the missing numbers, if one does."""
    for line in re.split(r"\n|(?<=[。；;])", segment.piece.text):
        held: set[float] = set()
        for readings in numbers(line):
            held |= readings
        if line.strip() and set(missing) <= held and len(line) <= 400:
            return line.strip()
    return ""
