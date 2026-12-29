"""Commands for operators, the readers a user writes for further file formats."""

from __future__ import annotations

import argparse
import json
from typing import Any

import tomlkit
from pydantic import ValidationError
from tomlkit.items import AoT, Array

from .build.blocks import Parsed
from .build.config import Config
from .build.operators import FOLDER, NAME, Operator, OperatorError, Operators, run
from .build.parsers import ParseError, Sheet
from .i18n import t, work_in
from .manage import described, dump, say
from .project import FAILED, USAGE, CliError, Project
from .settings import _change, _done, _explain, _project

PREVIEW = 6000

SCRIPT_TEXT = '''\
"""读取 {match}。

写好后先看提取结果：deepontology operator test 文件
没有问题再同意它运行：deepontology operator trust {name}
"""

from pathlib import Path

from deepontology.operators import Document, operator


# 需要第三方包时加上 requires=["包名==版本"]；每份文件默认最多运行 120 秒，可以用 timeout 修改。
@operator(match={match})
def read(path: Path, doc: Document) -> None:
    # 按阅读顺序添加内容。where 写明它在原文件的什么位置，图谱会把它作为出处。
    #
    # doc.title("文档标题")
    # doc.heading("第一章", level=1, where="第 1 页")
    # doc.text("一段正文", where="第 1 页")
    # doc.table("任务表", ["任务", "负责人"], [["调研", "李工"]], where="第 2 页")
    # doc.problem("第 3 页是图片，没有读取")
    raise NotImplementedError("算子还没有写完")
'''


def operator(args: argparse.Namespace) -> int:
    """Create, list, try or trust operators."""
    project = _project()
    try:
        config = Config.load(project.config)
        if args.action == "new":
            return _new(project, config, args)
        if args.action == "add":
            return _add(project, args)
        operators = Operators.load(project.folder, config)
        if args.action == "test":
            work_in(config.language or "zh")
            return _test(project, operators, args)
        if args.action == "trust":
            return _trust(operators, args)
        return _list(operators, args)
    except ValidationError as error:
        raise CliError(_explain(error), code=USAGE) from error
    except OperatorError as error:
        raise CliError(str(error), code=USAGE) from error


def _new(project: Project, config: Config, args: argparse.Namespace) -> int:
    name = args.name.removesuffix(".py")
    if not NAME.fullmatch(name):
        raise CliError(t("算子的文件名只能用文字、数字、- 和 _：{0}", args.name), code=USAGE)
    path = project.folder / FOLDER / f"{name}.py"
    if path.exists() or any(c.name == name for c in config.operators):
        raise CliError(t("已经有算子 {0}", name), code=USAGE)
    match = args.match[0] if len(args.match) == 1 else args.match
    text = t(SCRIPT_TEXT).replace("{name}", name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        text.replace("{match}", json.dumps(match, ensure_ascii=False)), encoding="utf-8"
    )
    say(t("已创建 {0}", path))
    say(t("写好后用 deepontology operator test 文件 查看提取结果"))
    return _done(args, name=name, script=str(path))


def _add(project: Project, args: argparse.Namespace) -> int:
    entry: dict[str, Any] = {
        "name": args.name,
        "match": args.match[0] if len(args.match) == 1 else args.match,
        "command": args.run_command,
        "output": args.output,
    }
    if args.timeout is not None:
        entry["timeout"] = args.timeout

    if (project.folder / FOLDER / f"{args.name}.py").exists():
        raise CliError(t("已经有算子 {0}", args.name), code=USAGE)

    def add(doc: Any) -> None:
        table = tomlkit.table()
        table.update(entry)
        table.trivia.indent = "\n"
        old = doc.get("operators")
        if old is None or (isinstance(old, Array) and not old):
            doc["operators"] = old = tomlkit.aot()
        if not isinstance(old, AoT):
            raise CliError(
                t("配置里的 operators 写法不能自动修改"), t("请直接编辑 {0}", project.config)
            )
        if any(x.get("name") == args.name for x in old):
            raise CliError(
                t("已经有算子 {0}", args.name), t("请直接编辑 {0}", project.config), USAGE
            )
        old.append(table)

    operators = Operators.load(project.folder, _change(project, add))
    item = operators.get(args.name)
    # The user has just typed the command, there is nothing more to agree to.
    operators.trust([item])
    say(t("已添加算子 {0}：{1}", item.name, described(item)))
    say(t("先用 deepontology operator test 文件 查看提取结果"))
    return _done(args, name=item.name, trusted=True)


def _row(item: Operator, strange: set[str]) -> dict[str, Any]:
    row: dict[str, Any] = {"name": item.name, "match": list(item.match)}
    if item.script:
        row |= {"script": item.script, "requires": list(item.requires)}
    else:
        row |= {"command": list(item.command), "output": item.output}
    return row | {"timeout": item.timeout, "trusted": item.name not in strange}


def _list(operators: Operators, args: argparse.Namespace) -> int:
    strange = {o.name for o in operators.untrusted()}
    if args.json:
        dump([_row(o, strange) for o in operators.items])
        return 0
    for o in operators.items:
        state = t("还没有同意运行") if o.name in strange else t("可以运行")
        print(t("｜").join([o.name, t("、").join(o.match), state, described(o)]))
    if not operators.items:
        say(t('还没有算子，用 deepontology operator new 名称 --match "*.扩展名" 新建'))
    return 0


def _trust(operators: Operators, args: argparse.Namespace) -> int:
    if not args.names and not args.all:
        raise CliError(t("请写上算子的名称，或加 --all"), code=USAGE)
    items = operators.items if args.all else [operators.get(n) for n in args.names]
    operators.trust(items)
    for o in items:
        say(t("已同意运行 {0}：{1}", o.name, described(o)))
    say(t("代码一有改动，就需要重新同意"))
    return _done(args, trusted=[o.name for o in items])


def _test(project: Project, operators: Operators, args: argparse.Namespace) -> int:
    rows: list[dict[str, Any]] = []
    used: dict[str, Operator] = {}
    for given in args.files:
        path = given.expanduser().resolve()
        if not path.is_file():
            raise CliError(t("没有这个文件：{0}", given), code=USAGE)
        inside = path.is_relative_to(project.root)
        name = path.relative_to(project.root).as_posix() if inside else path.name
        item = operators.get(args.name) if args.name else operators.of(name)
        if item is None:
            raise CliError(
                t("没有算子匹配 {0}", name),
                t("用 --name 指定一个，或修改它的 match"),
                USAGE,
            )
        used[item.name] = item
        try:
            parsed, sheets = run(item, path)
        except ParseError as error:
            rows.append({"file": name, "operator": item.name, "error": str(error)})
            continue
        rows.append(_result(name, item, parsed, sheets, PREVIEW // len(args.files)))
    failed = [r for r in rows if "error" in r or not r["characters"]]
    if args.json:
        dump(rows)
    else:
        for row in rows:
            _show(row)
    strange = [o.name for o in operators.untrusted() if o.name in used]
    if strange and not failed:
        say(t("结果没有问题的话，运行 deepontology operator trust {0}", " ".join(strange)))
    return FAILED if failed else 0


def _result(
    name: str, item: Operator, parsed: Parsed, sheets: list[Sheet], room: int
) -> dict[str, Any]:
    lines, left = [], room
    for block in parsed.blocks:
        line = f"[{block.locator}] {block.text}"
        if left <= 0:
            break
        lines.append(line if len(line) <= left else f"{line[:left]}…")
        left -= len(line)
    return {
        "file": name,
        "operator": item.name,
        "title": parsed.title,
        "issue": parsed.issue,
        "characters": sum(len(b.text) for b in parsed.blocks),
        "headings": sum(b.kind == "heading" for b in parsed.blocks),
        "tables": [
            {"name": s.name, "columns": s.grid[0] if s.grid else [], "rows": len(s.grid) - 1}
            if s.known
            else {"name": s.name, "rows": len(s.grid)}
            for s in sheets
        ],
        "preview": lines,
        "complete": left > 0,
    }


def _show(row: dict[str, Any]) -> None:
    print(f"# {row['file']}")
    if "error" in row:
        print(t("没有读出来：{0}", row["error"]))
        return
    print(
        t(
            "算子 {0}，{1} 个字符，{2} 个标题，{3} 个表",
            row["operator"],
            row["characters"],
            row["headings"],
            len(row["tables"]),
        )
    )
    if row["title"]:
        print(t("标题：{0}", row["title"]))
    if row["issue"]:
        print(t("说明：{0}", row["issue"]))
    for table in row["tables"]:
        columns = t("、").join(str(c) for c in table.get("columns", []))
        print(t("表「{0}」{1} 行　{2}", table["name"], table["rows"], columns))
    print("---")
    print("\n".join(row["preview"]))
    if not row["complete"]:
        print(t("（后面还有内容）"))
    print()
