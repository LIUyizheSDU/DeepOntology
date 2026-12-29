"""The parts and definitions of files that an overview names."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from deepontology.contents import _DEFINES, _columns
from deepontology.demo import prepare
from deepontology.project import FOLDER, MAP
from deepontology.store import Map
from deepontology.views import overview


def test_columns_come_from_the_header_of_a_real_table() -> None:
    assert _columns("说明\n\n| 渠道 | 月份 | 2 |\n| --- | --- | --- |\n| a | b | c |") == [
        "渠道",
        "月份",
    ]
    assert _columns("| 只有一列 |\n| --- |\n| a |") == []
    assert _columns("| 没有 | 分隔行 |\n文字") == []


@pytest.mark.parametrize(
    "text",
    [
        "互动率 = (点赞+评论) ÷ 曝光量",
        "应收总额等于已回款与未回款之和",
        "GMV 口径为含退款",
        "Rate excluding returns",
    ],
)
def test_definitions_say_how_a_figure_is_made(text: str) -> None:
    assert _DEFINES.search(text)


@pytest.mark.parametrize("text", ["GMV 不低于 500 万", "市场增速为 23%", "Resolution rate is 90%"])
def test_values_are_not_definitions(text: str) -> None:
    assert not _DEFINES.search(text)


def test_years_and_escaped_bars_are_column_names() -> None:
    assert _columns("| 项目 | 2023 | 2024 | 1 |\n| --- | --- | --- | --- |") == [
        "项目",
        "2023",
        "2024",
    ]
    assert _columns("| a \\| b | c |\n| --- | --- |") == ["a | b", "c"]


def test_an_english_overview_names_the_columns_of_a_single_sheet(tmp_path: Path) -> None:
    m = Map(prepare(tmp_path / "demo", "en") / FOLDER / MAP)
    try:
        text = overview(m, "Add up the amounts of the purchase requests by department")
        assert "## What the main files contain" in text
        assert re.search(r"purchase_requests\.csv: table “.*department_manager, supplier_id", text)
    finally:
        m.close()


def test_the_advice_stays_and_no_heading_is_left_alone(m: Map) -> None:
    for budget in (250, 400, 600, 2000):
        text = overview(m, "统计研发部 2024 年设备采购的预算执行率", budget)
        assert 'search("一个具体问题")' in text
        assert not re.search(r"## 主要文件的内容[^\n]*\n(\n|$)", text)
