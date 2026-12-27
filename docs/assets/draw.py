"""Draw the still pictures of the README: python docs/assets/draw.py

Light cards in the colours of the film, in English and Chinese. The benchmark numbers are read from
bench/results/n2.json, the terminal shows the bundled demo. The film and the animations
are in film/.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
FONT = "system-ui,-apple-system,'Segoe UI','PingFang SC','Noto Sans CJK SC','Microsoft YaHei',sans-serif"
MONO = "ui-monospace,'SF Mono',Menlo,Consolas,'Noto Sans Mono CJK SC',monospace"
BG, EDGE, INK, SOFT = "#f6f8fb", "#d5dde7", "#14202e", "#5a6878"
BLUE, AMBER, HOT, GREY, PAPER, DARK = (
    "#1f5fd0",
    "#ffd76a",
    "#cf3a26",
    "#a9b5c2",
    "#ffffff",
    "#14202e",
)
OCHRE, SKY, MINT, GREEN = "#b86e00", "#e8f0fd", "#e5f5ec", "#14804a"
LIGHT = {"ink": "#17202b", "blue": "#1d4e7a", "ochre": "#b7791f", "on": "#ffffff"}
NIGHT = {"ink": "#e2e8ef", "blue": "#6fa3d8", "ochre": "#e2b35a", "on": "#0f1721"}
OUT = f'stroke="{EDGE}" stroke-width="2"'
RING = f'stroke="{BLUE}" stroke-width="2"'


def svg(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="{FONT}">{body}</svg>\n'
    )


def card(width: int, height: int, body: str) -> str:
    """A light rounded panel."""
    panel = f'<rect x=".75" y=".75" width="{width - 1.5}" height="{height - 1.5}" rx="16" fill="{BG}" stroke="{EDGE}" stroke-width="1.5"/>'
    return svg(width, height, panel + body)


def text(
    x: float, y: float, value: str, size: float, fill: str = INK, weight: int = 400, more: str = ""
) -> str:
    value = value.replace("&", "&amp;").replace("<", "&lt;")
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" {more}>{value}</text>'


def rect(x: float, y: float, w: float, h: float, fill: str, r: float = 0, more: str = "") -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" {more}/>'


def mark(c: dict[str, str]) -> str:
    """The logo in a 32 x 32 box: knowledge above, files below, joined by evidence."""
    dots = "".join(
        f'<circle cx="{x}" cy="{y}" r="1.6"/>' for x, y in ((9.5, 8), (16, 5), (22.5, 8), (16, 11))
    )
    return (
        f'<path d="M9.5 8v15M22.5 8v15" stroke="{c["ochre"]}" stroke-width="1.6" stroke-dasharray="2 1.3"/>'
        f'<path d="M16 17 30 23.5 16 30 2 23.5z" fill="{c["ochre"]}"/>'
        f'<path d="M16 1.5 30 8 16 14.5 2 8z" fill="{c["blue"]}"/><g fill="{c["on"]}">{dots}</g>'
    )


def logo(c: dict[str, str]) -> str:
    return svg(
        480, 96, f'<g transform="scale(3)">{mark(c)}</g>'
        + text(112, 62, "DeepOntology", 46, c["ink"], 700, 'letter-spacing="-1"'),
    )  # fmt: skip


# ------------------------------------------------------------------ feature cards, 560 x 300


def sheet(x: float, y: float, w: float, h: float, title: str, more: str = "", rows: int = 3) -> str:
    """A page of paper with a title and grey lines."""
    lines = "".join(
        rect(x + 16, y + 48 + i * 17, (w - 32) * (0.95, 0.8, 0.88, 0.7)[i % 4], 6, "#dfe5ec", 3) for i in range(rows)
    )  # fmt: skip
    return f"<g {more}>{rect(x, y, w, h, PAPER, 8, OUT)}{text(x + 16, y + 34, title, 14, DARK, 700)}{lines}</g>"


def feature_conflict(en: bool) -> str:
    left, right = (
        ("Policy 2025", "Meeting, June 2025") if en else ("采购办法 2025 版", "2025 年 6 月例会")
    )
    unit = "working days" if en else "个工作日"

    def page(x: int, name: str, number: str, turn: int, fill: str) -> str:
        return (
            f'<g><g transform="rotate({turn} {x + 105} 150)">{rect(x, 42, 210, 214, PAPER, 10, OUT)}'
            + text(x + 20, 82, name, 16, DARK, 700)
            + rect(x + 14, 104, 182, 118, fill, 4)
            + text(x + 105, 185, number, 100, DARK, 900, 'text-anchor="middle"')
            + text(x + 105, 213, unit, 21, DARK, 800, 'text-anchor="middle"')
            + "</g></g>"
        )

    return card(
        560, 300,
        page(48, left, "5", -4, "#edf1f5")
        + f'<path d="M92 156 214 142" stroke="{HOT}" stroke-width="11" stroke-linecap="round"/>'
        + '<g>' + page(302, right, "3", 4, AMBER) + "</g>",
    )  # fmt: skip


def feature_quote(en: bool) -> str:
    fact = "File within 3 working days" if en else "3 个工作日内补单"
    when = "from 1 July 2025" if en else "2025 年 7 月 1 日起"
    line = "deadline is cut to 3 working days" if en else "补单期限缩短为 3 个工作日"
    rows = "".join(rect(70, y, w, 8, "#dfe5ec", 4) for y, w in ((186, 380), (234, 410), (254, 300)))
    return card(
        560, 300,
        f'<g>{rect(120, 26, 320, 78, "#e8f0fd", 12, f"stroke={chr(34)}{BLUE}{chr(34)} stroke-width={chr(34)}2{chr(34)}")}'
        + text(280, 59, fact, 20, INK, 700, 'text-anchor="middle"') + text(280, 85, when, 15, SOFT, 400, 'text-anchor="middle"') + "</g>"
        + f'<path d="M280 104V206" stroke="{BLUE}" stroke-width="2.5"/>'
        + rect(46, 150, 468, 170, PAPER, 8, OUT) + rows + f'<path d="M280 104V206" stroke="{BLUE}" stroke-width="2.5"/>'
        + rect(64, 202, 420, 26, PAPER) + f'<rect x="64" y="202" width="{330 if en else 260}" height="26" rx="3" fill="{AMBER}"/>'
        + text(72, 221, line, 17, DARK, 700),
    ).replace('height="170" rx="8"', 'height="149" rx="0"')  # fmt: skip


def table(
    x: int,
    y: int,
    name: str,
    head: tuple[str, str],
    rows: list[tuple[str, str]],
    lit: int,
) -> str:
    out = rect(x, y, 214, 128, "#ffffff", 8, f'stroke="{EDGE}"') + text(
        x + 12, y + 21, name, 13, SOFT, 600
    )
    for i, (a, b) in enumerate([head, *rows]):
        top = y + 32 + i * 24
        if i == lit:
            out += f'<rect x="{x + 4}" y="{top}" width="206" height="23" rx="3" fill="#cfe0fb"/>'
        ink = SOFT if not i else INK
        out += text(x + 12, top + 17, a, 13.5, ink, 700 if not i else 400) + text(
            x + 202, top + 17, b, 13.5, ink, 700 if not i else 400, 'text-anchor="end"'
        )
    return out


def feature_sql(en: bool) -> str:
    ids = ("supplier", "total") if en else ("供应商编号", "合计")
    names = ("supplier", "name") if en else ("供应商编号", "名称")
    logistics, company, optics = (
        ("Qingmu Logistics", "Ruian Testing", "Mingche Optics")
        if en
        else ("青木物流", "瑞安检测", "明澈光电")
    )
    suppliers = ["S005", "S006", "S001"]  # real rows and totals of the demo
    return card(
        560, 300,
        table(38, 28, "contracts.csv, by supplier" if en else "合同台账（按供应商合计）", ids, [(suppliers[0], "193,200"), (suppliers[1], "451,600"), (suppliers[2], "181,800")], 2)
        + table(308, 28, "suppliers.csv" if en else "合格供应商名录.csv", names, [(suppliers[0], logistics), (suppliers[1], company), (suppliers[2], optics)], 2)
        + f'<path d="M145 156v34h135v18M415 156v34H280" fill="none" stroke="{BLUE}" stroke-width="2.5"/>'
        + f'<g>{rect(118, 210, 324, 62, SKY, 10, RING)}' + text(138, 249, company, 21, DARK, 800) + text(424, 249, "451,600", 21, DARK, 800, 'text-anchor="end"') + "</g>",
    )  # fmt: skip


def feature_versions(en: bool) -> str:
    names = (
        ("Policy 2024", "Policy 2025", "2025 (copy)")
        if en
        else ("采购办法 2024", "采购办法 2025", "2025 版副本")
    )
    tags = ("replaced", "in force", "same text") if en else ("已被替代", "现行", "内容相同")
    out = ""
    for i, x in ((0, 34), (2, 366), (1, 200)):
        live = i == 1
        out += (
            f'<g opacity="{1 if live else 0.75}">'
            + (rect(x - 4, 64, 168, 192, GREEN, 11) if live else "")
            + sheet(x, 68, 160, 184, names[i], rows=5)
            + f'<g>{rect(x + 16, 208, 128, 30, MINT if live else "#e9edf2", 15)}'
            + text(x + 80, 228, tags[i], 14.5, GREEN if live else SOFT, 800, 'text-anchor="middle"') + "</g></g>"
        )  # fmt: skip
    return card(560, 300, out)


def feature_rules(en: bool) -> str:
    rows = [
        (
            "regulations/**" if en else "法规/**",
            "read every passage" if en else "每一段都细读",
            BLUE,
        ),
        (
            "orders/*.xlsx" if en else "订单/*.xlsx",
            "amounts in 10,000 CNY" if en else "金额单位是万元",
            OCHRE,
        ),
        (
            "hr/**" if en else "人事/**",
            "not sent to the model" if en else "建图时不发给模型",
            HOT,
        ),
    ]
    out = ""
    for i, (path, wish, color) in enumerate(rows):
        y = 34 + i * 80
        out += (
            f'<g>{rect(38, y, 484, 66, "#ffffff", 12, f"stroke={chr(34)}{EDGE}{chr(34)}")}{rect(38, y + 14, 6, 38, color, 3)}'
            + text(64, y + 41, path, 19, INK, 600, f'style="font-family:{MONO.replace(chr(39), "")}"')
            + text(500, y + 41, wish, 18, SOFT, 500, 'text-anchor="end"') + "</g>"
        )  # fmt: skip
    return card(560, 300, out)


def feature_file(en: bool) -> str:
    kinds = ["DOCX", "XLSX", "PPTX", "PDF", "CSV", "PNG"]
    out = ""
    for i, kind in enumerate(kinds):
        x, y = 36 + (i % 2) * 92, 34 + (i // 2) * 80
        out += (
            f'<path d="M{x + 80} {y + 33}C{x + 170} {y + 33} 260 150 330 150" fill="none" stroke="{EDGE}" stroke-width="2.5"/>'
            f'<g>{rect(x, y, 80, 66, PAPER, 6, OUT)}{rect(x, y, 80, 7, [BLUE, "#2b9a5f", HOT, "#d33c2c", GREY, OCHRE][i])}'
            + text(x + 40, y + 43, kind, 18, DARK, 800, 'text-anchor="middle"') + "</g>"
        )  # fmt: skip
    disc = lambda y, fill: f'<ellipse cx="424" cy="{y}" rx="92" ry="25" fill="{fill}"/>'  # noqa: E731
    out += (
        f'<path d="M332 82V212a92 25 0 0 0 184 0V82z" fill="#17489e"/>{disc(82, BLUE)}'
        + "".join(
            f'<path d="M332 {y}a92 25 0 0 0 184 0" fill="none" stroke="#5a8fe6" stroke-width="3"/>'
            for y in (126, 169)
        )
    )
    out += text(424, 157, "map.sqlite", 22, PAPER, 800, 'text-anchor="middle"')
    out += text(
        424,
        272,
        "no server, no GPU" if en else "不用服务器，不用 GPU",
        17,
        SOFT,
        600,
        'text-anchor="middle"',
    )
    return card(560, 300, out)


# ------------------------------------------------------------------ how it works, 1200 x 330

STEPS = {
    "en": [("Survey", ["parse every file,", "tell versions apart"]), ("Choose", ["pick what deserves", "close reading"]), ("Extract", ["rules, definitions,", "metrics, columns"]), ("Check", ["quote and numbers", "against the file"]), ("Compile", ["nodes, relations,", "search index"])],
    "zh": [("盘点", ["解析每份文件，", "分清新旧版本"]), ("选材", ["挑出值得细读", "的段落"]), ("抽取", ["规定、定义、", "口径和数据列"]), ("核对", ["拿引句和数字", "去对原文"]), ("编译", ["节点、关系、", "检索索引"])],
}  # fmt: skip


def how(lang: str) -> str:
    en = lang == "en"
    icons = [
        '<path d="M4 3h13l7 7v19H4z"/><path d="M17 3v7h7M9 16h10M9 22h10"/>',
        '<path d="M3 5h26L19 17v11l-6-4v-7z"/>',
        '<path d="M5 10c0-4 3-6 7-6v6c-2 0-3 1-3 3h3v9H5zM18 10c0-4 3-6 7-6v6c-2 0-3 1-3 3h3v9h-7z"/>',
        '<circle cx="16" cy="16" r="13"/><path d="M9 16l5 5 9-10"/>',
        '<ellipse cx="16" cy="7" rx="12" ry="4"/><path d="M4 7v18c0 2 5 4 12 4s12-2 12-4V7M4 16c0 2 5 4 12 4s12-2 12-4"/>',
    ]
    out = text(40, 48, "BUILD ONCE" if en else "建一次", 15, OCHRE, 800, 'letter-spacing="2"')
    out += text(
        40, 262, "ASK MANY TIMES" if en else "问很多次", 15, BLUE, 800, 'letter-spacing="2"'
    )
    for i, (title, lines) in enumerate(STEPS[lang]):
        x = 40 + i * 230
        out += f'<rect x="{x}" y="66" width="200" height="150" rx="14" fill="#ffffff" stroke="{EDGE}" stroke-width="2"/>'
        out += f'<g transform="translate({x + 18} 84)" fill="none" stroke="{BLUE}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round">{icons[i]}</g>'
        out += text(x + 62, 109, title, 24, INK, 800) + "".join(
            text(x + 18, 156 + k * 25, s, 17, SOFT) for k, s in enumerate(lines)
        )
        if i < 4:
            out += f'<path d="M{x + 202} 141h26" stroke="{BLUE}" stroke-width="2.5"/>'
    ask = [("overview", "a whole task", "整个任务"), ("search", "one question", "一个问题"), ("get_node", "all about one thing", "一个对象的全部"), ("read", "files, folders, SQL", "文件、文件夹、SQL")]  # fmt: skip
    out += f'<path d="M1060 218v44H222" fill="none" stroke="{BLUE}" stroke-width="3"/>'
    out += rect(214, 240, 760, 44, BG)
    for i, (tool, a, b) in enumerate(ask):
        x = 270 + i * 194
        out += rect(x - 16, 236, 186, 62, "#e8f0fd", 12, f'stroke="{BLUE}" stroke-width="1.5"')
        out += text(x, 262, tool, 18, INK, 800) + text(x, 285, a if en else b, 14.5, SOFT)
    return card(1200, 326, out)


# ------------------------------------------------------------------ results

RECORDED = json.loads((HERE.parents[1] / "bench/results/n2.json").read_text(encoding="utf-8"))["S"][
    "全部"
]


def results(en: bool) -> str:
    """Three measures with their own units, so three small charts."""
    names = ("Files only", "With DeepOntology") if en else ("只有文件", "加上 DeepOntology")
    out = rect(40, 27, 14, 14, GREY, 3) + text(62, 40, names[0], 16, SOFT, 600)
    out += rect(172, 27, 14, 14, BLUE, 3) + text(194, 40, names[1], 16, SOFT, 600)
    note = "79 tasks, 2 runs each" if en else "79 道题，每题各跑 2 遍"
    out += text(1160, 40, note, 16, SOFT, 400, 'text-anchor="end"')
    seconds, tokens, passed = (RECORDED[k] for k in ("sec", "tot", "ok"))
    charts = [
        (
            "Time per task" if en else "每题用时",
            seconds,
            max(seconds[:2]),
            lambda v: f"{v:,.0f}" + (" s" if en else " 秒"),
            "%",
        ),
        (
            "Tokens per task" if en else "每题 token",
            tokens,
            max(tokens[:2]),
            lambda v: f"{v / 100:.2f} M" if en else f"{v:.0f} 万",
            "%",
        ),
        (
            "Rubric items met" if en else "评分细则达成率",
            passed,
            1,
            lambda v: f"{v:.1%}",
            "points" if en else "个百分点",
        ),
    ]
    for i, (label, values, full, shown, unit) in enumerate(charts):
        x = 40 + i * 384
        out += rect(x, 60, 352, 224, PAPER, 14, f'stroke="{EDGE}"') + text(
            x + 24, 96, label, 18, SOFT, 600
        )
        change = f"{values[2] * 100:+.1f}".replace("-", "−") + ("%" if unit == "%" else "")
        words = (
            ""
            if unit == "%"
            else f' <tspan font-size="20" font-weight="600" letter-spacing="0" fill="{SOFT}">{unit}</tspan>'
        )
        out += text(x + 22, 158, change, 56, INK, 900, 'letter-spacing="-2"').replace(
            "</text>", words + "</text>"
        )
        for k, value in enumerate(values[:2]):
            y, long = 192 + k * 38, round(216 * value / full, 1)
            out += f'<path d="M{x + 24} {y}h{long - 4}a4 4 0 0 1 4 4v14a4 4 0 0 1-4 4h-{long - 4}z" fill="{BLUE if k else GREY}"/>'
            out += text(x + 34 + long, y + 17, shown(value), 17, INK, 700)
    return card(1200, 308, out)


# ------------------------------------------------------------------ the terminal

SESSION = {
    "en": [
        ("$ ", 'deepontology search "emergency purchase paperwork deadline"', INK),
        ("", "Most relevant statements:", SOFT),
        ("- ", "Rule: the deadline for emergency purchase paperwork is cut from 5 to", INK),
        ("  ", "3 working days. | Condition: from 1 July 2025", INK),
        ("    ", "source: Operations meeting, 18 June 2025", BLUE),
        ("- ", "Caution: the change goes into the policy at its next revision;", INK),
        ("  ", "the policy does not contain it yet.", INK),
        ("    ", "source: Operations meeting, 18 June 2025", BLUE),
        ("1. ", "Emergency purchase", OCHRE),
        ("   - ", "Rule: goods for a stopped line or a safety incident may be bought", INK),
        ("     ", "first; file the request and approvals within 5 working days.", INK),
        ("    ", "source: Purchasing Policy, 2025 edition", BLUE),
    ],
    "zh": [
        ("$ ", 'deepontology search "紧急采购 补单 期限"', INK),
        ("", "最相关的条目：", SOFT),
        ("- ", "规则：紧急采购补单期限由 5 个工作日缩短为 3 个工作日。", INK),
        ("  ", "｜条件：从 2025 年 7 月 1 日起", INK),
        ("    ", "来源 2025-06-18_运营例会纪要.md", BLUE),
        ("- ", "注意：补单期限缩短为 3 个工作日的调整在制度下次修订时写入，", INK),
        ("  ", "目前尚未写入制度。", INK),
        ("    ", "来源 2025-06-18_运营例会纪要.md", BLUE),
        ("1. ", "紧急采购", OCHRE),
        ("   - ", "规则：产线停工或安全事故所需物资可以先采购后补单，", INK),
        ("     ", "应在 5 个工作日内补齐请购单和审批。", INK),
        ("    ", "来源 《采购管理办法（2025 版）》", BLUE),
    ],
}


def terminal(lang: str) -> str:
    lines = SESSION[lang]
    out = "".join(
        f'<circle cx="{30 + i * 24}" cy="28" r="7" fill="{c}"/>'
        for i, c in enumerate(("#d9dfe7", "#d9dfe7", "#d9dfe7"))
    )
    out += f'<path d="M1 54H1199" stroke="{EDGE}"/>' + text(
        600,
        34,
        "bundled demo, excerpt, translated" if lang == "en" else "自带示例，查询结果摘录",
        15,
        SOFT,
        500,
        'text-anchor="middle"',
    )
    for i, (lead, words, color) in enumerate(lines):
        y = 94 + i * 31
        more = f'xml:space="preserve" style="font-family:{MONO.replace(chr(39), "")}"'
        x = 34 + len(lead) * 11.4
        if lead.strip():
            out += text(34, y, lead, 19, OCHRE, 700, more)
        if color == BLUE:
            out += f'<rect x="{x - 2}" y="{y - 13}" width="3" height="16" fill="{BLUE}"/>'
            x += 12
        out += text(
            round(x, 1),
            y,
            words,
            19,
            SOFT if color == BLUE else color,
            700 if color == OCHRE or not i else 400,
            more,
        )
    out += f'<rect x="34" y="{94 + len(lines) * 31 - 17}" width="11" height="22" fill="{BLUE}"/>'
    return card(1200, 94 + len(lines) * 31 + 26, out)


def main() -> None:
    def save(name: str, picture: str) -> None:
        (HERE / name).write_text(picture, encoding="utf-8")

    save("logo.svg", logo(LIGHT))
    save("logo-dark.svg", logo(NIGHT))
    save("icon.svg", svg(32, 32, mark(LIGHT)))
    for lang in ("en", "zh"):
        en = lang == "en"
        for name, draw in (
            ("conflict", feature_conflict), ("quote", feature_quote), ("sql", feature_sql),
            ("versions", feature_versions), ("rules", feature_rules), ("file", feature_file),
            ("results", results),
        ):  # fmt: skip
            save(f"{name}-{lang}.svg", draw(en))
        save(f"how-{lang}.svg", how(lang))
        save(f"terminal-{lang}.svg", terminal(lang))


if __name__ == "__main__":
    main()
