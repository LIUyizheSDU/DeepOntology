"""The command line as people, scripts and agents use it."""

from __future__ import annotations

import io
import json
import re
import shlex
import tomllib
from pathlib import Path

import pytest

from deepontology import cli, jobs, manage
from deepontology.build.state import State
from deepontology.cli import main
from deepontology.corrections import CorrectionError, Corrections, Entry
from deepontology.project import FOLDER, MAP, MAP_VARIABLE
from deepontology.store import Map

Output = pytest.CaptureFixture[str]


def test_everything_stays_in_one_ignored_folder(home: Path) -> None:
    assert (home / FOLDER / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert (home / FOLDER / MAP).is_file()
    assert sorted(p.name for p in home.iterdir()) == [FOLDER, "制度"]


def test_queries_find_the_map_from_a_subfolder(home: Path, capsys: Output) -> None:
    capsys.readouterr()
    assert main(["search", "总经理审批"]) == 0
    assert "采购办法" in capsys.readouterr().out
    assert main(["overview", "采购审批", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["files"][0]["path"] == "制度/采购办法.md" and data["text"]
    assert main(["read", "制度/采购办法.md"]) == 0
    assert "总经理" in capsys.readouterr().out


def test_long_tasks_come_from_standard_input(
    home: Path, capsys: Output, monkeypatch: pytest.MonkeyPatch
) -> None:
    capsys.readouterr()
    monkeypatch.setattr("sys.stdin", io.StringIO("采购由谁审批\n"))
    assert main(["overview", "-", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["task"] == "采购由谁审批"


def test_status_notices_changed_files(home: Path, capsys: Output) -> None:
    capsys.readouterr()
    assert main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["up_to_date"]
    (home / "制度" / "新.md").write_text("# 新文件\n\n内容\n", encoding="utf-8")
    assert main(["status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["changes"]["added"] == 1 and not data["up_to_date"]
    # Looking does not count as building.
    assert main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["changes"]["added"] == 1


def test_problems_are_one_line_with_a_hint(
    tmp_path: Path, capsys: Output, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(MAP_VARIABLE, raising=False)
    monkeypatch.chdir(tmp_path)
    assert main(["search", "x"]) == 3
    seen = capsys.readouterr()
    assert not seen.out and seen.err.startswith("错误：") and "deepontology init" in seen.err
    assert main(["search", "x", "--map", str(tmp_path / "none.sqlite")]) == 3
    (tmp_path / "bad.sqlite").write_text("not a map", encoding="utf-8")
    assert main(["search", "x", "--map", str(tmp_path / "bad.sqlite")]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_init_writes_a_valid_config_and_never_a_key(tmp_path: Path, capsys: Output) -> None:
    command = ["init", str(tmp_path), "--base-url", "https://api.example.com/v1", "--model", "m"]
    assert main([*command, "--api-key-env", "sk-not-a-name"]) == 2
    assert not (tmp_path / FOLDER).exists()
    assert main([*command, "--api-key-env", "MY_KEY"]) == 0
    config = tomllib.loads((tmp_path / FOLDER / "config.toml").read_text(encoding="utf-8"))
    model = config["models"]["default"]
    assert model["api_key_env"] == "MY_KEY" and model["thinking_style"] == "none"
    assert main(command) == 1, "an existing config is kept"
    assert "--force" in capsys.readouterr().err


def test_no_tokens_are_spent_without_consent(
    home: Path, capsys: Output, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MY_KEY", "x")
    base = ["init", str(home), "--force", "--model", "m", "--api-key-env", "MY_KEY"]
    assert main([*base, "--base-url", "http://127.0.0.1:9/v1"]) == 0
    monkeypatch.setattr(manage, "interactive", lambda: False)
    capsys.readouterr()
    assert main(["build", "--no-vector", "--jobs", "1"]) == 4
    seen = capsys.readouterr().err
    assert "127.0.0.1:9" in seen and "--yes" in seen


def test_two_builds_never_run_at_once(home: Path, capsys: Output) -> None:
    pytest.importorskip("fcntl")
    with jobs.lock(home / FOLDER):
        assert main(["build", "--no-vector", "--no-model"]) == 1
        assert "另一个构建" in capsys.readouterr().err
    assert main(["build", "--no-vector", "--no-model", "--jobs", "1"]) == 0


@pytest.mark.parametrize("client", ["claude-code", "cursor", "vscode", "gemini", "codex"])
def test_install_keeps_other_servers(home: Path, client: str, capsys: Output) -> None:
    from deepontology.clients import CLIENTS

    path = home / CLIENTS[client].path
    path.parent.mkdir(exist_ok=True)
    toml = path.suffix == ".toml"
    section = CLIENTS[client].section or "mcp_servers"
    path.write_text(
        '[mcp_servers.other]\ncommand = "x"\n'
        if toml
        else json.dumps({section: {"other": {"command": "x"}}, "more": 1}),
        encoding="utf-8",
    )
    # A second run changes nothing.
    for _ in range(2):
        assert main(["install", client]) == 0
        text = path.read_text(encoding="utf-8")
        servers = (tomllib.loads(text) if toml else json.loads(text))[section]
        assert set(servers) == {"other", "deepontology"}
        assert servers["deepontology"]["args"][-1] == str(home / FOLDER / MAP)


def test_install_refuses_files_it_cannot_read(home: Path, capsys: Output) -> None:
    (home / ".mcp.json").write_text("{ // comment\n}", encoding="utf-8")
    assert main(["install", "claude-code"]) == 1
    assert "mcpServers" in capsys.readouterr().err
    assert (home / ".mcp.json").read_text(encoding="utf-8") == "{ // comment\n}"


def test_the_skill_teaches_only_real_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["install", "skill"]) == 0, "it helps before there is a map"
    assert main(["install", "skill", "--to", "agents"]) == 0
    folder = tmp_path / ".claude/skills/deepontology"
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: deepontology\ndescription: ")
    # Longer descriptions are cut or refused by some agents.
    assert len(text.splitlines()[2]) < 1024
    assert (tmp_path / ".agents/skills/deepontology/SKILL.md").read_text("utf-8") == text
    parser, seen = cli._parser(), set()
    for file in folder.rglob("*.md"):
        body = file.read_text(encoding="utf-8")
        for link in re.findall(r"\]\(([^)]+\.md)\)", body):
            assert (file.parent / link).is_file(), link
        for block in re.findall(r"```bash\n(.*?)```", body, re.S):
            for line in block.strip().splitlines():
                program, *words = shlex.split(line)
                assert program == "deepontology"
                seen.add(parser.parse_args(words).command)
    assert {"init", "auth", "config", "rule", "files", "build", "status", "fix", "read"} <= seen


def test_several_nodes_at_once(map_path: Path, capsys: Output) -> None:
    m = Map(map_path)
    ids = sorted(m.nodes)[:2]
    names = [m.nodes[i].name for i in ids]
    m.close()
    for form in (ids, [",".join(ids)]):
        assert main(["get", *form, "--map", str(map_path)]) == 0
        out = capsys.readouterr().out
        assert all(n in out for n in names)
    assert main(["get", *ids, "--json", "--map", str(map_path)]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 2


def test_corrections_wait_for_the_next_build(map_path: Path, capsys: Output) -> None:
    State(map_path.parent).close()
    at = ["--map", str(map_path)]
    assert main(["fix", "rename", "n_purchase_request", "采购申请单", *at]) == 0
    assert main(["fix", "merge", "没有的节点", "采购申请单", *at]) == 1
    capsys.readouterr()
    assert main(["fix", "list", "--json", *at]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [(x["kind"], x["args"][1], x["pending"]) for x in listed] == [
        ("rename", "采购申请单", True)
    ]
    assert main(["fix", "undo", "1", *at]) == 0
    assert not Corrections.load(map_path.parent).entries()


def test_corrections_use_the_names_of_the_build() -> None:
    c = Corrections()
    c.add("rename", "请购单", "采购申请")
    # The page shows the new name, but the build merges before it renames.
    assert c.add("merge", "采购申请", "申请单") == Entry("merge", ("请购单", "申请单"))
    c.add("separate", "申请单", "请购单")
    assert not c.merge and c.separate == [("申请单", "请购单")]
    with pytest.raises(CorrectionError):
        c.add("merge", "甲", "甲")


def test_demo_needs_no_key_and_answers(tmp_path: Path, capsys: Output) -> None:
    assert main(["demo", "--dir", str(tmp_path / "demo"), "--no-ui"]) == 0
    path = capsys.readouterr().out.strip()
    m = Map(path)
    try:
        assert all(not m.segment_text(s).error for s in m.segments), "every quote can be opened"
        assert not any(m.source_stale(s) for s in m.sources)
    finally:
        m.close()
    # The example of the README: a meeting changed what the policy still says.
    assert main(["search", "紧急采购 补单 期限", "--map", path]) == 0
    found = capsys.readouterr().out
    assert "缩短为 3 个工作日" in found and "在 5 个工作日内补齐" in found
