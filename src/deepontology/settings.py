"""Commands that change settings: auth, config, rule; and files, which shows their effect."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from collections import Counter
from collections.abc import Callable, Iterator
from getpass import getpass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import tomlkit
from pathspec import GitIgnoreSpec
from pydantic import ValidationError
from tomlkit.items import AoT, Array

from .credentials import key_file, key_name, key_source, remove_key, save_key, saved_keys
from .manage import dump, interactive, say
from .project import FOLDER, NO_MAP, USAGE, CliError, Project, find_project

if TYPE_CHECKING:
    from .build.config import Config

TERMS = "guide.terms."
SHOWN = 60


def _project() -> Project:
    project = find_project(Path.cwd())
    if project is None or not project.config.is_file():
        raise CliError(
            "这里还没有配置", "在工作区里运行 deepontology init，或用 -C 指定工作区", NO_MAP
        )
    return project


def _done(args: argparse.Namespace, **result: Any) -> int:
    """Finish a change; messages went to standard error."""
    if args.json:
        dump(result)
    return 0


# ------------------------------------------------------------------ auth


def auth(args: argparse.Namespace) -> int:
    """Save, list or remove the API keys of this user."""
    try:
        if args.action == "list":
            return _auth_list(args)
        name = key_name(args.name) if args.name else _wanted_key()
        if args.action == "remove":
            if not remove_key(name):
                raise CliError(f"没有保存过 {name}")
            say(f"已删除 {name}")
            return _done(args, name=name)
        save_key(name, _secret(args, name))
    except ValueError as error:
        raise CliError(str(error), code=USAGE) from error
    say(f"已保存 {name}，存放在 {key_file()}，只有你能读")
    if key_source(name) == "env":
        say(f"注意：环境变量 {name} 也有值，会优先使用它")
    return _done(args, name=name)


def _wanted_key() -> str:
    """Return the name the configuration of this workspace asks for."""
    from .build.config import Config

    project = find_project(Path.cwd())
    if project is not None and project.config.is_file():
        try:
            models = Config.load(project.config).models
        except (OSError, tomllib.TOMLDecodeError, ValidationError):
            models = {}
        if "default" in models:
            return models["default"].api_key_env
    return "DEEPSEEK_API_KEY"


def _secret(args: argparse.Namespace, name: str) -> str:
    if args.from_file:
        return str(args.from_file.expanduser().read_text(encoding="utf-8"))
    if args.stdin:
        return sys.stdin.read()
    if not interactive():
        raise CliError(
            "没有终端可以输入密钥",
            "请在自己的终端里运行这条命令，或用 --from-file 文件、--stdin",
            USAGE,
        )
    return getpass(f"{name}（输入时不显示）：", sys.stderr)


def _auth_list(args: argparse.Namespace) -> int:
    names = sorted({*saved_keys(), _wanted_key()})
    rows = [{"name": n, "source": key_source(n) or None} for n in names]
    if args.json:
        dump(rows)
        return 0
    where = {"env": "来自环境变量", "saved": "已保存", None: "没有"}
    for row in rows:
        print(f"{row['name']}　{where[row['source']]}")
    return 0


# ---------------------------------------------------------------- config


def _split(key: str) -> list[str]:
    """Split a dotted name; the name of a term may itself contain dots."""
    if key.startswith(TERMS) and len(key) > len(TERMS):
        return ["guide", "terms", key[len(TERMS) :]]
    parts = key.split(".")
    if not all(parts):
        raise CliError(f"不是有效的名称：{key}", "例如 limits.extract_tokens", USAGE)
    return parts


def _flat(value: Any, prefix: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict) and value:
        for k, v in value.items():
            yield from _flat(v, f"{prefix}.{k}" if prefix else str(k))
    else:
        yield prefix, value


def _explain(error: ValidationError) -> str:
    lines = []
    for e in error.errors()[:3]:
        where = ".".join(str(x) for x in e["loc"])
        unknown = e["type"] == "extra_forbidden"
        lines.append(f"{where}：{'没有这个选项' if unknown else e['msg']}")
    return "；".join(lines)


def _change(project: Project, change: Callable[[Any], None]) -> Config:
    """Edit the file in place, keeping comments; an invalid result is not written."""
    from .build.config import Config

    try:
        doc = tomlkit.parse(project.config.read_text(encoding="utf-8"))
    except tomlkit.exceptions.ParseError as error:
        raise CliError(f"配置文件有误 {project.config}：{error}") from error
    change(doc)
    text = tomlkit.dumps(doc)
    found = Config.model_validate(tomllib.loads(text))
    part = project.config.with_suffix(".part")
    part.write_text(text, encoding="utf-8")
    os.replace(part, project.config)
    return found


def _table(doc: Any, parts: list[str]) -> Any:
    for name in parts:
        if name not in doc:
            doc[name] = tomlkit.table()
        doc = doc[name]
        if not isinstance(doc, dict):
            raise CliError(f"{name} 不是一组选项", code=USAGE)
    return doc


def _meanings(text: str) -> list[Any]:
    """Return what a value on the command line may mean: TOML first, then plain text."""
    try:
        return [tomllib.loads(f"v = {text}")["v"], text]
    except tomllib.TOMLDecodeError:
        return [text]


def _assign(project: Project, pairs: list[tuple[str, str]]) -> None:
    first: ValidationError | None = None
    # Two readings of every value; mixing them is not needed in practice.
    for plain in (False, True):

        def change(doc: Any, plain: bool = plain) -> None:
            for key, text in pairs:
                *path, name = _split(key)
                _table(doc, path)[name] = _meanings(text)[-1 if plain else 0]

        try:
            _change(project, change)
            return
        except ValidationError as error:
            first = first or error
    assert first is not None
    raise CliError(f"没有修改：{_explain(first)}", "用 deepontology config list 查看选项", USAGE)


def config(args: argparse.Namespace) -> int:
    """Show or change the configuration of a workspace."""
    from .build.config import Config

    project = _project()
    if args.action == "path":
        print(project.config)
        return 0
    if args.action == "set":
        if len(args.pairs) % 2:
            raise CliError("名称和值要成对出现", "例如 config set limits.tables 200", USAGE)
        pairs = list(zip(args.pairs[::2], args.pairs[1::2], strict=True))
        if any(k.endswith("api_key") for k, _ in pairs):
            raise CliError("密钥不写在配置里", "用 deepontology auth set 保存", USAGE)
        _assign(project, pairs)
        say(f"已修改 {'、'.join(k for k, _ in pairs)}")
        return _done(args, changed=[k for k, _ in pairs])
    if args.action in {"add", "unset"}:
        return _edit_list(project, args)
    try:
        found = Config.load(project.config)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CliError(f"配置文件有误 {project.config}：{error}") from error
    except ValidationError as error:
        raise CliError(f"配置文件有误 {project.config}：{_explain(error)}") from error
    data = found.model_dump(mode="json")
    if args.action == "get":
        value: Any = data
        for part in _split(args.key):
            if not isinstance(value, dict) or part not in value:
                raise CliError(f"没有这个选项：{args.key}", code=USAGE)
            value = value[part]
        if isinstance(value, str):
            print(value)
        else:
            dump(value)
        return 0
    if args.json:
        dump(data)
        return 0
    for key, value in _flat({k: v for k, v in data.items() if k != "files"}):
        print(f"{key} = {json.dumps(value, ensure_ascii=False)}")
    print(f"文件规则 {len(found.files)} 条，用 deepontology rule list 查看")
    return 0


def _edit_list(project: Project, args: argparse.Namespace) -> int:
    *path, name = _split(args.key)

    def change(doc: Any) -> None:
        table = _table(doc, path)
        if args.action == "add":
            old = table.get(name, [])
            if not isinstance(old, list):
                raise CliError(f"{args.key} 不是列表", "用 config set 修改", USAGE)
            table[name] = [*old, *(v for v in args.values if v not in old)]
        elif name not in table:
            raise CliError(f"配置里没有写 {args.key}")
        elif args.values:
            table[name] = [v for v in table[name] if v not in args.values]
        else:
            del table[name]

    try:
        _change(project, change)
    except ValidationError as error:
        raise CliError(f"没有修改：{_explain(error)}", code=USAGE) from error
    say(f"已修改 {args.key}")
    return _done(args, changed=[args.key])


# ------------------------------------------------------------------ rule

READINGS = {"auto": "自动", "full": "细读", "search": "只供搜索", "ignore": "忽略"}


def _describe(rule: Any) -> str:
    parts = [f"{'、'.join(rule.match)}"]
    given = rule.model_fields_set
    parts += [READINGS[rule.read]] if "read" in given else []
    parts += [f"类型 {rule.type}"] if rule.type else []
    parts += [f"效力 {rule.authority}"] if rule.authority else []
    parts += [] if rule.send else ["不发送给模型"]
    parts += [f"说明：{rule.note}"] if rule.note else []
    return "｜".join(parts)


def rule(args: argparse.Namespace) -> int:
    """List, add or remove rules for files."""
    from .build.config import Config
    from .build.guidance import FileRules
    from .build.inventory import scan

    project = _project()
    if args.action == "add":
        entry: dict[str, Any] = {"match": args.match[0] if len(args.match) == 1 else args.match}
        for name in ("read", "type", "authority", "note"):
            if getattr(args, name) is not None:
                entry[name] = getattr(args, name)
        if args.send is not None:
            entry["send"] = args.send
        if len(entry) == 1:
            raise CliError("规则还没有内容", "加上 --read、--type、--note 或 --no-send", USAGE)

        def add(doc: Any) -> None:
            table = tomlkit.table()
            table.update(entry)
            table.trivia.indent = "\n"
            rules = doc.get("files")
            if rules is None or (isinstance(rules, Array) and not rules):
                doc["files"] = rules = tomlkit.aot()
            if not isinstance(rules, AoT):
                raise CliError("配置里的 files 写法不能自动修改", f"请直接编辑 {project.config}")
            rules.append(table)

        try:
            rules = _change(project, add).files
        except ValidationError as error:
            raise CliError(f"没有添加：{_explain(error)}", code=USAGE) from error
    elif args.action == "remove":

        def remove(doc: Any) -> None:
            count = len(doc.get("files", []))
            if not 1 <= args.number <= count:
                raise CliError(f"没有第 {args.number} 条规则", "用 rule list 查看编号", USAGE)
            del doc["files"][args.number - 1]
            if count == 1:
                del doc["files"]

        rules = _change(project, remove).files
        say("已删除，重新建图后生效")
        return _done(args, rules=len(rules))
    else:
        try:
            rules = Config.load(project.config).files
        except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
            raise CliError(f"配置文件有误 {project.config}：{error}") from error
    found = Config.load(project.config)
    match = FileRules(rules)
    hits: Counter[int] = Counter()
    for f in scan(project.root, found.scan.ignore):
        if not f.reason:
            hits.update(match.of(f.path).rules)
    if args.action == "add":
        n = len(rules)
        say(f"已添加第 {n} 条，匹配 {hits[n]} 份文件，重新建图后生效")
        if not hits[n]:
            say("提示：没有匹配到文件。写法同 .gitignore，例如 法规/** 或 *.xlsx")
        return _done(args, number=n, files=hits[n])
    if args.json:
        rows = [
            {"number": i, "files": hits[i], **r.model_dump(exclude_unset=True)}
            for i, r in enumerate(rules, 1)
        ]
        dump(rows)
        return 0
    for i, r in enumerate(rules, 1):
        print(f"{i}. {_describe(r)}（{hits[i]} 份）")
    if not rules:
        print('还没有规则。例如：deepontology rule add "法规/**" --read full')
    return 0


# ----------------------------------------------------------------- files

LABELS = {
    "read": "细读",
    "search": "只供搜索",
    "private": "不发送给模型",
    "unreadable": "没有可读的文字",
    "copy": "重复文件",
    "new": "还没建图",
    "ignored": "不参与",
}


def _place(rule: Any, entry: dict[str, Any] | None, reason: str) -> tuple[str, str]:
    """Return how a file is treated, and why."""
    if reason:
        return "ignored", reason
    if rule.read == "ignore":
        return "ignored", "按规则忽略"
    if not rule.send:
        return "private", "按规则只在本地建索引"
    if entry is None:
        return "new", ""
    if "copy_of" in entry:
        return "copy", f"内容同 {entry['copy_of']}"
    why = "、".join(entry["why"])
    if entry["read"]:
        share = min(1.0, entry["read"] / max(1, entry["tokens"]))
        rest = f"，其余：{why}" if why else ""
        return "read", f"{share:.0%} 的文字{rest}"
    if not entry["tokens"]:
        return "unreadable", entry["issue"]
    return "search", why


def files(args: argparse.Namespace) -> int:
    """Show how every file is treated and why."""
    from .build.config import Config
    from .build.enrich import READING
    from .build.guidance import FileRules, fingerprint
    from .build.inventory import scan
    from .build.state import State
    from .manage import SETTINGS

    project = _project()
    try:
        found = Config.load(project.config)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise CliError(f"配置文件有误 {project.config}：{error}") from error
    record: dict[str, Any] = {}
    stale = False
    if (project.folder / "state.sqlite").is_file():
        state = State(project.folder)
        try:
            record = json.loads(state.get(READING) or "{}")
            built = state.get(SETTINGS)
        finally:
            state.close()
        stale = built is not None and built != fingerprint(found)
    match = FileRules(found.files)
    wanted = None
    if args.pattern:
        plain = args.pattern.rstrip("/")
        wanted = GitIgnoreSpec.from_lines([plain])
    rows: list[dict[str, Any]] = []
    for f in scan(project.root, found.scan.ignore):
        if f.path == f"{FOLDER}/" or (wanted and not wanted.match_file(f.path)):
            continue
        treatment = match.of(f.path)
        entry = record.get(f.path)
        kind, why = _place(treatment, entry, f.reason)
        if args.only and kind != args.only:
            continue
        row: dict[str, Any] = {"path": f.path, "treatment": kind, "why": why}
        row["rules"] = treatment.rules
        if entry and "type" in entry:
            row.update({k: entry[k] for k in ("type", "authority", "tokens", "read")})
        rows.append(row)
    if args.json:
        dump({"settings_changed": stale, "files": rows})
        return 0
    counts: Counter[str] = Counter(r["treatment"] for r in rows)
    print("，".join(f"{LABELS[k]} {counts[k]}" for k in LABELS if counts[k]) or "没有匹配的文件")
    for r in rows if args.all else rows[:SHOWN]:
        why = f"：{r['why']}" if r["why"] else ""
        numbers = f"（规则 {'、'.join(map(str, r['rules']))}）" if r["rules"] else ""
        print(f"- {r['path']}　{LABELS[r['treatment']]}{why}{numbers}")
    if len(rows) > SHOWN and not args.all:
        print(f"……另有 {len(rows) - SHOWN} 份，加 --all 全部列出，或写上文件夹、*.xlsx 缩小范围")
    if stale:
        say("配置改过，上面的细读情况来自上一次建图，重新建图后更新。")
    return 0
