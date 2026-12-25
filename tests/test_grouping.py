"""Names, sketches and the choice between series, versions and copies."""

from __future__ import annotations

from pathlib import Path

import pytest

from deepontology_v2.build.content import read_content
from deepontology_v2.build.grouping import Group, Item, find_groups, keep_ids, read_name
from deepontology_v2.build.sketch import overlap, shingles, sketch

RULES = "\n\n".join(
    f"## 第{n}节\n\n关于事项{n}的管理要求：各部门应当在{n + 3}个工作日内完成{n * 17}号登记并归档。"
    for n in range(1, 30)
)


def items(tmp_path: Path, files: dict[str, str]) -> list[Item]:
    out = []
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        out.append(Item(name, name, read_content(path, path.suffix).features))
    return out


def table(start: int, count: int = 40) -> str:
    rows = "\n".join(f"{i},物品{i},{i * 3}" for i in range(start, start + count))
    return f"编号,名称,数量\n{rows}\n"


@pytest.mark.parametrize(
    ("stem", "version"),
    [
        ("比亚迪牌BYD6810B3EV1型纯电动城市客车", ()),
        ("2601.19092v2", ()),
        ("采购管理办法_v2.1", (2, 1)),
        ("采购管理办法 第3版", (3,)),
    ],
)
def test_version_marks_in_names(stem: str, version: tuple[int, ...]) -> None:
    assert read_name(stem).version == version


@pytest.mark.parametrize(
    ("stem", "core", "date"),
    [
        ("2024年1月_后勤工作日志", "后勤工作日志", "2024-01"),
        ("2024年Q4_折旧汇总", "折旧汇总", "2024-12"),
        ("202401_留存数据", "留存数据", "2024-01"),
        ("评估报告_2025年度", "评估报告", "2025"),
    ],
)
def test_dates_in_names(stem: str, core: str, date: str) -> None:
    name = read_name(stem)
    assert (name.core, name.date) == (core, date)


def test_sketch_estimates_overlap() -> None:
    left, right = shingles(RULES), shingles(RULES + "\n\n" + "新增的一条附则内容。" * 3)
    jaccard, contained = overlap(*sketch(left), *sketch(right))
    exact = len(left & right) / len(left | right)
    assert abs(jaccard - exact) < 0.08 and contained > 0.9


def test_monthly_tables_are_a_series(tmp_path: Path) -> None:
    files = {f"日志/2024年{m}月_日志.csv": table(m * 100) for m in range(1, 13)}
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "series" and len(group.members) == 12
    assert group.uniform and len(group.representatives) == 3
    assert group.members[0].endswith("2024年1月_日志.csv")
    assert group.members[-1].endswith("2024年12月_日志.csv")


def test_similar_names_with_other_columns_are_not_grouped(tmp_path: Path) -> None:
    files = {
        "a/数据_1.csv": table(1),
        "a/数据_2.csv": "城市,人口,面积\n" + "\n".join(f"城{i},{i},{i}" for i in range(20)),
        "a/数据_3.csv": "日期,温度,湿度\n" + "\n".join(f"2024-01-{i},{i},9" for i in range(10, 30)),
    }
    assert find_groups(items(tmp_path, files)) == []


def test_records_in_one_template_are_not_versions(tmp_path: Path) -> None:
    form = "访问记录\n\n来访单位：{0}\n\n接待人：{1}\n\n以上信息由前台登记，如有疑问请联系行政部。"
    files = {
        f"{folder}/访问记录_{n}.md": form.format(unit, name)
        for folder, n, unit, name in (
            ("存档", 7438, "甲公司", "王一"),
            ("会议/24年", 6820, "乙集团", "李二"),
            ("待办", 6894, "丙中心", "赵三"),
        )
    }
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "series" and "分散" in group.reason
    files.pop("待办/访问记录_6894.md")
    for path in tmp_path.rglob("*.md"):
        path.unlink()
    assert find_groups(items(tmp_path, files)) == []


def test_one_outline_for_many_subjects_is_a_series(tmp_path: Path) -> None:
    names = ["泰国", "越南", "新加坡", "菲律宾", "马来西亚"]
    outline = "\n\n".join(f"## {h}\n\n关于{h}的说明。" for h in ("概况", "准入", "渠道", "预算"))
    files = {f"出海/{n}_市场进入策略.md": f"# {n}策略\n\n{outline}" for n in names}
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "series" and len(group.members) == 5
    assert not group.uniform and group.representatives == group.members
    subjects = ("声音规范_v2.3", "标志使用规范_v1.1")
    pair = {f"品牌/{n}.md": RULES.replace("各部门", n) for n in subjects}
    other = tmp_path / "other"
    assert all(not g.sure for g in find_groups(items(other, pair)))


def test_reports_of_two_months_are_not_versions(tmp_path: Path) -> None:
    files = {"a/2024-01_分析报告.md": RULES, "b/2024-03_分析报告.md": RULES + "\n\n三月补充。"}
    # They overlap, so the model gets to see them, but nothing is claimed.
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "similar" and not group.sure and not group.current


def test_unrelated_papers_are_not_a_series(tmp_path: Path) -> None:
    words = ["alpha beta gamma delta", "solar wind turbine grid", "protein folding cell wall"]
    files = {
        f"papers/2601.0000{n}v1.txt": " ".join(f"{w} {i}{n}" for i in range(80))
        for n, w in enumerate(words)
    }
    assert find_groups(items(tmp_path, files)) == []


def test_marked_versions_name_the_current_one(tmp_path: Path) -> None:
    files = {
        "制度/采购办法_v1.md": RULES,
        "制度/采购办法_v2.md": RULES.replace("事项3的", "事项三的") + "\n\n新增附则。",
    }
    (group,) = find_groups(items(tmp_path, files))
    # Names only suggest the current version; the model or a person confirms it.
    assert group.kind == "versions" and not group.sure
    assert group.current == "制度/采购办法_v2.md" and group.basis == "version_number"


def test_a_rewritten_version_is_not_left_out(tmp_path: Path) -> None:
    files = {
        "a/方案_v1.md": RULES,
        "a/方案_v2.md": RULES + "\n\n补充说明。",
        "a/方案_v3.md": "# 全新方案\n\n" + "完全不同的写法，重新安排了目标、预算和排期。" * 20,
    }
    (group,) = find_groups(items(tmp_path, files))
    assert len(group.members) == 3 and group.current == "a/方案_v3.md" and not group.sure


def test_yearly_policies_need_a_check(tmp_path: Path) -> None:
    files = {
        "制度/差旅制度_2024.md": RULES,
        "制度/差旅制度_2025.md": RULES.replace("归档", "存档", 5),
    }
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "versions" and not group.sure
    assert group.current == "制度/差旅制度_2025.md"


def test_same_name_with_other_rows_is_not_a_version(tmp_path: Path) -> None:
    files = {"产品/customer_list.csv": table(1), "销售/customer_list.csv": table(5000)}
    assert find_groups(items(tmp_path, files)) == []


def test_same_text_in_two_formats(tmp_path: Path) -> None:
    files = {"a/说明.md": RULES, "a/说明.txt": RULES}
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "same_content" and group.current == "a/说明.md"


def test_identical_text_is_grouped_whatever_the_name(tmp_path: Path) -> None:
    files = {
        "计划/event_plan_14.md": RULES,
        "活动/双11主活动.md": RULES.replace("\n\n", "\n\n\n"),
        "备份/v2.txt": RULES,
        "活动/双12.md": RULES.replace("归档", "存档"),
    }
    found = find_groups(items(tmp_path, files))
    copies = next(g for g in found if g.kind == "same_content")
    assert copies.sure and set(copies.members) == set(files) - {"活动/双12.md"}
    # A backup is never the copy to read.
    assert copies.current != "备份/v2.txt"


def test_an_excerpt_points_to_the_full_text(tmp_path: Path) -> None:
    chapter = RULES[: len(RULES) // 3]
    files = {"预案/生产安全事故应急预案.md": RULES, "下载/应急响应1.txt": chapter}
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "excerpt" and group.current == "预案/生产安全事故应急预案.md"


def test_one_template_in_many_folders_is_one_series(tmp_path: Path) -> None:
    body = "工单号,地点,负责人,工时\n{0},车间{0},员工{0},{0}\n{0}9,仓库,乙,3\n"
    files = {
        f"{folder}/工单_{n}.csv": body.format(n)
        for folder, numbers in (("甲", (1, 2, 3)), ("乙", (11, 12, 13)), ("丙", (21,)))
        for n in numbers
    }
    (group,) = find_groups(items(tmp_path, files))
    assert group.kind == "series" and len(group.members) == 7


def test_group_ids_are_kept_when_members_join() -> None:
    group = Group("sg_new", "series", ["a", "b", "c"], "")
    keep_ids([group], {"sg_old": ("series", {"b", "c"}), "vg_x": ("versions", {"a"})})
    assert group.id == "sg_old"
