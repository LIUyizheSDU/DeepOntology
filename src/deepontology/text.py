"""Tokenization, query terms and token estimates for Chinese and English text."""

from __future__ import annotations

import logging
import os
import re
import warnings
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .i18n import pick, workspace_language
from .model import normalize

_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_WORD = re.compile(r"[A-Za-z0-9_]+")
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*[A-Za-z0-9]|\d{2,}")
_KEEP = re.compile(r"[\w\u3400-\u9fff]")

#: Function and question words that carry no lookup value in a query.
STOPWORDS = frozenset(
    """
    的 了 是 吗 呢 啊 吧 么 和 与 及 或 在 对 把 被 给 从 到 为 以 其 之 也 都 就 还 并
    怎么 怎样 如何 什么 哪些 哪个 哪里 哪 多少 几 是否 有没有 能否 可否 请 请问 帮 帮我
    我 我们 你 你们 他 她 它 需要 要 想 可以 能 应该 一下 一个 这个 那个 这些 那些
    相关 关于 以及 进行 有 没有 的话 时候 情况 问题 一些 所有 每个 吗？
    the a an of to in for and or is are be how what which who do does did with on by
    from at as it this that these those can should please about
    if when then than there their its into not no any all will would i we you my our your me us
    has have had been was were being also such may per
    """.split()
)


#: Names that only mean something inside one document: "本公司", "甲方", "附件1".
_LOCAL_NAME = re.compile(
    r"(本|该|我|贵)(公司|集团|单位|部门|部|司|行|院|校|所|店|级|协议|合同|办法|制度|规定|细则|标准|规范"
    r"|指引|指南|报告|方案|计划|预案|项目|项目部|系统|服务|法|条例|通知|手册|名录|目录|保函|表|文件|基金|平台)"
    r"|公司|集团|企业|单位|[甲乙丙丁双]方|母公司|上市公司"
    r"|(附件|附表|附录|appendix|annex)[\s\d一二三四五六七八九十a-z.\-]*"
    r"|(the|this|our) (company|group|department|agreement|contract|policy|project|system|document)"
    r"|party [a-d]",
    re.IGNORECASE,
)


def is_local_name(name: str) -> bool:
    """Tell whether a name means nothing outside the document that uses it."""
    return _LOCAL_NAME.fullmatch(name.strip()) is not None


def _singular(word: str) -> str:
    """Drop the plural ending of an English word, so that "requests" finds "request"."""
    if len(word) < 4 or not word.isascii() or not word.isalpha() or word.endswith(("ss", "us")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    return word[:-1] if word.endswith("s") else word


#: Letters that decide whether two English words belong together, as in approval and approved.
_STEM = 6


def pairs(text: str) -> set[str]:
    """Return what two texts are compared by: character pairs, or word stems in English."""
    if workspace_language() == "en" and not _CJK.search(text):
        words = _WORD.findall(text.replace(",", "").casefold())
        return {_singular(x)[:_STEM] for x in words if x not in STOPWORDS}
    flat = normalize(text)
    return {flat[i : i + 2] for i in range(len(flat) - 1)}


_SENTENCE = re.compile(r"\n+|(?<=[。！？；])")
_SENTENCE_EN = re.compile(r"\n+|(?<=[。！？；])|(?<=[.!?;])\s+(?=[A-Z\"“(])")


def sentences(text: str) -> list[str]:
    """Split a text at line breaks and after sentences."""
    return pick(_SENTENCE, _SENTENCE_EN).split(text)


def cache_dir() -> Path:
    """Return the per-user cache directory for models and tokenizer data."""
    root = os.environ.get("DEEPONTOLOGY_CACHE")
    path = Path(root) if root else Path.home() / ".cache" / "deepontology"
    path.mkdir(parents=True, exist_ok=True)
    return path


def estimate_tokens(text: str) -> int:
    """Estimate model tokens: one per CJK character, one per other word."""
    if not text:
        return 0
    return max(1, len(_CJK.findall(text)) + len(_WORD.findall(text)))


def identifiers(text: str) -> list[str]:
    """Return code-like words such as ``emp_id``, ``KR3`` or ``8510``."""
    return list(dict.fromkeys(m.group(0).casefold() for m in _IDENTIFIER.finditer(text)))


class Tokenizer:
    """Wrap a private jieba tokenizer that learns workspace names."""

    def __init__(self) -> None:
        self._jieba: Any = None
        self._words: set[str] = set()

    def _engine(self) -> Any:
        if self._jieba is None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                import jieba

            jieba.setLogLevel(logging.WARNING)
            engine = jieba.Tokenizer()
            folder = cache_dir()
            engine.tmp_dir = str(folder) if os.access(folder, os.W_OK) else None
            self._jieba = engine
            for word in sorted(self._words):
                engine.add_word(word, freq=100000)
        return self._jieba

    def add_words(self, words: Iterable[str]) -> None:
        """Keep business names whole when tokenizing documents and queries."""
        fresh = {w.strip() for w in words if len(w.strip()) >= 2} - self._words
        if not fresh:
            return
        self._words |= fresh
        if self._jieba is not None:
            for word in sorted(fresh):
                self._jieba.add_word(word, freq=100000)

    def tokens(self, text: str) -> list[str]:
        """Split text into lower-case search tokens, keeping all content words."""
        if not text:
            return []
        out: list[str] = []
        english = workspace_language() == "en"
        for raw in self._engine().cut_for_search(text):
            token = raw.strip().casefold()
            if token and _KEEP.search(token):
                out.append(_singular(token) if english else token)
        return out

    def index_text(self, *parts: str) -> str:
        """Return space-joined tokens for an FTS5 column."""
        return " ".join(t for part in parts for t in self.tokens(part))

    def query_terms(self, text: str) -> list[str]:
        """Return distinct content terms of a query, longest first."""
        terms = [t for t in self.tokens(text) if t not in STOPWORDS]
        terms = [t for t in terms if len(t) > 1 or not _CJK.match(t)]
        return sorted(dict.fromkeys(terms), key=lambda t: (-len(t), t))


def fts_query(terms: Iterable[str]) -> str:
    """Build an FTS5 OR expression with every term quoted as a phrase."""
    quoted = ['"' + t.replace('"', '""') + '"' for t in terms if t]
    return " OR ".join(quoted)


def contains_name(query: str, name: str) -> bool:
    """Whether a normalized name of at least two characters appears in a query."""
    key = normalize(name)
    return len(key) >= 2 and key in normalize(query)


def clip(text: str, limit: int) -> str:
    """Collapse whitespace and cut text to *limit* characters."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"
