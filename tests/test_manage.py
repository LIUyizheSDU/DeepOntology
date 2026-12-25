"""Keys, settings, file rules, dry runs and builds in the background."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

from deepontology import credentials, jobs
from deepontology.cli import main
from deepontology.project import FOLDER, MAP

Output = pytest.CaptureFixture[str]


def test_keys_are_saved_for_the_user_only(
    home: Path, tmp_path: Path, capsys: Output, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "sk-very-secret-value"
    assert main(["auth", "set", secret]) == 2, "a key is not a name"
    assert secret not in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{secret}\n"))
    assert main(["auth", "set", "deepseek", "--stdin"]) == 0
    assert main(["auth", "list", "--json"]) == 0
    seen = capsys.readouterr()
    assert secret not in seen.out + seen.err
    assert {"name": "DEEPSEEK_API_KEY", "source": "saved"} in json.loads(seen.out)
    if os.name == "posix":
        assert (tmp_path / "user" / "credentials.json").stat().st_mode & 0o077 == 0
    assert credentials.find_key("DEEPSEEK_API_KEY") == secret
    monkeypatch.setenv("DEEPSEEK_API_KEY", "other")
    assert credentials.find_key("DEEPSEEK_API_KEY") == "other", "the environment wins"
    assert main(["auth", "remove", "deepseek"]) == 0 and not credentials.saved_keys()


def test_settings_keep_comments_and_stay_valid(home: Path, capsys: Output) -> None:
    file = home / FOLDER / "config.toml"
    assert main(["config", "set", "limits.tables", "7", "guide.terms.GMV", "含退款"]) == 0
    assert main(["config", "set", "guide.terms.v1.0", "首个版本"]) == 0
    assert main(["config", "add", "guide.focus", "审批权限", "指标口径"]) == 0
    assert main(["config", "add", "guide.focus", "审批权限"]) == 0
    assert main(["config", "unset", "guide.focus", "指标口径"]) == 0
    text = file.read_text(encoding="utf-8")
    assert "# 不需要的内容。" in text
    data = tomllib.loads(text)
    assert data["limits"]["tables"] == 7 and data["guide"]["focus"] == ["审批权限"]
    assert data["guide"]["terms"] == {"GMV": "含退款", "v1.0": "首个版本"}
    unknown, secret = ["limits.nothing", "1"], ["models.default.api_key", "x"]
    for bad in (["limits.tables", "many"], unknown, secret):
        assert main(["config", "set", *bad]) == 2
    assert file.read_text(encoding="utf-8") == text, "a bad value changes nothing"
    model = ["models.default.base_url", "http://127.0.0.1:9/v1", "models.default.model", "4.5"]
    assert main(["config", "set", *model]) == 0
    capsys.readouterr()
    assert main(["config", "get", "models.default.model"]) == 0
    assert capsys.readouterr().out == "4.5\n"


def test_rules_and_their_effect_can_be_seen(home: Path, capsys: Output) -> None:
    (home / "人事").mkdir()
    (home / "人事" / "薪资.md").write_text("# 薪资\n\n每月 5 日发放。\n", encoding="utf-8")
    assert main(["rule", "add", "人事/**", "--no-send"]) == 0
    assert main(["rule", "add", "*.tmp.md", "--read", "ignore"]) == 0
    assert "没有匹配到文件" in capsys.readouterr().err
    assert main(["rule", "add", "制度/**"]) == 2, "a rule has to say something"
    command = ["rule", "add", "制度/**", "--read", "full", "--note", "正式制度"]
    capsys.readouterr()
    assert main([*command, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"number": 3, "files": 1}
    assert main(["rule", "list", "--json"]) == 0
    rules = json.loads(capsys.readouterr().out)
    assert [(r["number"], r["files"]) for r in rules] == [(1, 1), (2, 0), (3, 1)]
    assert main(["files", "--json"]) == 0
    listed = {f["path"]: f for f in json.loads(capsys.readouterr().out)["files"]}
    assert listed["人事/薪资.md"]["treatment"] == "private"
    assert listed["制度/采购办法.md"]["rules"] == [3]
    assert main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["settings_changed"]
    assert main(["rule", "remove", "2"]) == 0 and main(["rule", "remove", "9"]) == 2
    assert main(["build", "--no-vector", "--jobs", "1"]) == 0
    capsys.readouterr()
    assert main(["status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["up_to_date"] and data["files"] == 2
    # Files that are not sent can still be found.
    assert main(["search", "薪资发放"]) == 0 and "每月 5 日" in capsys.readouterr().out


def test_commands_work_from_elsewhere(
    home: Path, tmp_path: Path, capsys: Output, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()
    assert main(["-C", str(home), "status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["workspace"] == str(home)
    assert main(["-C", str(tmp_path / "none"), "status"]) == 2


def _with_model(home: Path) -> None:
    base = ["init", str(home), "--force", "--model", "m", "--about", "采购部"]
    assert main([*base, "--base-url", "http://127.0.0.1:9/v1"]) == 0


def test_a_dry_run_costs_nothing_and_changes_nothing(home: Path, capsys: Output) -> None:
    _with_model(home)
    (home / "新.md").write_text("# 新\n\n报销必须在 5 天内提交。\n", encoding="utf-8")
    for _ in range(2):
        capsys.readouterr()
        # No key is set, so nothing can be asked.
        assert main(["build", "--dry-run", "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["changes"]["added"] == 1 and data["files"] == 2
        assert data["to_organize"] == {"资料卡": 2} and data["read_tokens"] is None
        assert data["most_tokens"] > data["organize_tokens"] > 0
    assert main(["status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["changes"]["added"] == 1, "looking does not count as building"


def test_background_builds_need_consent_and_can_be_watched(home: Path, capsys: Output) -> None:
    capsys.readouterr()
    assert main(["build", "--detach", "--no-vector", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["pid"]
    latest = None
    for _ in range(200):
        latest = jobs.progress(home / FOLDER)
        if latest and latest["state"] != "running":
            break
        time.sleep(0.1)
    assert latest and latest["state"] == "done"
    assert main(["build", "--stop"]) == 0
    assert "没有正在运行" in capsys.readouterr().err
    _with_model(home)
    assert main(["build", "--detach"]) == 4
    assert "--dry-run" in capsys.readouterr().err


def test_a_running_build_is_reported_and_stopped(home: Path, capsys: Output) -> None:
    pytest.importorskip("fcntl")
    code = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from deepontology import jobs\n"
        "from deepontology.build.progress import Recorder, Reporter\n"
        "folder = Path(sys.argv[1])\n"
        "held = jobs.lock(folder)\n"
        "r = Recorder(Reporter(), folder / jobs.PROGRESS)\n"
        "r.write(step='深抽取', done=3, total=9)\n"
        "print('ready', flush=True)\n"
        "time.sleep(40)\n"
    )
    child = subprocess.Popen(
        [sys.executable, "-c", code, str(home / FOLDER)], stdout=subprocess.PIPE, text=True
    )
    try:
        assert child.stdout and child.stdout.readline() == "ready\n"
        capsys.readouterr()
        assert main(["status"]) == 0
        assert "深抽取 3/9" in capsys.readouterr().out
        (home / FOLDER / MAP).unlink()
        assert main(["status", "--json"]) == 0, "the first build has no map yet"
        assert json.loads(capsys.readouterr().out)["build"]["state"] == "running"
        assert main(["build", "--stop"]) == 0
        child.wait(5)
        # It could not say goodbye, yet it is not taken for running.
        latest = jobs.progress(home / FOLDER)
        assert latest and latest["state"] == "stopped"
        assert main(["status"]) == 3
    finally:
        child.kill()
        child.wait()


def test_a_full_map_is_not_replaced_by_less(map_path: Path, home: Path, capsys: Output) -> None:
    target = home / FOLDER / MAP
    target.write_bytes(map_path.read_bytes())
    assert main(["build", "--no-model", "--no-vector"]) == 1
    assert "--out" in capsys.readouterr().err
    assert target.read_bytes() == map_path.read_bytes()
