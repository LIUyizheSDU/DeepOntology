"""Two languages: the one a user reads commands in, and the one a workspace is written in.

The Chinese sentence in the code is the key of its translation in ``locale/en.json``.
``t`` is for people at the command line. ``w`` is for everything that belongs to a
workspace: prompts, what a build stores, and what agents get. They usually agree, but a
person may read English messages about Chinese documents.
"""

from __future__ import annotations

import json
import locale
import os
import re
from contextvars import ContextVar
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Literal, TypeVar, get_args
from zipfile import BadZipFile, ZipFile

T = TypeVar("T")
Language = Literal["zh", "en"]
LANGUAGES: tuple[Language, ...] = get_args(Language)
VARIABLE = "DEEPONTOLOGY_LANG"

_state: dict[str, Language] = {"interface": "zh", "workspace": "zh"}
#: Overrides the interface language for one request of the browser.
_asked: ContextVar[Language | None] = ContextVar("asked", default=None)


@cache
def _words() -> dict[str, str]:
    text = (files(__package__) / "locale" / "en.json").read_text(encoding="utf-8")
    words: dict[str, str] = json.loads(text)
    return words


def _say(language: Language, text: str, args: tuple[object, ...]) -> str:
    if language == "en":
        text = _words().get(text, text)
    return text.format(*args) if args else text


def t(text: str, *args: object) -> str:
    """Return a message for the person at the keyboard."""
    return _say(interface(), text, args)


def w(text: str, *args: object) -> str:
    """Return a text in the language of the workspace."""
    return _say(_state["workspace"], text, args)


def use(language: Language) -> None:
    """Set the language of messages for this process."""
    _state["interface"] = language


def work_in(language: str) -> None:
    """Set the language of the workspace; processes of a pool need this too."""
    _state["workspace"] = "en" if language == "en" else "zh"


def interface() -> Language:
    """Return the language of messages."""
    return _asked.get() or _state["interface"]


def workspace_language() -> Language:
    """Return the language set by :func:`work_in`."""
    return _state["workspace"]


def pick(chinese: T, english: T) -> T:
    """Return what fits the language of the workspace, such as a pattern for rule words."""
    return english if _state["workspace"] == "en" else chinese


def answer_in(language: str) -> None:
    """Set the language of messages for the current thread only."""
    _asked.set("en" if language == "en" else "zh")


def preferred(workspace: Language | None = None) -> Language:
    """Choose a language: the variable, then the workspace, then the system."""
    wish = os.environ.get(VARIABLE, "").strip().casefold()
    if wish.startswith(LANGUAGES):
        return "en" if wish.startswith("en") else "zh"
    if workspace:
        return workspace
    names = [os.environ.get(x, "") for x in ("LC_ALL", "LC_MESSAGES", "LANG")]
    name = next((x for x in names if x), "") or (locale.getlocale()[0] or "")
    return "zh" if name.casefold().startswith(("zh", "chinese")) else "en"


_CJK = re.compile(r"[\u3400-\u9fff]")
_LATIN = re.compile(r"[A-Za-z]+")


def language_of(texts: list[str]) -> Language:
    """Tell which language most of some texts is in; one Chinese character is about half a word."""
    chinese = sum(len(_CJK.findall(x)) for x in texts)
    latin = sum(len(_LATIN.findall(x)) for x in texts)
    if not chinese and not latin:
        return preferred()
    return "en" if latin > chinese else "zh"


#: File types whose text can be read as it is, and Office files with the parts that hold text.
_PLAIN = {".md", ".txt", ".csv", ".tsv", ".json", ".html", ".htm"}
_PACKED = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/sharedStrings.xml",
    ".pptx": "ppt/slides/slide1.xml",
}
_TAG = re.compile(r"<[^>]*>")


def _beginning(path: Path, size: int = 20_000) -> str:
    """Return some text from the start of a file without parsing it properly."""
    try:
        part = _PACKED.get(path.suffix.casefold())
        if part is None:
            with path.open("rb") as stream:
                return stream.read(size).decode("utf-8", "ignore")
        with ZipFile(path) as archive, archive.open(part) as stream:
            return _TAG.sub(" ", stream.read(5 * size).decode("utf-8", "ignore"))
    except (OSError, KeyError, BadZipFile):
        return ""


def language_of_files(root: Path, paths: list[str]) -> Language:
    """Tell the language of a workspace from file names and the start of some files."""
    names = [Path(p).with_suffix("").as_posix() for p in paths]
    opened = [p for p in paths if Path(p).suffix.casefold() in {*_PLAIN, *_PACKED}]
    some = opened[:: max(1, len(opened) // 40)][:40]
    return language_of([*names, *(_beginning(root / p) for p in some)])


def origin_text(applies: str) -> str:
    """Write a stored origin, "kind；发布：…；适用：…", in the language of the workspace."""
    parts = []
    for part in applies.split("；") if applies else []:
        label, sep, rest = part.partition("：")
        parts.append(w(label + sep) + rest if sep and len(label) == 2 else w(part))
    return w("；").join(parts)
