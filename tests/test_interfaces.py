"""MCP tool surface and command line."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from deepontology.cli import main
from deepontology.mcp_server import create_server

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "procurement"


def _text(result: Any) -> str:
    content = result[0] if isinstance(result, tuple) else result
    return "".join(getattr(part, "text", "") for part in content)


def test_mcp_exposes_four_read_only_tools(map_path: Path) -> None:
    server = create_server(map_path)
    tools = asyncio.run(server.list_tools())
    assert sorted(t.name for t in tools) == ["get_node", "overview", "read", "search"]
    # Structured output reaches the model as JSON with every line break escaped.
    assert all(t.outputSchema is None for t in tools)
    found = _text(asyncio.run(server.call_tool("search", {"query": "请购单"})))
    assert "n_purchase_request" in found
    page = _text(asyncio.run(server.call_tool("read", {"target": "s_requests"})))
    assert "PR-2024-006" in page
    summary = _text(asyncio.run(server.call_tool("overview", {"task": "审批权限"})))
    assert "## 相关文件夹" in summary


def test_cli_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    graph = str(EXAMPLE / "graph.json")
    out = tmp_path / "map.sqlite"
    assert main(["check", graph]) == 0
    assert "ok: 7 nodes" in capsys.readouterr().out
    assert main(["compile", graph, "--root", str(EXAMPLE / "workspace"), "--out", str(out)]) == 0
    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert report["segments"] == 9
    main(["search", "总经理审批", "--map", str(out)])
    assert "n_approval" in capsys.readouterr().out
    main(["get", "n_budget_item", "--map", str(out)])
    assert "## 数据" in capsys.readouterr().out
    main(["read", "s_budget", "--map", str(out)])
    assert "planned" in capsys.readouterr().out
    main(["overview", "预算执行率", "--map", str(out)])
    assert "预算执行率" in capsys.readouterr().out


def test_compile_without_root_reports_segment_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "map.sqlite"
    code = main(["compile", str(EXAMPLE / "graph.json"), "--out", str(out)])
    assert code == 1
    assert "no workspace root given" in capsys.readouterr().out
