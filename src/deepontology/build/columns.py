"""P7: explain what the rows and columns of data files mean."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict

from ..i18n import pick, w
from ..model import normalize
from .blocks import Column, Table
from .extract import known_entities
from .formulas import references
from .guidance import about_file
from .inventory import kind_of
from .lookup import Lookup
from .quotes import missing_numbers
from .schemas import Card, Skeleton, TableJoin, TableMeaning
from .select import UNREAD, file_roles
from .work import Seg, Work

MAX_COLUMNS = 60
MAX_JOINS = 12
ROUNDS = 1
_GENERIC = {
    "id",
    "序号",
    "编号",
    "名称",
    "备注",
    "日期",
    "时间",
    "状态",
    "类型",
    "name",
    "no",
    "数量",
}
_GENERIC_EN = _GENERIC | {
    "number", "remark", "remarks", "note", "notes", "comment", "comments", "date", "time", "status",
    "type", "quantity", "qty", "title", "description",
}  # fmt: skip
#: Names given to columns without a heading, in either language.
_UNNAMED = re.compile(r"第\d+列|Column \d+")


@dataclass
class Family:
    """Tables with the same columns, explained once."""

    uid: str
    table: Table
    seg: Seg | None
    files: list[str] = field(default_factory=list)
    joins: list[str] = field(default_factory=list)
    score: float = 0.0


class TableResult(BaseModel):
    """The explanation of one family of tables."""

    model_config = ConfigDict(extra="forbid")

    uid: str
    table: str
    files: list[str]
    segment: str = ""
    header_row: int | None = None
    rows: int = 0
    meaning: TableMeaning


def _shape(table: Table) -> tuple[str, ...]:
    return tuple(normalize(c.name) for c in table.columns)


def families(work: Work, cards: dict[str, Card], cited: dict[str, int]) -> list[Family]:
    """Collect distinct table structures from data files, most useful first."""
    roles = file_roles(work)
    found: dict[tuple[str, ...], Family] = {}
    order = sorted(work.docs, key=lambda u: (u not in cards, work.docs[u].path))
    for uid in order:
        doc = work.docs[uid]
        if kind_of(doc.path) not in {"table", "data"} or roles.get(uid) in UNREAD:
            continue
        card = cards.get(uid)
        if card and card.authority == "external" and doc.treatment.read != "full":
            continue
        for table in doc.content.tables:
            named = [c for c in table.columns if not _UNNAMED.match(c.name)]
            if len(named) < 2 or table.rows < 2 or len(named) * 2 < len(table.columns):
                continue
            family = found.get(_shape(table))
            if family is None:
                near = (s for s in work.of_doc[uid] if s.piece.locator == table.locator)
                family = found[_shape(table)] = Family(uid, table, next(near, None))
            if doc.path not in family.files:
                family.files.append(doc.path)
            family.score = max(
                family.score,
                2.0 * min(cited.get(uid, 0), 5)
                + min(len(family.files), 10)
                + min(table.rows, 1000) / 500
                + 2 * any(c.unique for c in named),
            )
    ranked = sorted(found.values(), key=lambda f: (-f.score, f.files[0]))
    limit = work.config.limits.tables
    if len(ranked) > limit:
        work.problem(w("表格理解"), w("超过上限，{0} 种表结构没有解释", len(ranked) - limit))
    return ranked[:limit]


def _similar_values(a: Column, b: Column) -> bool:
    x, y = set(a.values), set(b.values)
    return len(x & y) >= 3 and len(x & y) >= 0.6 * min(len(x), len(y))


def propose_joins(items: list[Family]) -> None:
    """List column pairs that may link two tables; the model picks from them."""
    by_name: dict[str, list[tuple[Family, Column]]] = defaultdict(list)
    for f in items:
        for c in f.table.columns:
            by_name[normalize(c.name)].append((f, c))
    for f in items:
        for c in f.table.columns:
            name = normalize(c.name)
            if name in pick(_GENERIC, _GENERIC_EN) or len(name) < 2 or c.type in {"date", "money"}:
                continue
            for other, target in by_name[name]:
                if other is f or len(f.joins) >= MAX_JOINS:
                    continue
                if target.unique or _similar_values(c, target):
                    unique = w("，对方该列每行不同") if target.unique else ""
                    f.joins.append(
                        f"{c.name} ↔ {other.files[0]} / {other.table.name} / {target.name}{unique}"
                    )


def _structure(table: Table) -> str:
    lines = [w("表 {0}，{1} 行，位置 {2}", table.name, table.rows, table.locator)]
    for c in table.columns[:MAX_COLUMNS]:
        facts = [c.type, w("填写率 {0:.0%}", c.filled), w("{0} 种取值", c.distinct)]
        facts += [w("每行不同")] if c.unique else []
        facts += [w("取值：") + w("、").join(c.values[:12])] if c.values else []
        facts += [w("范围 {0} 至 {1}", c.low, c.high)] if c.low else []
        lines.append(w("- {0}：{1}", c.name, w("，").join(facts)))
    if len(table.columns) > MAX_COLUMNS:
        lines.append(w("- 另有 {0} 列没有列出", len(table.columns) - MAX_COLUMNS))
    return "\n".join(lines)


def _checked(meaning: TableMeaning, family: Family, seen: list[str]) -> TableMeaning:
    """Drop what contradicts the program's facts, and caveats with numbers nobody gave.

    *seen* is all the model could know about the table.
    """
    columns = {c.name: c for c in family.table.columns}
    joins: list[TableJoin] = []
    for j in meaning.joins:
        line = f"{j.column} ↔ "
        if any(x.startswith(line) and j.target_column in x for x in family.joins):
            joins.append(j)
    key = [k for k in meaning.key if k in columns]
    if len(key) == 1 and not columns[key[0]].unique:
        key = []
    cells = {normalize(c.name): references(c.formula) for c in family.table.columns if c.formula}
    known = set().union(*cells.values())
    return meaning.model_copy(
        update={
            "columns": [c for c in meaning.columns if c.column in columns],
            "joins": joins,
            "key": key,
            # A formula said of a column has to be the one in that column.
            "formulas": [
                f
                for f in meaning.formulas
                if cells and references(f.text) <= cells.get(normalize(f.metric), known)
            ],
            "caveats": [
                c.model_copy(update={"columns": [x for x in c.columns if x in columns]})
                for c in meaning.caveats
                if not missing_numbers(c.text, seen)
            ],
            "needs": [],
        }
    )


async def explain(
    work: Work, lookup: Lookup, skeleton: Skeleton, cards: dict[str, Card]
) -> list[TableResult]:
    """Explain every distinct table structure within the limit."""
    items = families(work, cards, lookup.cited)
    propose_joins(items)
    work.say(w("表格理解：{0} 种表结构", len(items)))

    async def one(family: Family) -> TableResult:
        table, uid = family.table, family.uid
        structure = _structure(table)
        sample = clip_lines(family.seg.piece.text, 2500) if family.seg else ""
        formulas = [w("{0}：{1}", c.name, c.formula) for c in table.columns if c.formula]
        told = about_file(work.config, structure, work.docs[uid].treatment.note)
        parts = [uid, structure, sample, *formulas]
        key = work.key("table", TableMeaning, [*parts, told] if told else parts)
        meaning = work.recall(key, TableMeaning)
        if meaning is None:
            card = cards.get(uid)
            info = [w("路径：{0}", family.files[0])]
            if len(family.files) > 1:
                more = w("；").join(family.files[1:6])
                info.append(
                    w("另有 {0} 份文件使用相同的列，例如：{1}", len(family.files) - 1, more)
                )
            if card:
                info.append(w("用途：{0}", card.purpose))
            text = " ".join([family.files[0], structure])
            sections = {
                w("文件信息"): "\n".join(info),
                w("表结构"): structure,
                w("样例行"): sample,
                w("公式"): "\n".join(formulas),
                w("候选关联"): "\n".join(f"- {j}" for j in family.joins),
                w("已知实体"): known_entities(skeleton, card, text),
                w("补充材料"): "",
            }
            for turn in range(ROUNDS + 1):
                meaning = await work.llm.run("table", sections, TableMeaning, wishes=told)
                fresh = []
                for need in meaning.needs if turn < ROUNDS else []:
                    segs, facts = lookup.fulfil(need, uid, {})
                    fresh += [w("查询“{0}”：\n{1}", need.query, facts)] if facts else []
                    fresh += [lookup.line(s, 600) for s in segs[:2]]
                if not fresh:
                    break
                sections[w("补充材料")] = "\n\n".join(fresh)
            assert meaning is not None
            meaning = _checked(meaning, family, [*sections.values(), told])
            work.keep(key, "table", meaning)
        return TableResult(
            uid=uid,
            table=table.name,
            files=family.files,
            segment=family.seg.id if family.seg else "",
            header_row=table.header_row,
            rows=table.rows,
            meaning=meaning,
        )

    return [r for r in await work.each(w("表格理解"), items, one) if r is not None]


def clip_lines(text: str, limit: int) -> str:
    """Cut a text after a whole line."""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit("\n", 1)[0] + "\n……"
