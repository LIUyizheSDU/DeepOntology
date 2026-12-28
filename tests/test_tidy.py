"""Repeated notes are joined only when nothing is lost."""

from __future__ import annotations

from deepontology.build.extract import Claim, Ref, _reword
from deepontology.build.relations import _subject
from deepontology.build.tidy import _ident, covered, look_alike
from deepontology.i18n import work_in


def _claim(text: str, **more: object) -> Claim:
    proof = [Ref(segment="S1", quote=text)]
    facts = {"type": "rule", "verdict": "verified", "evidence": proof, **more}
    return Claim(source="报销", text=text, **facts)  # type: ignore[arg-type]


def test_only_similar_notes_are_compared() -> None:
    a = _claim("员工报销应在费用发生后 30 天内提交申请")
    b = _claim("费用发生后 30 天内提交报销申请")
    c = _claim("机票由行政部统一预订")
    assert look_alike([a, b, c]) == [[a, b]]


def test_a_note_with_more_facts_is_kept() -> None:
    short = _claim("费用发生后提交报销申请")
    long = _claim("费用发生后 30 天内提交报销申请")
    assert covered(long, short)
    assert not covered(short, long)
    own = [Ref(segment="S2", quote="x")]
    assert not covered(_claim(long.text, condition="合作方甲", evidence=own), short)
    assert covered(_claim(long.text, condition="境内出差"), short)  # Same passage.
    assert not covered(_claim("报销申请由财务部审核并归档"), short)
    assert not covered(short, _claim("费用发生后提交报销申请", condition="仅限境外出差"))
    assert not covered(_claim("费用发生后提交报销申请", verdict="partial"), short)


def test_version_marks_do_not_change_the_subject() -> None:
    assert _subject("a/618大促方案_v1.md") == _subject("b/618大促方案_v3_最终版.md")
    assert _subject("KOL内容规范_v1.3.md") != _subject("Logo使用规范_v1.1.md")


def test_a_repeated_line_still_names_its_note() -> None:
    assert _ident("t3") == "t3" and _ident("[t12] rule｜关于「报销」：t3 之后提交") == "t12"


def test_a_corrected_wording_is_split_into_its_parts() -> None:
    claim = _claim("旧说法", value="5", unit="天")
    _reword(claim, "关于「报销」：应提交发票。｜条件：境内出差｜例外：餐补；市内交通｜数值：30天")
    assert claim.text == "应提交发票。" and claim.condition == "境内出差"
    assert claim.exceptions == ["餐补", "市内交通"] and (claim.value, claim.unit) == ("30天", "")
    work_in("en")
    _reword(claim, "Invoices are due. | Condition: domestic trips | Value: 30 days")
    assert claim.text == "Invoices are due." and claim.condition == "domestic trips"
    assert claim.value == "30 days" and claim.exceptions == []
