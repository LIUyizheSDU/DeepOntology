"""Read mind maps of XMind (2020 and later) as an outline.

Copy this file to .deepontology/operators/ in your workspace, then:

    deepontology operator test "plan.xmind"
    deepontology operator trust xmind
    deepontology build --dry-run
"""

import json
import zipfile
from pathlib import Path

from deepontology.operators import Document, operator


@operator(match="*.xmind")
def read(path: Path, doc: Document) -> None:
    with zipfile.ZipFile(path) as archive:
        if "content.json" not in archive.namelist():
            raise ValueError("saved by an older XMind, save it again with a current version")
        sheets = json.loads(archive.read("content.json"))
    for sheet in sheets:
        root = sheet["rootTopic"]
        title = sheet.get("title") or root.get("title", "")
        doc.heading(root.get("title") or title, where=title)
        for branch in topics(root):
            place = f"{title} / {name(branch)}"
            doc.heading(name(branch), level=2, where=place)
            doc.text("\n".join(outline(branch)), where=place)


def topics(topic: dict) -> list[dict]:
    children = topic.get("children", {})
    return children.get("attached", []) + children.get("detached", [])


def name(topic: dict) -> str:
    return " ".join(topic.get("title", "").split())


def outline(topic: dict, depth: int = 0) -> list[str]:
    lines = [f"{'  ' * depth}- {name(topic)}"]
    note = topic.get("notes", {}).get("plain", {}).get("content", "").strip()
    if note:
        lines.append(f"{'  ' * (depth + 1)}{note}")
    for child in topics(topic):
        lines += outline(child, depth + 1)
    return lines
