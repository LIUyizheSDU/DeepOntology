"""List workspace files and record why a file is left out."""

from __future__ import annotations

import hashlib
import os
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from pathspec import GitIgnoreSpec

from ..i18n import w
from .parsers import AUDIO, CODE, IMAGE, SUPPORTED

IGNORE_FILE = ".ontologyignore"
SKIP_DIRS = {
    *(".git .hg .svn node_modules bower_components __pycache__ site-packages".split()),
    *(".venv venv .tox .mypy_cache .pytest_cache .ruff_cache .idea .vscode .cache".split()),
    *("__MACOSX $RECYCLE.BIN".split()),
    # Our own folder and those of agents and editors.
    *(".deepontology .claude .codex .cursor .gemini".split()),
}
SKIP_FILES = {"thumbs.db", "desktop.ini", ".ds_store", IGNORE_FILE}
LOCK_FILES = {
    *("package-lock.json yarn.lock pnpm-lock.yaml poetry.lock uv.lock composer.lock".split()),
}
TABLES = {".xlsx", ".xlsm", ".xls", ".csv", ".tsv"}
DATA = {".json", ".jsonl"}
MAX_BYTES = 300_000_000


@dataclass(frozen=True)
class Found:
    """One file on disk."""

    path: str
    size: int
    mtime_ns: int
    #: Empty when the file takes part in the build.
    reason: str = ""


def kind_of(path: str) -> str:
    """Classify a path as doc, table, data, code, image or audio."""
    suffix = Path(path).suffix.casefold()
    for kind, suffixes in (
        ("table", TABLES),
        ("data", DATA),
        ("code", CODE),
        ("image", IMAGE),
        ("audio", AUDIO),
    ):
        if suffix in suffixes:
            return kind
    return "doc"


def _reason(name: str, size: int, readable: bool = False) -> str:
    lowered = name.casefold()
    if lowered in SKIP_FILES or name.startswith(("~$", "._", ".~")):
        return w("系统或临时文件")
    if name.startswith("."):
        return w("隐藏文件")
    if lowered in LOCK_FILES or lowered.endswith((".min.js", ".min.css", ".map", ".d.ts")):
        return w("自动生成的文件")
    suffix = Path(name).suffix.casefold()
    if suffix not in SUPPORTED and not readable:
        return w("不支持的格式 {0}", suffix or w("（无扩展名）"))
    if size == 0:
        return w("空文件")
    if size > MAX_BYTES:
        return w("文件过大")
    return ""


def scan(
    root: Path, ignore: Iterable[str] = (), readable: Callable[[str], object] = lambda _: None
) -> list[Found]:
    """Walk the workspace in a fixed order, never following symbolic links.

    *readable* tells whether a user's operator reads a file whose format is not supported.
    """
    patterns = list(ignore)
    local = root / IGNORE_FILE
    if local.is_file():
        patterns += local.read_text(encoding="utf-8").splitlines()
    spec = GitIgnoreSpec.from_lines(patterns)
    out: list[Found] = []
    for folder, dirs, files in os.walk(root):
        base = Path(folder).relative_to(root).as_posix()
        prefix = "" if base == "." else f"{base}/"
        kept = []
        for name in sorted(dirs):
            if name in SKIP_DIRS or name.endswith(".egg-info"):
                out.append(Found(f"{prefix}{name}/", 0, 0, w("依赖、缓存或版本库目录")))
            elif spec.match_file(f"{prefix}{name}/"):
                out.append(Found(f"{prefix}{name}/", 0, 0, w("用户忽略")))
            elif not (Path(folder) / name).is_symlink():
                kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            path = Path(folder) / name
            relative = f"{prefix}{name}"
            try:
                relative.encode("utf-8")
                stat = path.lstat()
            except (OSError, UnicodeEncodeError):
                out.append(Found(relative.encode("utf-8", "replace").decode(), 0, 0, w("无法访问")))
                continue
            if path.is_symlink() or not path.is_file():
                out.append(Found(relative, 0, 0, w("符号链接或特殊文件")))
                continue
            if spec.match_file(relative):
                reason = w("用户忽略")
            else:
                reason = _reason(name, stat.st_size, bool(readable(relative)))
            out.append(Found(relative, stat.st_size, stat.st_mtime_ns, reason))
    return out


def unsupported(paths: Iterable[str]) -> dict[str, int]:
    """Count files by extension for which only an operator could help."""
    names = [Path(p) for p in paths if not p.endswith("/")]
    kinds = Counter(p.suffix.casefold() for p in names if not p.name.startswith("."))
    return {k: n for k, n in kinds.most_common() if k and k not in SUPPORTED}


def file_hash(path: Path) -> str:
    """Return the SHA-256 of a file."""
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()
