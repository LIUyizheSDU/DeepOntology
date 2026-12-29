"""List what lies on disk below a folder, or under names with wildcards.

A map leaves out empty and unreadable files. Whoever takes stock of a folder needs
them all, as they are now, and has to know whether the list is complete.
"""

from __future__ import annotations

import fnmatch
from collections import Counter
from pathlib import Path, PurePosixPath

from .build.inventory import Found, scan
from .i18n import w
from .store import Map

#: Folders suggested when a name fits several.
MAX_SIMILAR = 8


def clean(target: str) -> str:
    """Return a path as the map writes it."""
    text = target.strip().strip("\"'").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def is_pattern(target: str) -> bool:
    """Whether a target contains a wildcard."""
    return "*" in target or "?" in target


def _inside(m: Map, text: str) -> str:
    """Turn an absolute path below the workspace into a relative one."""
    if m.root is not None and Path(text).is_absolute():
        try:
            return Path(text).relative_to(m.root.resolve()).as_posix()
        except ValueError:
            try:
                return Path(text).relative_to(m.root).as_posix()
            except ValueError:
                return text
    return text


class Listing:
    """The files a folder or a pattern stands for."""

    def __init__(self, m: Map, target: str) -> None:
        self.map = m
        self.live = m.root is not None and m.root.is_dir()
        text = _inside(m, clean(target))
        if self.live and m.root is not None:
            self.files = scan(m.root)
        else:
            self.files = [Found(p, 1, 0) for s in m.sources.values() for p in [s.path, *s.copies]]
        self.folder = ""
        self.similar: list[str] = []
        if is_pattern(text):
            self._match(text)
        else:
            self._enter(text.strip("/"))

    def _match(self, pattern: str) -> None:
        # A pattern without a folder looks at names everywhere.
        pattern = pattern.removeprefix("/")
        whole = "/" in pattern
        if pattern.endswith("/"):
            pattern += "*"
        self.name = pattern
        self.files = [
            f
            for f in self.files
            if not f.path.endswith("/")
            and fnmatch.fnmatchcase(
                (f.path if whole else PurePosixPath(f.path).name).casefold(), pattern.casefold()
            )
        ]

    def _enter(self, text: str) -> None:
        folders = {p.as_posix() for f in self.files for p in PurePosixPath(f.path).parents}
        if self.live and self.map.root is not None and text not in folders:
            # A folder without any file is still a folder.
            real = (self.map.root / text).resolve()
            if real.is_dir() and real.is_relative_to(self.map.root.resolve()):
                folders.add(text)
        if text not in {"", "."} and text not in folders:
            ends = sorted(f for f in folders if f.endswith("/" + text))
            if len(ends) != 1:
                self.similar = ends[:MAX_SIMILAR]
                self.files, self.name = [], ""
                return
            text = ends[0]
        self.folder = "" if text == "." else text
        self.name = f"{self.folder}/" if self.folder else w("整个工作区")
        self.files = [
            f for f in self.files if f.path.startswith(f"{self.folder}/" * bool(self.folder))
        ]

    @property
    def found(self) -> bool:
        """Whether the target is a folder or a pattern at all."""
        return bool(self.name)

    def paths(self, listed: bool = True) -> list[str]:
        """Return the files with content that are in the map, or those that are not.

        A user may have kept a file out on purpose, so its content is not to be served.
        """
        known = {p for s in self.map.sources.values() for p in [s.path, *s.copies]}
        files = [f.path for f in self.files if f.size and not f.path.endswith("/")]
        return [p for p in files if (p in known) == listed]

    def _remark(self, f: Found) -> str:
        """Tell what is special about a file; most have nothing to tell."""
        m = self.map
        src = m.sources.get(f.path)
        # A file in a strange format may be in the map all the same, thanks to an operator.
        if f.reason and src is None and not any(f.path in s.copies for s in m.sources.values()):
            return f.reason
        if src is None:
            same = next((s.path for s in m.sources.values() if f.path in s.copies), "")
            return (
                w("与 {0} 完全相同", same)
                if same
                else w("图谱没有收录（按规则忽略，或建图后新增）")
            )
        if not src.parsed:
            return src.issue or w("没有解析")
        return "" if f.path in self._with_text else w("没有读出文字")

    def lines(self) -> tuple[list[str], list[str]]:
        """Return the summary and one line per file, grouped by folder."""
        self._with_text = {s.source for s in self.map.graph.segments}
        files = [f for f in self.files if not f.path.endswith("/")]
        skipped = [f for f in self.files if f.path.endswith("/")]
        empty = sum(f.size == 0 for f in files) if self.live else 0
        head = [
            w(
                "# {0}（{1}）",
                self.name,
                w("现在磁盘上的文件，含子文件夹") if self.live else w("建图时的清单"),
            )
        ]
        total = w("共 {0} 个文件", len(files))
        if self.live:
            total += w("：{0} 个有内容，{1} 个是空文件（0 字节）", len(files) - empty, empty)
        head.append(total + w("。"))
        kinds = Counter(PurePosixPath(f.path).suffix.casefold() or w("无扩展名") for f in files)
        if len(kinds) > 1:
            head.append(w("格式：") + w("、").join(f"{k} {n}" for k, n in kinds.most_common(12)))
        if skipped:
            names = w("、").join(w("{0}（{1}）", f.path, f.reason) for f in skipped[:6])
            more = w(" 等 {0} 个", len(skipped)) if len(skipped) > 6 else ""
            head.append(w("没有进入的文件夹：{0}{1}", names, more))
        if not self.live:
            head.append(w("找不到工作区所在的文件夹，空文件和没有收录的文件不在其中。"))
        body: list[str] = []
        folder = None
        counts = Counter(PurePosixPath(f.path).parent.as_posix() for f in files)
        order = sorted(files, key=lambda f: (PurePosixPath(f.path).parent.as_posix(), f.path))
        for f in order:
            path = PurePosixPath(f.path)
            parent = path.parent.as_posix()
            if parent != folder:
                folder = parent
                body.append(
                    w(
                        "## {0}（{1}）",
                        w("（顶层）") if parent == "." else parent + "/",
                        counts[parent],
                    )
                )
            remark = self._remark(f)
            size = w("｜{0}", _size(f.size)) if self.live and f.size else ""
            body.append(f"- {path.name}{size}" + (w("｜{0}", remark) if remark else ""))
        return head, body


def _size(count: int) -> str:
    if count < 1024:
        return w("{0} 字节", count)
    return f"{count / 1024:.0f} KB" if count < 1024**2 else f"{count / 1024**2:.1f} MB"
