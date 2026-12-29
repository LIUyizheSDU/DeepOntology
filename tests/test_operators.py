"""Operators: readers that users write for further file formats."""

from __future__ import annotations

import json
import os
import re
import sys
import time
import tomllib
from pathlib import Path
from zipfile import ZipFile

import pytest

from deepontology.build.config import CommandOperator, Config
from deepontology.build.operators import Operator, OperatorError, Operators, read_script, run
from deepontology.build.parsers import ParseError
from deepontology.build.state import content_key
from deepontology.cli import main
from deepontology.files import file_view, folder_view, tables_view
from deepontology.project import FOLDER, MAP
from deepontology.store import Map
from deepontology.views import run_search

Output = pytest.CaptureFixture[str]

SCRIPT = """
from deepontology.operators import Document, operator

@operator(match="*.plan")
def read(path, doc: Document):
    lines = path.read_text(encoding="utf-8").splitlines()
    doc.title(lines[0])
    doc.heading(lines[0], where="line 1")
    doc.text("灯塔项目由运营部牵头，三月底前完成试点并提交总结报告。", where="line 2")
    rows = [line.split(",") for line in lines[1:]]
    doc.table("任务", ["任务", "工时"], [[a, int(b)] for a, b in rows], where="lines 3-")
"""


def _script(folder: Path, text: str = SCRIPT, name: str = "plan") -> Path:
    path = folder / "operators" / f"{name}.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _plan(home: Path, name: str = "灯塔.plan", rows: int = 300) -> Path:
    path = home / name
    lines = "\n".join(f"任务{n},{n}" for n in range(1, rows + 1))
    path.write_text(f"灯塔项目计划\n{lines}\n", encoding="utf-8")
    return path


def _build() -> int:
    return main(["build", "--no-model", "--no-vector"])


def test_a_script_makes_a_new_format_searchable(home: Path, capsys: Output) -> None:
    _plan(home)
    assert _build() == 0
    assert ".plan 1" in capsys.readouterr().err, "says what it could not read"
    _script(home / FOLDER)
    assert _build() == 4, "code of the workspace does not run before the user agreed"
    assert "operator trust plan" in capsys.readouterr().err
    assert main(["build", "--no-model", "--no-vector", "--yes"]) == 4
    assert main(["operator", "test", "../灯塔.plan", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)[0]
    assert shown["tables"] == [{"name": "任务", "columns": ["任务", "工时"], "rows": 300}]
    assert main(["operator", "trust", "plan"]) == 0 and _build() == 0
    m = Map(home / FOLDER / MAP)
    try:
        assert m.sources["灯塔.plan"].operator == "plan"
        assert "灯塔.plan" in run_search(m, "灯塔项目 牵头部门")
        text = file_view(m, "灯塔.plan")
        assert "运营部牵头" in text and "算子「plan」" in text and "SELECT COUNT(*)" in text
        # All rows are there, although the text of the map holds only some of them.
        assert "45150" in file_view(m, "灯塔.plan", sql="SELECT SUM(工时) FROM t1")
        assert "任务250" in file_view(m, "灯塔.plan", sheet="任务", sql="", page=1) + file_view(
            m, "灯塔.plan", sheet="任务", page=2
        )
        assert "45150" in tables_view(m, ["*.plan"], sql="SELECT SUM(工时) FROM t1")
        assert "算子" not in folder_view(m, "/") or "不支持" not in folder_view(m, "/")
        (home / "灯塔.plan").unlink()
        assert "45150" in file_view(m, "灯塔.plan", sql="SELECT SUM(工时) FROM t1")
    finally:
        m.close()
    segments = [s for s in m.graph.segments if s.source == "灯塔.plan"]
    assert any("line 2" in s.locator for s in segments), "the place in the original is kept"


def test_changed_code_needs_a_new_agreement_and_is_run_again(home: Path, capsys: Output) -> None:
    _plan(home)
    script = _script(home / FOLDER)
    assert main(["operator", "trust", "--all"]) == 0 and _build() == 0
    capsys.readouterr()
    assert main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["up_to_date"]
    script.write_text(SCRIPT.replace("三月底", "四月底"), encoding="utf-8")
    assert _build() == 4
    assert main(["operator", "trust", "plan"]) == 0
    capsys.readouterr()
    assert main(["status", "--json"]) == 0
    assert not json.loads(capsys.readouterr().out)["up_to_date"]
    assert _build() == 0
    m = Map(home / FOLDER / MAP)
    assert "四月底" in file_view(m, "灯塔.plan")
    m.close()


def test_a_command_converts_to_a_supported_format(home: Path, capsys: Output) -> None:
    (home / "名单.lst").write_text("姓名;部门\n李工;研发\n王工;测试\n", encoding="utf-8")
    code = (
        "import sys, pathlib; a, b = map(pathlib.Path, sys.argv[1:]); "
        "b.write_text(a.read_text(encoding='utf-8').replace(';', ','), encoding='utf-8')"
    )
    command = f"'{sys.executable}' -c \"{code}\" {{input}} {{output}}"
    add = ["operator", "add", "lst", "--match", "*.LST", "--command", command, "--output", "csv"]
    assert main(add) == 0
    assert main(add) == 2, "the name is taken"
    entry = tomllib.loads((home / FOLDER / "config.toml").read_text(encoding="utf-8"))
    assert entry["operators"][0]["name"] == "lst"
    assert _build() == 0, "a command typed by the user needs no second agreement"
    m = Map(home / FOLDER / MAP)
    assert "测试" in file_view(m, "名单.lst")
    assert "| 2 |" in file_view(m, "名单.lst", sql="SELECT COUNT(*) FROM t1")
    m.close()
    capsys.readouterr()
    assert main(["operator", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["trusted"]
    # A command changed in the file, for example by a colleague, needs an agreement.
    config = home / FOLDER / "config.toml"
    config.write_text(config.read_text(encoding="utf-8").replace("';'", "';;'"), encoding="utf-8")
    assert _build() == 4


def test_a_failing_operator_is_told_and_tried_again(home: Path, capsys: Output) -> None:
    _plan(home)
    marker = home.parent / "ready"
    lines = SCRIPT.replace(
        "    lines = path",
        f"    import os\n    if not os.path.exists({str(marker)!r}):\n"
        "        raise ValueError('service is away')\n    lines = path",
    )
    _script(home / FOLDER, lines)
    assert main(["operator", "test", "../灯塔.plan"]) == 1
    assert "service is away" in capsys.readouterr().out
    assert main(["operator", "trust", "plan"]) == 0 and _build() == 0
    assert "service is away" in (home / FOLDER / "report.md").read_text(encoding="utf-8")
    marker.touch()
    assert _build() == 0
    m = Map(home / FOLDER / MAP)
    assert "运营部牵头" in file_view(m, "灯塔.plan")
    m.close()


def test_new_writes_a_script_that_can_be_loaded(home: Path) -> None:
    assert main(["operator", "new", "mind", "--match", "*.xmind", "*.mm"]) == 0
    assert main(["operator", "new", "mind", "--match", "*.xmind"]) == 2
    assert main(["operator", "new", "../mind", "--match", "*.xmind"]) == 2
    item = read_script(home / FOLDER / "operators" / "mind.py")
    assert item.match == ("*.xmind", "*.mm")
    _plan(home, "图.mm")
    assert main(["operator", "test", "../图.mm"]) == 1, "nothing is made up before it is written"


@pytest.mark.parametrize(
    "text",
    [
        "def read(path, doc): pass",
        "from deepontology.operators import operator\n@operator\ndef read(p, d): pass",
        "@operator(match='*.a')\ndef a(p, d): pass\n@operator(match='*.b')\ndef b(p, d): pass",
        "@operator(match=PATTERN)\ndef read(p, d): pass",
        "@operator(match='*.a', needs=[])\ndef read(p, d): pass",
        "@operator(match='!*.a')\ndef read(p, d): pass",
        "@operator(match='*.a', requires=['--index-url=x'])\ndef read(p, d): pass",
        "@operator(match='*.a', requires=5)\ndef read(p, d): pass",
        "def read(:",
    ],
)
def test_unclear_scripts_are_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(OperatorError):
        read_script(_script(tmp_path, text))


def test_reading_the_declaration_runs_nothing(tmp_path: Path) -> None:
    mark = tmp_path / "ran"
    read_script(_script(tmp_path, f"open({str(mark)!r}, 'w')\n{SCRIPT}"))
    assert not mark.exists()


def test_the_last_match_decides_and_builtin_formats_can_be_replaced(tmp_path: Path) -> None:
    command = CommandOperator.model_validate(
        {"name": "a", "match": "*.docx", "command": "x {input} {output}", "output": ".PDF"}
    )
    _script(tmp_path, SCRIPT.replace("*.plan", "合同/*.docx"), "b")
    found = Operators.load(tmp_path, Config(operators=[command]))
    assert [getattr(found.of(p), "name", None) for p in ("a.DOCX", "合同/a.docx", "a.md")] == [
        "a",
        "b",
        None,
    ]
    with pytest.raises(OperatorError):
        _script(tmp_path, SCRIPT, "a")
        Operators.load(tmp_path, Config(operators=[command]))


@pytest.mark.parametrize(
    "change",
    [{"output": ".xmind"}, {"command": "x {output}"}, {"command": "x {input}"}, {"name": "a b"}],
)
def test_commands_that_cannot_work_are_refused(change: dict[str, str]) -> None:
    good = {"name": "a", "match": "*.x", "command": "x {input} {output}", "output": ".pdf"}
    with pytest.raises(ValueError):
        CommandOperator.model_validate(good | change)


def _read(folder: Path, body: str, **values: float) -> Operator:
    head = "import os, subprocess, sys, time\nfrom deepontology.operators import operator\n"
    options = "".join(f", {k}={v}" for k, v in values.items())
    code = f"{head}@operator(match='*'{options})\ndef read(path, doc):\n    {body}\n"
    return read_script(_script(folder, code))


@pytest.mark.skipif(os.name != "posix", reason="needs process groups")
def test_time_is_limited_for_everything_an_operator_starts(tmp_path: Path) -> None:
    file = tmp_path / "a.x"
    file.write_text("x", encoding="utf-8")
    late = tmp_path / "late"
    child = f"import time; time.sleep(4); open({str(late)!r}, 'w')"
    item = _read(tmp_path, f"subprocess.Popen([sys.executable, '-c', {child!r}]).wait()", timeout=1)
    started = time.monotonic()
    with pytest.raises(ParseError, match="1 秒"):
        run(item, file)
    assert time.monotonic() - started < 3.5
    time.sleep(4)
    assert not late.exists()


def test_operators_get_a_copy_and_no_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOME_API_KEY", "sk-secret")
    monkeypatch.setenv("PLAIN", "value")
    file = tmp_path / "a.x"
    file.write_text("原文", encoding="utf-8")
    body = "path.write_text('改'); doc.text(repr(sorted(os.environ)) + path.name)"
    parsed, _ = run(_read(tmp_path, body), file)
    assert file.read_text(encoding="utf-8") == "原文"
    assert "PLAIN" in parsed.blocks[0].text and "SOME_API_KEY" not in parsed.blocks[0].text
    assert "a.x" in parsed.blocks[0].text, "the name may matter to a script"


def test_tables_are_checked_and_values_kept(tmp_path: Path) -> None:
    file = tmp_path / "a.x"
    file.write_text("x", encoding="utf-8")
    body = (
        "import datetime as d; "
        "doc.table('t', ['a', 'b'], [{'a': 1, 'b': d.date(2026, 1, 2)}, [float('nan')]]); "
        "doc.table('t', ['a'], []); doc.problem('one page')"
    )
    parsed, sheets = run(_read(tmp_path, body), file)
    assert sheets[0].grid[1:] == [[1, "2026-01-02"], [None, None]]
    assert [s.name for s in sheets] == ["t", "t (2)"] and parsed.issue == "one page"
    with pytest.raises(ParseError, match="cells"):
        run(_read(tmp_path, "doc.table('t', ['a'], [[1, 2]])"), file)


def test_results_of_builtin_readers_keep_their_place() -> None:
    assert content_key("ab", ".md") == "ab.md", "or every map would be built again"
    assert content_key("ab", ".md", "f" * 64) != "ab.md"


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "guide", ["skill/zh/references/operators.md", "skill/en/references/operators.md", ""]
)
def test_the_scripts_we_show_work(tmp_path: Path, guide: str) -> None:
    if guide:
        text = (ROOT / "src/deepontology" / guide).read_text(encoding="utf-8")
        script = _script(tmp_path, re.findall(r"```python\n(.*?)```", text, re.S)[0], "xmind")
    else:
        script = ROOT / "examples" / "operators" / "xmind.py"
    leaf = {"title": "五月验收", "children": {"attached": [{"title": "周工负责"}]}}
    sheet = {"title": "总图", "rootTopic": {"title": "开业", "children": {"attached": [leaf]}}}
    with ZipFile(tmp_path / "a.xmind", "w") as archive:
        archive.writestr("content.json", json.dumps([sheet]))
    parsed, _ = run(read_script(script), tmp_path / "a.xmind")
    assert [(b.kind, b.locator) for b in parsed.blocks] == [
        ("heading", "总图"),
        ("heading", "总图 / 五月验收"),
        ("text", "总图 / 五月验收"),
    ]
    assert "- 周工负责" in parsed.blocks[-1].text


@pytest.mark.parametrize("name", ["docs/operators.md", "docs/zh-CN/operators.md"])
def test_the_examples_in_the_docs_work(tmp_path: Path, name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    script = _script(tmp_path, re.findall(r"```python\n(.*?)```", text, re.S)[0])
    file = tmp_path / "a.plan"
    file.write_text("开业\n选址,李工,5 月 1 日\n装修,周工,5 月 20 日\n", encoding="utf-8")
    parsed, sheets = run(read_script(script), file)
    assert parsed.blocks[0].text == "开业" and len(sheets[0].grid) == 3
    entry = tomllib.loads(re.findall(r"```toml\n(.*?)```", text, re.S)[0])
    assert Config.model_validate(entry).operators[0].output == ".docx"


def test_a_script_named_by_a_command_is_part_of_the_agreement(tmp_path: Path) -> None:
    tool = tmp_path / "convert.py"
    tool.write_text("import shutil, sys\nshutil.copyfile(*sys.argv[1:])\n", encoding="utf-8")
    entry = {"name": "a", "match": "*.x", "output": ".md"}
    entry["command"] = f"'{sys.executable}' '{tool}' {{input}} {{output}}"
    config = Config(operators=[CommandOperator.model_validate(entry)])
    folder = tmp_path / "work" / FOLDER
    before = Operators.load(folder, config)
    before.trust(before.items)
    assert not Operators.load(folder, config).untrusted()
    tool.write_text("print('something else')\n", encoding="utf-8")
    assert Operators.load(folder, config).untrusted()
    file = tmp_path / "a.x"
    file.write_text("# 标题\n", encoding="utf-8")
    with pytest.raises(ParseError):
        run(before.items[0], file)


def test_a_workspace_cannot_bring_its_own_agreement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "work" / FOLDER
    _script(folder)
    outside = Operators.load(folder, Config())
    outside.trust(outside.items)
    record = (tmp_path / "user" / "operators.json").read_text(encoding="utf-8")
    monkeypatch.setenv("DEEPONTOLOGY_HOME", str(tmp_path / "work" / "settings"))
    (tmp_path / "work" / "settings").mkdir()
    (tmp_path / "work" / "settings" / "operators.json").write_text(record, encoding="utf-8")
    inside = Operators.load(folder, Config())
    assert inside.untrusted()
    with pytest.raises(OperatorError):
        inside.trust(inside.items)


def test_odd_values_do_not_end_a_build(home: Path) -> None:
    _plan(home, "a.odd")
    rows = "[[2**70, '\\ud800x'], [1, 'b']]"
    code = (
        "from deepontology.operators import operator\n@operator(match='*.odd')\n"
        f"def read(path, doc):\n    doc.table('t', ['来源文件', '来源文件_2'], {rows})\n"
        "    doc.problem('\\ud800')\n"
    )
    _script(home / FOLDER, code, "odd")
    _script(home / FOLDER, code.replace("*.odd", "*.none").replace("doc.table", "pass #"), "none")
    (home / "x.none").write_text("x", encoding="utf-8")
    assert main(["operator", "trust", "--all"]) == 0 and _build() == 0
    m = Map(home / FOLDER / MAP)
    try:
        assert str(2**70) in file_view(m, "a.odd", sql="SELECT * FROM t1")
        assert str(2**70) in tables_view(m, ["a.odd"], sql="SELECT * FROM t1")
        assert not m.sources["x.none"].parsed
    finally:
        m.close()


def test_a_copy_is_read_under_the_name_the_operator_is_for(home: Path) -> None:
    (home / "a.txt").write_text("同一内容", encoding="utf-8")
    (home / "备份").mkdir()
    (home / "备份" / "文档.xyz").write_text("同一内容", encoding="utf-8")
    code = (
        "from deepontology.operators import operator\n@operator(match='*.xyz')\n"
        "def read(path, doc):\n    doc.text('读到的文件名是 ' + path.name)\n"
    )
    _script(home / FOLDER, code, "xyz")
    assert main(["operator", "trust", "--all"]) == 0 and _build() == 0
    m = Map(home / FOLDER / MAP)
    assert "文档.xyz" in file_view(m, "a.txt")
    m.close()
    (home / "备份" / "文档.xyz").rename(home / "备份" / "新名.xyz")
    assert _build() == 0
    m = Map(home / FOLDER / MAP)
    assert "新名.xyz" in file_view(m, "a.txt"), "a result does not outlive the name it used"
    m.close()


def test_joined_tables_follow_a_new_build(home: Path) -> None:
    script = _script(home / FOLDER)
    for name in ("a.plan", "b.plan"):
        _plan(home, name, 3 if name == "a.plan" else 4)
    sql = "SELECT SUM(工时) AS s FROM t1"
    for factor, total in ((1, "6"), (10, "60")):
        script.write_text(SCRIPT.replace("int(b)", f"int(b) * {factor}"), encoding="utf-8")
        assert main(["operator", "trust", "--all"]) == 0 and _build() == 0
        m = Map(home / FOLDER / MAP)
        assert f"| {total} |" in tables_view(m, ["*.plan"], sql=sql)
        assert f"| {total} |" in file_view(m, "a.plan", sql=sql)
        m.close()


def test_the_order_of_operators_counts(tmp_path: Path) -> None:
    def config(*names: str) -> Config:
        entry = {"match": "*.x", "command": "x {input} {output}", "output": ".md"}
        return Config(
            operators=[CommandOperator.model_validate(entry | {"name": n}) for n in names]
        )

    first, second = (Operators.load(tmp_path, config(*n)).fingerprint() for n in ("ab", "ba"))
    assert first != second


def test_files_that_must_not_be_sent_are_marked_even_if_unreadable(
    home: Path, capsys: Output
) -> None:
    _plan(home)
    assert main(["rule", "add", "*.plan", "--no-send"]) == 0
    capsys.readouterr()
    assert main(["files", "*.plan", "--json"]) == 0
    row = json.loads(capsys.readouterr().out)["files"][0]
    assert row["treatment"] == "ignored" and row["send"] is False
