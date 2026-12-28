"""Fetch more material for a model request: cross-references, search, columns."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from pathlib import PurePosixPath

from ..i18n import pick, w
from ..model import normalize
from ..store import Map
from ..text import clip, fts_query
from .schemas import Need
from .work import Seg, Work

_NUMERAL = r"[0-9一二两三四五六七八九十百]+"
_CLAUSE = re.compile(rf"第\s*{_NUMERAL}\s*[条章节款]|附[件表录]\s*{_NUMERAL}")
_CLAUSE_EN = re.compile(
    r"\b(?:article|section|clause|chapter|appendix|annex|schedule)\s+(?:\d+(?:\.\d+)*|[A-Z]\b|[IVX]+\b)",
    re.I,
)
_TITLE = re.compile(r"《([^《》\n]{2,60})》")
_TITLE_EN = re.compile(r"[“\"]([^“”\"\n]{4,80})[”\"]")
#: A reference only counts when the text sends the reader there.
_POINTER = re.compile(
    r"(?:见|参照|参见|按照|按|依据|根据|依照|执行|符合|详见|规定于)[^。；\n]{0,24}$"
)
_POINTER_EN = re.compile(
    r"\b(?:see|under|per|refer to|according to|in accordance with|in line with|set out in"
    r"|specified in|defined in|subject to|pursuant to)\b[^.;\n]{0,40}$",
    re.I,
)
_DATE_OR_VERSION = re.compile(
    r"[（(【\[_\-\s]*(?:v?\d[\d.年月日\-_]*|试行|修订.?|最新.?)[)）\]】]*", re.I
)


def _plain(name: str) -> str:
    return _DATE_OR_VERSION.sub("", normalize(name))


class Lookup:
    """Find segments by reference, search or ID, and column facts by name."""

    def __init__(self, work: Work, evidence: Map) -> None:
        self.work = work
        self.map = evidence
        self.by_title: dict[str, list[str]] = defaultdict(list)
        for d in work.docs.values():
            for name in {PurePosixPath(d.path).stem, d.content.title}:
                if len(_plain(name)) >= 4:
                    self.by_title[_plain(name)].append(d.uid)
        self.cited: dict[str, int] = defaultdict(int)
        for d in work.docs.values():
            names: set[str] = set()
            for seg in work.of_doc[d.uid]:
                names.update(_plain(t) for t in pick(_TITLE, _TITLE_EN).findall(seg.piece.text))
            for name in names:
                for uid in self.by_title.get(name, []):
                    if uid != d.uid:
                        self.cited[uid] += 1

    def file(self, title: str) -> str:
        """Return the uid of the file a title names, if that is unambiguous."""
        name = _plain(PurePosixPath(title).stem if "/" in title else title)
        found = self.by_title.get(name, [])
        if not found and len(name) >= 5:
            found = [u for key, uids in self.by_title.items() if name in key for u in uids]
        return found[0] if len(set(found)) == 1 else ""

    def clause(self, uid: str, name: str) -> Seg | None:
        """Find the segment of a file that holds a clause or an annex."""
        wanted = normalize(name)
        inline = None
        for seg in self.work.of_doc[uid]:
            heads = [normalize(h) for h in [*seg.piece.heading_path, seg.piece.title]]
            if any(h.startswith(wanted) for h in heads):
                return seg
            for line in seg.piece.text.splitlines():
                if normalize(line).lstrip("*#").startswith(wanted):
                    inline = inline or seg
        return inline

    def references(self, segs: Iterable[Seg], limit: int = 3) -> list[Seg]:
        """Return passages that the given segments explicitly send the reader to."""
        segs = list(segs)
        inside = {s.id for s in segs}
        found: dict[str, Seg] = {}
        for seg in segs:
            text = seg.piece.text
            for match in pick(_CLAUSE, _CLAUSE_EN).finditer(text):
                if pick(_POINTER, _POINTER_EN).search(
                    text[max(0, match.start() - 30) : match.start()]
                ):
                    clause = self.clause(seg.uid, match.group(0))
                    if clause and clause.id not in inside:
                        found.setdefault(clause.id, clause)
        return list(found.values())[:limit]

    def search(self, query: str, limit: int = 3, skip: Iterable[str] = ()) -> list[Seg]:
        """Full-text search over all segments."""
        terms = self.map.tokenizer.query_terms(query)
        skipped = set(skip)
        out: list[Seg] = []
        if not terms:
            return out
        for _, target, field, _ in self.map.fts(fts_query(terms), 40):
            seg = self.work.segs.get(target)
            if field == "segment" and seg and target not in skipped:
                out.append(seg)
            if len(out) == limit:
                break
        return out

    def column(self, query: str, uid: str) -> str:
        """Describe the columns whose names occur in a query, own file first."""
        wanted = normalize(query)
        lines: list[str] = []
        docs = [self.work.docs[uid]] + [d for u, d in self.work.docs.items() if u != uid]
        for doc in docs:
            for table in doc.content.tables:
                for c in table.columns:
                    name = normalize(c.name)
                    if len(name) < 2 or name not in wanted:
                        continue
                    facts = [w("{0}，填写率 {1:.0%}，{2} 种取值", c.type, c.filled, c.distinct)]
                    facts += [w("每行不同")] if c.unique else []
                    facts += [w("取值：") + w("、").join(c.values)] if c.values else []
                    facts += [w("范围 {0} 至 {1}", c.low, c.high)] if c.low else []
                    facts += [w("公式 {0}", c.formula)] if c.formula else []
                    lines.append(
                        w("{0} / {1} / {2}：{3}", doc.path, table.name, c.name, w("；").join(facts))
                    )
            if len(lines) >= 4 or (doc.uid == uid and lines):
                break
        return "\n".join(lines[:4])

    def fulfil(
        self, need: Need, uid: str, names: dict[str, Seg], skip: Iterable[str] = ()
    ) -> tuple[list[Seg], str]:
        """Answer one request with segments or a short text; both may be empty."""
        query = need.query.strip()
        if need.kind == "table":
            return [], self.column(query, uid)
        if need.kind == "segment":
            for name, seg in names.items():
                if re.search(rf"(?<![\w.]){re.escape(name)}(?![\w.])", query):
                    row = self.work.of_doc[seg.uid]
                    near = row[max(0, seg.index - 1) : seg.index + 2]
                    return [s for s in near if s.id not in set(skip)], ""
        if need.kind in {"reference", "segment"}:
            title = pick(_TITLE, _TITLE_EN).search(query)
            target = self.file(title.group(1) if title else query) or ("" if title else uid)
            clause = pick(_CLAUSE, _CLAUSE_EN).search(query)
            named = self.clause(target, clause.group(0)) if target and clause else None
            if named:
                return [named], ""
            if target and target != uid:
                hits = [s for s in self.search(query, 40) if s.uid == target][:2]
                return hits or self.work.of_doc[target][:1], ""
        return self.search(query, skip=skip), ""

    @staticmethod
    def line(seg: Seg, limit: int = 1200) -> str:
        """Render a segment for a prompt, without its name."""
        text = seg.piece.text
        body = text if len(text) <= limit else text[:limit] + w("……（后文略）")
        return w("（{0}，{1}）\n{2}", seg.path, clip(seg.label, 80) or seg.piece.locator, body)
