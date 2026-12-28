"""Connect agents: write the MCP entry of a client, or a skill that explains the command line."""

from __future__ import annotations

import json
import sys
import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from .i18n import interface, t
from .project import CliError

NAME = "deepontology"
#: Where agents look for skills, inside a project or the home folder.
SKILL_FOLDERS = {"claude": ".claude/skills", "agents": ".agents/skills"}


@dataclass(frozen=True)
class Client:
    """Where a client reads its MCP servers from, inside a project."""

    key: str
    title: str
    path: str
    #: The JSON object that holds the servers; empty for TOML.
    section: str
    note: str = ""


CLIENTS = {
    c.key: c
    for c in (
        Client("claude-code", "Claude Code", ".mcp.json", "mcpServers", "首次使用时确认信任即可"),
        Client("cursor", "Cursor", ".cursor/mcp.json", "mcpServers"),
        Client("vscode", "VS Code", ".vscode/mcp.json", "servers"),
        Client("gemini", "Gemini CLI", ".gemini/settings.json", "mcpServers"),
        Client("codex", "Codex", ".codex/config.toml", "", "只在受信任的项目里生效"),
    )
}


def server_entry(map_path: Path) -> dict[str, Any]:
    """Return command and arguments; the full path works without an activated environment."""
    return {
        "command": sys.executable,
        "args": ["-m", "deepontology", "serve", "--map", str(map_path)],
    }


def snippet(client: Client, map_path: Path) -> str:
    """Return what belongs into the client's file."""
    entry = server_entry(map_path)
    if not client.section:
        # Basic TOML strings use the escapes of JSON.
        command, args = (json.dumps(entry[k], ensure_ascii=False) for k in ("command", "args"))
        return f"[mcp_servers.{NAME}]\ncommand = {command}\nargs = {args}\n"
    if client.key == "vscode":
        entry = {"type": "stdio", **entry}
    return json.dumps({client.section: {NAME: entry}}, ensure_ascii=False, indent=2) + "\n"


def install(client: Client, folder: Path, map_path: Path) -> Path:
    """Add the server to the client's project file and keep everything else in it."""
    path = folder / client.path
    text = snippet(client, map_path)
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    by_hand = CliError(t("{0} 不是可以自动修改的格式", path), t("请手动加入：\n{0}", text))
    if client.section:
        try:
            data = json.loads(old) if old.strip() else {}
        except ValueError as error:
            raise by_hand from error
        if not isinstance(data, dict) or not isinstance(data.get(client.section, {}), dict):
            raise by_hand
        data.setdefault(client.section, {}).update(json.loads(text)[client.section])
        new = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    else:
        try:
            servers = tomllib.loads(old).get("mcp_servers", {})
        except tomllib.TOMLDecodeError as error:
            raise by_hand from error
        if NAME in servers:
            if servers[NAME] == server_entry(map_path):
                return path
            raise CliError(t("{0} 里已有 {1}", path, NAME), t("请手动改成：\n{0}", text))
        new = f"{old.rstrip()}\n\n{text}" if old.strip() else text
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8")
    return path


def skill_files() -> dict[str, str]:
    """Return the files of the skill, in the interface language, by their path in its folder."""
    root = resources.files(__package__) / "skill" / interface()
    out = {"SKILL.md": (root / "SKILL.md").read_text(encoding="utf-8")}
    for item in sorted((root / "references").iterdir(), key=lambda x: x.name):
        if item.name.endswith(".md"):
            out[f"references/{item.name}"] = item.read_text(encoding="utf-8")
    return out


def install_skill(folder: Path, kind: str = "claude") -> Path:
    """Write the skill that teaches an agent to build, query and maintain a map."""
    target = folder / SKILL_FOLDERS[kind] / NAME
    for name, text in skill_files().items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return target
