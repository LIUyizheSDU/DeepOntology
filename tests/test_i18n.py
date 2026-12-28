"""Everything a user or an agent reads exists in both languages."""

from __future__ import annotations

import ast
import asyncio
import json
import re
from importlib.resources import files
from pathlib import Path
from typing import get_args

import pytest

from deepontology import cli, i18n, manage
from deepontology.build import pipeline
from deepontology.build.cards import keyword_score
from deepontology.build.config import Task
from deepontology.build.grouping import read_name
from deepontology.build.llm import load_prompt, system_prompt
from deepontology.build.parsers import heading_level
from deepontology.build.progress import amount
from deepontology.build.quotes import missing_numbers, uncited
from deepontology.build.schemas import Verdicts
from deepontology.cli import main
from deepontology.mcp_server import create_server
from deepontology.text import pairs, sentences

PACKAGE = Path(str(files("deepontology")))
CHINESE = re.compile(r"[\u3400-\u9fff\u3000-\u303f\uff00-\uffef]")
HOLES = re.compile(r"\{[^{}]*\}")
#: Constants that are translated where they are shown.
SHOWN_LATER = re.compile(r"_LABELS|LABELS|READINGS|BRIEF|WISHES|USAGE|INSTRUCTIONS|_HELP|_TEXT")
SHOWN_LATER_TOO = {"ABOUT", "EPILOG", "CLIENTS", "MEMBER", "SEARCH_ONLY"}


def _texts() -> dict[str, str]:
    """Collect the Chinese texts of the package that are shown to somebody."""
    found: dict[str, str] = {}
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            roots: list[ast.AST] = []
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in {"t", "w"}:
                roots = list(node.args[:1])
            elif isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                name = getattr(target, "id", "")
                if SHOWN_LATER.search(name) or name in SHOWN_LATER_TOO:
                    roots = [node.value]
            for inner in (x for root in roots for x in ast.walk(root)):
                if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                    if CHINESE.search(inner.value):
                        found[inner.value] = f"{path.name}:{inner.lineno}"
    return found


def test_every_text_is_translated() -> None:
    words = json.loads((PACKAGE / "locale" / "en.json").read_text(encoding="utf-8"))
    texts = _texts()
    assert {k: v for k, v in texts.items() if k not in words} == {}
    assert [k for k, v in words.items() if CHINESE.search(v)] == []
    assert [k for k, v in words.items() if set(HOLES.findall(k)) != set(HOLES.findall(v))] == []


def test_every_hole_is_filled() -> None:
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") in {"t", "w"}):
                continue
            text = node.args[0].value if isinstance(node.args[0], ast.Constant) else None
            if isinstance(text, str) and "{0" in text:
                assert len(set(HOLES.findall(text))) == len(node.args) - 1, (path.name, text)


def test_the_page_is_translated() -> None:
    page = (PACKAGE / "ui.html").read_text(encoding="utf-8")
    start = page.index("const WORDS={")
    words = page[start : page.index("\n};", start)]
    known = set(re.findall(r"'((?:[^'\\\\]|\\\\.)*)':", words))
    used = set(re.findall(r"\bt\('((?:[^'\\\\]|\\\\.)*)'", page))
    assert {x for x in used if CHINESE.search(x)} - known == set()


@pytest.mark.parametrize("task", get_args(Task))
def test_prompts_exist_in_both_languages(task: str) -> None:
    names = load_prompt(task)[1]
    i18n.work_in("en")
    assert load_prompt(task)[1] == [i18n.w(n) for n in names]
    assert not CHINESE.search(system_prompt(task, Verdicts))  # type: ignore[arg-type]


POLICY = """# Purchasing Policy

## Approval

Purchases over 50,000 yuan must be approved by the general manager within three working days.

## Scope

This policy applies to all departments.
"""


@pytest.fixture
def office(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An English workspace on a computer without any wish for a language."""
    monkeypatch.setenv(i18n.VARIABLE, "")
    for module in (pipeline, manage):
        monkeypatch.setattr(module, "language_of_files", i18n.language_of_files)
    root = tmp_path / "office"
    (root / "policies").mkdir(parents=True)
    (root / "policies" / "Purchasing Policy.md").write_text(POLICY, encoding="utf-8")
    (root / "orders.csv").write_text(
        "order,department,amount\n" + "".join(f"PO-{i},Sales,{i * 100}\n" for i in range(1, 40)),
        encoding="utf-8",
    )
    monkeypatch.chdir(root)
    return root


def test_an_english_workspace_is_english_all_the_way(
    office: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["init", "--no-model"]) == 0
    assert 'language = "en"' in (office / ".deepontology" / "config.toml").read_text("utf-8")
    assert main(["build", "--no-vector", "--jobs", "1"]) == 0
    for command in (
        ["status"],
        ["files"],
        ["config", "list"],
        ["rule", "list"],
        ["conflicts"],
        ["fix", "list"],
        ["overview"],
        ["overview", "put together the approval rules for purchases"],
        ["search", "who approves purchases"],
        ["read", "policies/Purchasing Policy.md"],
        ["read", "orders.csv"],
        ["read", "orders.csv", "--sql", 'SELECT "row_number", amount FROM t1 LIMIT 2'],
        ["read", "/"],
    ):
        assert main(command) == 0, command
    assert main(["get", "missing"]) == 1
    shown = capsys.readouterr()
    assert "Purchasing Policy" in shown.out
    assert CHINESE.findall(shown.out + shown.err) == []
    report = (office / ".deepontology" / "report.md").read_text(encoding="utf-8")
    assert CHINESE.findall(report) == []


def test_agents_get_instructions_in_the_language_of_the_map(office: Path) -> None:
    assert main(["build", "--no-model", "--no-vector", "--jobs", "1"]) == 0
    server = create_server(office / ".deepontology" / "map.sqlite")
    tools = asyncio.run(server.list_tools())
    assert len(tools) == 4
    told = " ".join([server.instructions or "", *(x.description or "" for x in tools)])
    assert "overview" in told and not CHINESE.search(told)


def test_the_help_is_english(capsys: pytest.CaptureFixture[str]) -> None:
    i18n.use("en")
    text = cli._parser().format_help()
    assert "Turn a workspace into" in text and not CHINESE.search(text)


def test_choosing_a_language(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(i18n.VARIABLE)
    for name in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "zh_CN.UTF-8")
    assert (i18n.preferred(), i18n.preferred("en")) == ("zh", "en")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    assert (i18n.preferred(), i18n.preferred("zh")) == ("en", "zh")
    monkeypatch.setenv(i18n.VARIABLE, "zh")
    assert i18n.preferred("en") == "zh"
    (tmp_path / "a.md").write_text("采购办法 for all departments，由总经理审批", encoding="utf-8")
    assert i18n.language_of_files(tmp_path, ["a.md"]) == "zh"


def test_origins_are_shown_in_both_languages() -> None:
    stored = "内部制度；发布：Finance；适用：All staff"
    assert i18n.origin_text(stored) == stored
    i18n.work_in("en")
    assert i18n.origin_text(stored) == "internal policy; issued by Finance; applies to All staff"


def test_english_text_is_understood() -> None:
    i18n.work_in("en")
    text = "Purchases over 50,000 yuan must be approved. Orders arrive within three working days."
    assert len(sentences(text)) == 2
    assert keyword_score(text) >= 3
    assert missing_numbers("Delivery takes 3 working days", [text]) == []
    assert uncited(text, [text[:44]], [], strict=False) == [text[45:]]
    one, two = (
        "The general manager approves purchases",
        "Purchases need approval by the general manager",
    )
    assert len(pairs(one) & pairs(two)) >= 4
    assert not pairs(one) & pairs("Warehouses count their stock every month")
    assert heading_level("Chapter 2 Payments") == 1
    assert heading_level("Section 3 applies to all staff.") == 0
    assert read_name("Minutes March 2026").core == read_name("Minutes April 2026").core
    assert read_name("Minutes March 2026").date < read_name("Minutes April 2026").date


def test_amounts() -> None:
    assert (amount(234_000), amount(9_500)) == ("23 万", "9,500")
    i18n.use("en")
    assert (amount(234_000), amount(2_340_000), amount(9_500)) == ("234K", "2.3M", "9,500")
