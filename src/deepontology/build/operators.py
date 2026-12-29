"""Run the readers a user has written for formats this package cannot read, or reads badly.

There are two kinds. A command turns a file into a supported format, and the usual reader takes
over. A script tells headings, texts and tables itself, see :mod:`deepontology.operators`. Both
only replace the parsing step: what follows sees the same blocks as for any other file.

Operators are code from the workspace. They run only after the user has agreed to exactly this
code, in a process of their own, on a copy of the file, and only during a build.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pathspec import GitIgnoreSpec

from .. import operators as api
from ..credentials import config_home
from ..i18n import t, w
from ..project import FOLDER as PROJECT
from ..text import clip
from .blocks import Block, Parsed
from .config import Config
from .parsers import AUDIO, GRIDS, IMAGE, SUPPORTED, ParseError, Sheet, parse, sheets_of
from .tables import table_block

FOLDER = "operators"
TRUST = "operators.json"
NAME = re.compile(r"[\w-]{1,60}")
#: What a converting command can hand over: everything that needs no further conversion.
CONVERTED = SUPPORTED - IMAGE - AUDIO - {".doc", ".ppt"}
#: Settings that must not reach foreign code by accident. The code still runs as the user.
_PRIVATE = re.compile(r"KEY|TOKEN|SECRET|PASSW|CREDENTIAL", re.IGNORECASE)
_MESSAGE = 300
MAX_RESULT = 200_000_000
_HALF = re.compile("[\ud800-\udfff]")


class OperatorError(ValueError):
    """An operator that cannot be used; the message says why."""


@dataclass(frozen=True)
class Operator:
    """One reader and the files it is for."""

    name: str
    match: tuple[str, ...]
    #: Identifies what is run; the user agrees to it, and results are kept under it.
    digest: str
    timeout: float = 120
    script: str = ""
    requires: tuple[str, ...] = ()
    command: tuple[str, ...] = ()
    #: Extension of the file a command writes.
    output: str = ""
    version: str = ""

    def key(self, path: str) -> str:
        """Identify a result; a script sees the name of the file and may use it."""
        name = path.rsplit("/", 1)[-1] if self.script else ""
        return hashlib.sha256(f"{self.digest}\0{name}".encode()).hexdigest()


def _script_digest(code: bytes) -> str:
    return hashlib.sha256(b"script\0" + code).hexdigest()


def _command_digest(parts: Iterable[str], output: str, version: str) -> str:
    """Cover the command and the scripts it names, but not installed programs."""
    known: list[object] = [*(parts := list(parts)), output, version]
    for i, part in enumerate(parts):
        path = Path(part)
        if i and path.is_absolute() and path.is_file():
            known.append(hashlib.sha256(path.read_bytes()).hexdigest())
    return hashlib.sha256(json.dumps(known, ensure_ascii=False).encode()).hexdigest()


def _patterns(value: object, name: str) -> tuple[str, ...]:
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, list | tuple) or not items:
        raise OperatorError(t("算子 {0} 没有写明 match", name))
    for item in items:
        if not isinstance(item, str) or not item.strip() or item.lstrip().startswith(("!", "#")):
            raise OperatorError(t("算子 {0} 的 match 不能用：{1}", name, item))
    return tuple(items)


def read_script(path: Path) -> Operator:
    """Learn what a script is for without running it."""
    name = path.stem
    if not NAME.fullmatch(name):
        raise OperatorError(t("算子的文件名只能用文字、数字、- 和 _：{0}", path.name))
    code = path.read_bytes()
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as error:
        raise OperatorError(t("算子 {0} 有语法错误：{1}", name, error)) from error
    found: list[ast.Call] = []
    for node in tree.body:
        for mark in node.decorator_list if isinstance(node, ast.FunctionDef) else ():
            call = mark.func if isinstance(mark, ast.Call) else mark
            if getattr(call, "id", getattr(call, "attr", "")) != "operator":
                continue
            if not isinstance(mark, ast.Call):
                raise OperatorError(t("算子 {0} 没有写明 match", name))
            found.append(mark)
    if len(found) != 1:
        raise OperatorError(t("算子 {0} 里要有且只有一个带 @operator 的函数", name))
    try:
        given: dict[str, Any] = {k.arg or "": ast.literal_eval(k.value) for k in found[0].keywords}
        if found[0].args:
            given["match"] = ast.literal_eval(found[0].args[0])
    except ValueError as error:
        raise OperatorError(t("算子 {0} 的 @operator 参数要直接写值，不能计算", name)) from error
    unknown = given.keys() - {"match", "requires", "timeout"}
    if unknown:
        raise OperatorError(
            t("算子 {0} 的 @operator 没有这个参数：{1}", name, ", ".join(sorted(unknown)))
        )
    requires, timeout = given.get("requires", ()), given.get("timeout", 120)
    if isinstance(requires, str):
        requires = [requires]
    if not isinstance(requires, list | tuple) or not all(
        isinstance(x, str) and x.strip() and not x.startswith("-") for x in requires
    ):
        raise OperatorError(t("算子 {0} 的 requires 要写包名", name))
    if isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0:
        raise OperatorError(t("算子 {0} 的 timeout 要写秒数", name))
    return Operator(
        name=name,
        match=_patterns(given.get("match"), name),
        digest=_script_digest(code),
        timeout=float(timeout),
        script=str(path.resolve()),
        requires=tuple(requires),
    )


class Operators:
    """All operators of a workspace: commands of the configuration, then scripts."""

    def __init__(self, items: Iterable[Operator], folder: Path) -> None:
        self.items = list(items)
        self.folder = folder
        self._specs = [
            (o, GitIgnoreSpec.from_lines(p.casefold() for p in o.match)) for o in self.items
        ]

    @classmethod
    def load(cls, folder: Path, config: Config) -> Operators:
        """Read the operators that belong to a build folder."""
        items = []
        for c in config.operators:
            parts = tuple(c.command)
            items.append(
                Operator(
                    name=c.name,
                    match=_patterns(c.match, c.name),
                    digest=_command_digest(parts, c.output, c.version),
                    timeout=c.timeout,
                    command=parts,
                    output=c.output,
                    version=c.version,
                )
            )
        items += [read_script(p) for p in sorted((folder / FOLDER).glob("*.py"))]
        seen: set[str] = set()
        for item in items:
            if item.name in seen:
                raise OperatorError(t("有两个算子都叫 {0}", item.name))
            seen.add(item.name)
        return cls(items, folder)

    def of(self, path: str) -> Operator | None:
        """Return the operator for a path; of several that match, the last one."""
        flat = path.casefold()
        return next((o for o, spec in reversed(self._specs) if spec.match_file(flat)), None)

    def of_all(self, paths: Iterable[str]) -> tuple[Operator, str] | None:
        """Return the operator for identical files, and the first path that has one."""
        return next(((o, p) for p in paths if (o := self.of(p))), None)

    def get(self, name: str) -> Operator:
        """Return an operator by name."""
        for item in self.items:
            if item.name == name:
                return item
        raise OperatorError(t("没有算子 {0}", name))

    def untrusted(self) -> list[Operator]:
        """Return the operators whose present code the user has not agreed to."""
        agreed = {} if self._home_inside() else _agreed().get(str(self.folder.resolve()), {})
        return [o for o in self.items if agreed.get(o.name) != o.digest]

    def trust(self, items: Iterable[Operator]) -> None:
        """Remember, outside the workspace, that the user agrees to this code."""
        if self._home_inside():
            raise OperatorError(t("同意记录不能放在工作区里：{0}", config_home()))
        known = _agreed()
        here = known.setdefault(str(self.folder.resolve()), {})
        here.update({o.name: o.digest for o in items})
        path = config_home() / TRUST
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}.part")
        part.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, path)

    def _home_inside(self) -> bool:
        """Whether the workspace could bring its own record of what was agreed to."""
        folder = self.folder.resolve()
        workspace = folder.parent if folder.name == PROJECT else folder
        return config_home().resolve().is_relative_to(workspace)

    def fingerprint(self) -> list[list[object]]:
        """Return what decides about the result, in order: of several, the last one reads."""
        return [[o.name, list(o.match), o.digest] for o in self.items]


def _agreed() -> dict[str, dict[str, str]]:
    try:
        data = json.loads((config_home() / TRUST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# -------------------------------------------------------------------- running


def _leave(*_: object) -> None:
    raise KeyboardInterrupt


@contextmanager
def _ended_with_us() -> Iterator[None]:
    """Turn a polite end of this process into an exception, so that the child is ended too."""
    try:
        before = signal.signal(signal.SIGTERM, _leave)
    except ValueError:  # Not in the main thread.
        yield
        return
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, before)


def _call(command: list[str], folder: Path, timeout: float) -> None:
    """Run a command to its end, and end everything it has started when it takes too long."""
    env = {k: v for k, v in os.environ.items() if not _PRIVATE.search(k)}
    log = folder / "log"
    group = os.name == "posix"
    with log.open("wb") as stream, _ended_with_us():
        try:
            child = subprocess.Popen(
                command,
                cwd=folder / "work",
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                start_new_session=group,
            )
        except OSError as error:
            raise ParseError(w("无法运行 {0}：{1}", command[0], error.strerror)) from error
        try:
            code = child.wait(timeout)
        except subprocess.TimeoutExpired as error:
            raise ParseError(w("运行超过 {0:g} 秒", timeout)) from error
        finally:
            if group:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            elif child.poll() is None:
                # Windows: end the children of the program too.
                tree = ["taskkill", "/F", "/T", "/PID", str(child.pid)]
                subprocess.run(tree, capture_output=True, check=False)
                child.kill()
            child.wait()
    if code:
        with log.open("rb") as end:
            end.seek(max(0, log.stat().st_size - 4000))
            lines = end.read().decode("utf-8", "replace").strip().splitlines()
        last = next((x.strip() for x in reversed(lines) if x.strip()), "")
        raise ParseError(last[:_MESSAGE] or w("退出码 {0}", code))


def _converted(item: Operator, source: Path, folder: Path) -> Path:
    """Let a command write another format and return the file it made."""
    if _command_digest(item.command, item.output, item.version) != item.digest:
        raise ParseError(w("算子在建图期间被修改"))
    out = folder / "out"
    out.mkdir()
    target = out / f"output{item.output}"
    places = {"{input}": source, "{outdir}": out, "{output}": target}
    command = []
    for part in item.command:
        for key, value in places.items():
            part = part.replace(key, str(value))
        command.append(part)
    _call(command, folder, item.timeout)
    if target.is_file():
        return target
    made = [p for p in out.rglob("*") if p.is_file() and p.suffix.casefold() == item.output]
    if len(made) != 1:
        raise ParseError(w("命令应当写出一个 {0} 文件，实际有 {1} 个", item.output, len(made)))
    return made[0]


def _scripted(item: Operator, source: Path, folder: Path) -> dict[str, Any]:
    """Let a script read a file and return what it told."""
    # The code that runs is the code that was agreed to, even if the file changes meanwhile.
    code = Path(item.script).read_bytes()
    if _script_digest(code) != item.digest:
        raise ParseError(w("算子在建图期间被修改"))
    script, output = folder / f"{item.name}.py", folder / "result.json"
    script.write_bytes(code)
    python = [sys.executable]
    if item.requires:
        uv = shutil.which("uv")
        if uv is None:
            raise ParseError(w("安装算子需要的包要用 uv，没有找到它"))
        python = [uv, "run", "--no-project", "--quiet", "--python", sys.executable]
        python += [x for name in item.requires for x in ("--with", name)] + ["python"]
    command = [*python, "-I", "-X", "utf8", str(Path(api.__file__).resolve())]
    _call([*command, str(script), str(source), str(output)], folder, item.timeout)
    if not output.is_file():
        raise ParseError(w("算子没有给出结果"))
    if output.stat().st_size > MAX_RESULT:
        raise ParseError(w("算子给出的内容太多"))
    # Half characters, as in some broken files, cannot be stored.
    text = _HALF.sub("\ufffd", output.read_text(encoding="utf-8"))
    data: dict[str, Any] = json.loads(text)
    return data


def _parsed(data: dict[str, Any]) -> tuple[Parsed, list[Sheet]]:
    """Turn what a script told into the common form."""
    out = Parsed(title=clip(data["title"], 200), issue=w("；").join(data["problems"]))
    sheets: list[Sheet] = []
    names: set[str] = set()
    for number, part in enumerate(data["parts"], 1):
        # A semicolon joins the places of one passage, see join_locators.
        where = clip(part["where"].replace(";", ","), 200) or f"part:{number}"
        if part["kind"] == "heading":
            block = Block(kind="heading", text=part["text"], level=part["level"], locator=where)
        elif part["kind"] == "text":
            block = Block(text=part["text"], locator=where)
        else:
            base = clip(part["name"], 80) or w("表{0}", len(sheets) + 1)
            name, n = base, 1
            while name in names:
                n += 1
                name = f"{base} ({n})"
            names.add(name)
            sheet = Sheet(name, [part["columns"], *part["rows"]], known=True)
            block, table = table_block(sheet.grid, name, where, known=True)
            sheets.append(sheet)
            if table is not None:
                out.tables.append(table)
        out.blocks.append(block)
    texts = any(b.kind == "text" for b in out.blocks)
    out.meta["kind"] = "table" if sheets and not texts else "doc"
    return out, sheets


def run(item: Operator, path: Path) -> tuple[Parsed, list[Sheet]]:
    """Read one file with an operator; also return its tables with all rows."""
    with tempfile.TemporaryDirectory(prefix="deepontology-") as name:
        folder = Path(name)
        for part in ("in", "work"):
            (folder / part).mkdir()
        try:
            # A copy, with a plain name for commands: some write next to it or trip over blanks.
            source = folder / "in" / (path.name if item.script else f"input{path.suffix}")
            shutil.copyfile(path, source)
            if item.script:
                parsed, sheets = _parsed(_scripted(item, source, folder))
            else:
                made = _converted(item, source, folder)
                parsed = parse(made)
                sheets = sheets_of(made)[0] if item.output in GRIDS else []
                if parsed.needs:
                    # Pages are read later from the original file, which has another format.
                    parsed.needs, parsed.vision_pages = "", []
                parsed.meta["kind"] = _kind(item.output)
        except ParseError as error:
            raise ParseError(w("算子 {0}：{1}", item.name, error)) from error
    parsed.meta["operator"] = item.name
    if not parsed.blocks and not parsed.issue:
        parsed.issue = w("没有可读取的文字")
    return parsed, sheets


def _kind(suffix: str) -> str:
    from .inventory import kind_of

    return kind_of(f"x{suffix}")
