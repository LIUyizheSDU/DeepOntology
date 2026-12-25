"""Connect agents: write the MCP entry of a client, or a skill that explains the command line."""

from __future__ import annotations

import json
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .project import CliError

NAME = "deepontology"
SKILL = Path(".claude/skills/deepontology/SKILL.md")

SKILL_TEXT = """\
---
name: deepontology
description: 查询本工作区的知识图谱。任务需要查文件、找规定、口径、流程或数据位置时，\
先用它确定要看哪些文件，再动手。
---

# 查询工作区图谱

在工作区内任何目录运行，不用指定图谱位置。都是只读命令，不调用模型，不产生费用。

```bash
deepontology overview "完整的任务描述"      # 第一步：列出可能要用的文件夹、文件、注意事项和节点
deepontology search "请购单 审批权限"        # 查一个具体问题，几个关键词即可
deepontology get 节点ID --about "审批"       # 看一个节点的全部规定、数据列、关系和来源
deepontology read 制度/采购管理办法.docx     # 读文件：Word、PDF、PPT、表格、扫描件都可以
deepontology read 数据/申请.xlsx --sql "SELECT 部门, SUM(金额) FROM t1 GROUP BY 部门"
```

- 任务很长时用标准输入：`deepontology overview - < task.txt`。
- 需要程序处理时加 `--json`（`overview`、`search`、`get`、`status`）。
- 标着“待确认”或“有争议”的条目要对照原文，其余已核对过原文。
- 提示没有直接对应的内容时，不要反复换说法重搜。
- 退出码：0 成功，1 出错，2 参数不对，3 还没有图谱，4 需要用户确认花费。

以下操作先征得用户同意：`deepontology build` 会调用模型并产生费用；`deepontology fix` 会修改图谱。
"""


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
    by_hand = CliError(f"{path} 不是可以自动修改的格式", f"请手动加入：\n{text}")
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
            raise CliError(f"{path} 里已有 {NAME}", f"请手动改成：\n{text}")
        new = f"{old.rstrip()}\n\n{text}" if old.strip() else text
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8")
    return path


def install_skill(folder: Path) -> Path:
    """Write the skill that lets an agent use the command line without MCP."""
    path = folder / SKILL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SKILL_TEXT, encoding="utf-8")
    return path
