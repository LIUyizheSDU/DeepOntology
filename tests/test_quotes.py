"""Program checks of quotes and numbers."""

from __future__ import annotations

import pytest

from deepontology_v2.build.quotes import find_quote, missing_numbers, place_quote, widen
from deepontology_v2.build.segment import Piece
from deepontology_v2.build.work import Seg


def seg(ident: str, text: str) -> Seg:
    return Seg(ident, "f", "a.md", 0, Piece(locator="all", text=text, tokens=1))


def test_quotes_are_found_despite_layout_and_marks() -> None:
    text = "| 金额 | **审批人** |\n第三条　单笔超过 50,000 元的，\n由总经理审批。"
    assert find_quote("单笔超过50,000元的，由总经理审批", text).startswith("单笔超过 50,000")
    assert find_quote("金额审批人", text) == "金额 | **审批人"
    assert find_quote("单笔超过80,000元的", text) == ""


def test_a_quote_moves_to_the_segment_that_holds_it() -> None:
    segs = [seg("s1", "差旅费按标准报销。"), seg("s2", "住宿费上限 500 元。超出部分自理。")]
    assert place_quote("住宿费上限500元", segs, "s1") == [("s2", "住宿费上限 500 元")]
    # Every part of a shortened quote must be real.
    assert len(place_quote("差旅费按标准……超出部分自理", segs)) == 2
    assert place_quote("差旅费按标准……不予报销", segs) == []


@pytest.mark.parametrize(
    ("claim", "source", "missing"),
    [
        ("3个工作日内提交", "应在三个工作日内提交", []),
        ("超过5万元", "超过50,000元", []),
        ("折扣率 80%", "折扣率为 0.8", []),
        ("期限 15 天", "期限十五日", []),
        ("一个部门负责", "由行政部负责", []),
        ("不超过 30 天", "不超过 20 天", [30.0]),
    ],
)
def test_numbers_are_compared_by_value(claim: str, source: str, missing: list[float]) -> None:
    assert missing_numbers(claim, [source]) == missing


def test_the_line_with_a_missing_number_is_found() -> None:
    text = "审批权限如下。\n- 5000 元以下：部门负责人\n- 20000 元以下：分管副总"
    assert widen([20000.0], seg("s", text)) == "- 20000 元以下：分管副总"
    assert widen([7.0], seg("s", text)) == ""
