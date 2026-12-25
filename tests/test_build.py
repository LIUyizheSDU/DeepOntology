"""Incremental builds, the exported map and the command line."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from deepontology.build.config import Config
from deepontology.build.pipeline import BuildResult, build, evidence_graph
from deepontology.build.state import State
from deepontology.cli import main
from deepontology.store import Map, compile_graph
from deepontology.views import read_view, run_search


@pytest.fixture
def state(tmp_path: Path) -> Iterator[State]:
    opened = State(tmp_path / "state")
    yield opened
    opened.close()


def run(root: Path, state: State) -> BuildResult:
    return build(root, state, Config(), workers=1)


def uids(result: BuildResult) -> dict[str, str]:
    return {f.path: f.uid for f in result.files if f.uid}


def test_changes_are_tracked_and_only_new_bytes_are_parsed(workspace: Path, state: State) -> None:
    first = run(workspace, state)
    total = len(uids(first))
    assert (
        first.changes.counts()["added"]
        == total
        == first.parsed_now + sum(len(d.copies) for d in first.documents)
    )
    again = run(workspace, state)
    assert again.parsed_now == 0 and again.changes.unchanged == total
    assert uids(again) == uids(first)

    policy = workspace / "制度" / "采购管理办法.md"
    policy.write_text(policy.read_text(encoding="utf-8") + "\n新增一条。\n", encoding="utf-8")
    shutil.move(workspace / "会议", workspace / "纪要")
    (workspace / "数据" / "预算计划_2024.json").unlink()
    (workspace / "说明.md").write_text("# 说明\n\n新文件", encoding="utf-8")
    third = run(workspace, state)
    counts = third.changes.counts()
    assert (counts["added"], counts["changed"], counts["removed"]) == (1, 1, 1)
    assert third.changes.moved and all(a.startswith("会议/") for a, _ in third.changes.moved)
    assert third.parsed_now == 2
    before, after = uids(first), uids(third)
    assert after["制度/采购管理办法.md"] == before["制度/采购管理办法.md"]
    for old, new in third.changes.moved:
        assert after[new] == before[old]


def test_identical_files_are_one_document(tmp_path: Path, state: State) -> None:
    root = tmp_path / "ws"
    (root / "备份").mkdir(parents=True)
    (root / "资料" / "正式").mkdir(parents=True)
    for folder in ("备份", "资料/正式"):
        (root / folder / "a.md").write_text("# 制度\n\n内容", encoding="utf-8")
    (document,) = run(root, state).documents
    assert document.path == "资料/正式/a.md" and document.copies == ["备份/a.md"]
    ident = document.uid
    # Losing one copy must not change the file ID, and editing the other must.
    (root / "资料" / "正式" / "a.md").unlink()
    (document,) = run(root, state).documents
    assert (document.uid, document.path) == (ident, "备份/a.md")


def test_editing_one_copy_splits_it_off(tmp_path: Path, state: State) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    for name in ("a.md", "b.md"):
        (root / name).write_text("相同的内容", encoding="utf-8")
    ident = run(root, state).documents[0].uid
    (root / "b.md").write_text("改过的内容", encoding="utf-8")
    found = uids(run(root, state))
    assert found["a.md"] == ident != found["b.md"]


def test_exclusions_are_reported(tmp_path: Path, state: State) -> None:
    root = tmp_path / "ws"
    (root / "node_modules" / "x").mkdir(parents=True)
    (root / "node_modules" / "x" / "a.md").write_text("x", encoding="utf-8")
    (root / "空.md").touch()
    (root / "游戏.exe").write_bytes(b"MZ")
    (root / "草稿.md").write_text("x", encoding="utf-8")
    (root / ".ontologyignore").write_text("草稿.md\n", encoding="utf-8")
    os.symlink("/etc", root / "etc")
    os.symlink("/etc/hosts", root / "hosts.txt")
    result = run(root, state)
    assert result.documents == []
    assert {"空文件", "用户忽略", "依赖、缓存或版本库目录", "符号链接或特殊文件"} <= set(
        result.changes.excluded
    )


def test_exported_map_searches_and_reads(workspace: Path, state: State, tmp_path: Path) -> None:
    graph = evidence_graph(run(workspace, state), "示例")
    report = compile_graph(graph, workspace, tmp_path / "m.sqlite")
    assert not report.segment_errors
    m = Map(tmp_path / "m.sqlite")
    try:
        assert "采购管理办法" in run_search(m, "采购审批金额")
        assert all(s.text is None for s in m.graph.segments)
        first = m.graph.segments[0]
        assert m.segment_text(first.id).text and first.id in read_view(m, first.id)
    finally:
        m.close()


def test_build_command(workspace: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    state = tmp_path / "s"
    command = [
        "build",
        str(workspace),
        "--state",
        str(state),
        "--jobs",
        "1",
        "--no-vector",
        "--json",
    ]
    assert main([*command, "--plan"]) == 0
    assert json.loads(capsys.readouterr().out)["changes"]["added"] > 0
    assert not (state / "map.sqlite").exists()
    assert main(command) == 0
    assert json.loads(capsys.readouterr().out)["segments"] > 0
    assert (state / "report.md").is_file() and (state / "map.sqlite").is_file()
    assert main(["build", str(workspace), "--state", str(workspace / "x")]) == 2
