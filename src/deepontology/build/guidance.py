"""What the user asked for: rules per file and wishes for the whole map.

Wishes reach only the steps and passages they concern, and they become part of
the key of a stored result only there. Changing one wish therefore repeats the
work it touches, not the whole build. They steer what is read and how names
are understood; checking quotations never sees them.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from pathspec import GitIgnoreSpec

from ..model import SourceRole, normalize
from ..text import Tokenizer
from .config import Authority, Config, FileRule, Reading

#: Passages per wish that are looked at, best first.
PASSAGES = 40
#: Share of the words of a wish that a passage must contain.
SHARE = 0.5


@dataclass
class Treatment:
    """The rules for one file, joined."""

    read: Reading = "auto"
    type: SourceRole | None = None
    authority: Authority | None = None
    notes: list[str] = field(default_factory=list)
    send: bool = True
    #: Numbers of the rules that matched, from 1.
    rules: list[int] = field(default_factory=list)

    @property
    def note(self) -> str:
        """Return all notes as one text."""
        return "；".join(self.notes)


class FileRules:
    """Match paths against the rules of a configuration."""

    def __init__(self, rules: Iterable[FileRule]) -> None:
        self.rules = [(r, GitIgnoreSpec.from_lines(r.match)) for r in rules]

    def of(self, path: str) -> Treatment:
        """Join all rules that match a path."""
        out = Treatment()
        for number, (rule, spec) in enumerate(self.rules, 1):
            if not spec.match_file(path):
                continue
            out.rules.append(number)
            given = rule.model_fields_set
            if "read" in given:
                out.read = rule.read
            if "type" in given:
                out.type = rule.type
            if "authority" in given:
                out.authority = rule.authority
            if "send" in given:
                out.send = rule.send
            if rule.note.strip():
                out.notes.append(" ".join(rule.note.split()))
        return out

    def of_all(self, paths: Iterable[str]) -> Treatment:
        """Join the treatments of identical files: the first path decides, but privacy wins."""
        found = [self.of(p) for p in paths]
        out = found[0]
        out.send = all(t.send for t in found)
        return out


def fingerprint(config: Config) -> str:
    """Return the settings that decide what a map contains, for comparison."""
    parts = {
        "ignore": config.scan.ignore,
        "guide": config.guide.model_dump(),
        "files": [r.model_dump() for r in config.files],
        "limits": config.limits.model_dump(),
    }
    return json.dumps(parts, ensure_ascii=False, sort_keys=True)


def skeleton_wishes(config: Config) -> str:
    """Return the wishes that shape domains and core entities."""
    guide = config.guide
    lines = []
    if guide.about.strip():
        lines.append(f"工作区介绍：{' '.join(guide.about.split())}")
    if guide.focus:
        lines.append(f"特别关心：{'；'.join(guide.focus)}")
    if guide.skip:
        lines.append(f"不需要：{'；'.join(guide.skip)}")
    return "\n".join(lines)


def terms_in(config: Config, text: str) -> list[str]:
    """Return the house meanings of the words that occur in a text."""
    flat = normalize(text)
    return [
        f"“{term}”在这里指：{' '.join(meaning.split())}"
        for term, meaning in sorted(config.guide.terms.items())
        if normalize(term) and normalize(term) in flat
    ]


def concerns(wish: str, text: str, tokenizer: Tokenizer) -> bool:
    """Whether a passage has enough words of a wish to be about it."""
    terms = tokenizer.query_terms(wish)
    flat = normalize(text)
    return bool(terms) and sum(normalize(t) in flat for t in terms) >= SHARE * len(terms)


def about_file(config: Config, text: str, note: str) -> str:
    """Return what the user says about a file and the words in a text."""
    lines = [f"关于这份文件：{note}"] if note else []
    return "\n".join([*lines, *terms_in(config, text)])


def _pairs(text: str) -> set[str]:
    flat = normalize(text)
    return {flat[i : i + 2] for i in range(len(flat) - 1)}


def repeats_the_user(statement: str, quotes: Iterable[str], told: str) -> bool:
    """Whether a statement is taken from the wishes and not from its quotes.

    What the user says about a file is shown as such; it must not come back as a
    fact with that file as its source.
    """
    said = _pairs(statement)
    if not told or not said:
        return False
    from_user = len(said & _pairs(told)) / len(said)
    from_file = len(said & _pairs("\n".join(quotes))) / len(said)
    return from_user >= 0.6 and from_file < from_user / 2


class Searchable(Protocol):
    """Full-text search over the segments of a build."""

    def search(self, query: str, limit: int = 3) -> Sequence[Passage]:
        """Return the best passages for a query."""


class Passage(Protocol):
    """A segment that can be found."""

    @property
    def id(self) -> str:
        """Return the segment ID."""

    @property
    def text(self) -> str:
        """Return the segment text."""


class Wishes:
    """Find the passages each wish is about."""

    def __init__(self, config: Config, lookup: Searchable | None = None) -> None:
        self.config = config
        self.focus: dict[str, list[str]] = {}
        self.skip: dict[str, list[str]] = {}
        #: Wishes without any passage, for the report.
        self.unmet: list[str] = []
        if lookup is None:
            return
        words = Tokenizer()
        guide = config.guide
        for wishes, target in ((guide.focus, self.focus), (guide.skip, self.skip)):
            for wish in wishes:
                near = lookup.search(wish, PASSAGES)
                hits = [p.id for p in near if concerns(wish, p.text, words)]
                for ident in hits:
                    target.setdefault(ident, []).append(wish)
                if not hits and wishes is guide.focus:
                    self.unmet.append(wish)

    def of(self, passages: Sequence[str], text: str, note: str = "") -> str:
        """Return what to tell the model about some passages of one file."""
        lines = [about_file(self.config, text, note)]
        focus = dict.fromkeys(w for p in passages for w in self.focus.get(p, []))
        skip = dict.fromkeys(w for p in passages for w in self.skip.get(p, []) if w not in focus)
        if focus:
            lines.append(f"用户特别关心：{'；'.join(focus)}。与此有关的内容要抽全")
        if skip:
            lines.append(f"用户不需要：{'；'.join(skip)}。只讲这些的内容不要抽取")
        return "\n".join(x for x in lines if x)
