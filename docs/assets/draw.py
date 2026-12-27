"""Draw the still pictures of the README: python docs/assets/draw.py

Dark cards that look the same on light and dark pages, in English and Chinese. The benchmark numbers
come from bench/results/n2.json, the terminal shows the bundled demo. Motion is CSS only, the last
frame is complete, and readers who ask for less motion get that frame. The film is in film/.
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
FONT = "system-ui,-apple-system,'Segoe UI','PingFang SC','Noto Sans CJK SC','Microsoft YaHei',sans-serif"
MONO = "ui-monospace,'SF Mono',Menlo,Consolas,'Noto Sans Mono CJK SC',monospace"
BG, EDGE, INK, SOFT, FAINT = "#0b1220", "#22314a", "#f4f7fb", "#9aabc0", "#1a263a"
BLUE, AMBER, HOT, GREY, PAPER, DARK = (
    "#4d8dff",
    "#ffb42e",
    "#ff5a30",
    "#64748b",
    "#f4eddf",
    "#0b1220",
)
ORANGE = "#d98a00"  # amber for data marks, validated next to BLUE on BG
LIGHT = {"ink": "#17202b", "blue": "#1d4e7a", "ochre": "#b7791f", "on": "#ffffff"}
NIGHT = {"ink": "#e2e8ef", "blue": "#6fa3d8", "ochre": "#e2b35a", "on": "#0f1721"}
STILL = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"


def svg(width: int, height: int, body: str, css: str = "") -> str:
    style = f"<style>{css}{STILL}</style>" if css else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="{FONT}">{style}{body}</svg>\n'
    )


def card(width: int, height: int, body: str, css: str = "") -> str:
    """A dark rounded panel with a faint grid."""
    grid = (
        '<defs><pattern id="g" width="28" height="28" patternUnits="userSpaceOnUse">'
        f'<path d="M28 0H0V28" fill="none" stroke="{FAINT}" stroke-width="1"/></pattern>'
        '<radialGradient id="r" cx=".5" cy="0" r="1"><stop offset="0" stop-color="#16243c"/>'
        f'<stop offset="1" stop-color="{BG}" stop-opacity="0"/></radialGradient></defs>'
    )
    panel = "".join(
        f'<rect x=".75" y=".75" width="{width - 1.5}" height="{height - 1.5}" rx="16" {fill}/>'
        for fill in (f'fill="{BG}"', 'fill="url(#g)" opacity=".55"', f'fill="url(#r)" stroke="{EDGE}" stroke-width="1.5"')
    )  # fmt: skip
    return svg(width, height, grid + panel + body, css)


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


def button(label: str, width: int, fill: str, ink: str, icon: str) -> str:
    return svg(
        width, 56, rect(1, 1, width - 2, 54, fill, 27, f'stroke="{EDGE}"' if fill == BG else "")
        + f'<g transform="translate(26 18)" fill="{ink}">{icon}</g>'
        + text(58, 35, label, 19, ink, 700),
    )  # fmt: skip


# ------------------------------------------------------------------ feature cards, 560 x 300


def sheet(x: float, y: float, w: float, h: float, title: str, more: str = "", rows: int = 3) -> str:
    """A page of paper with a title and grey lines."""
    lines = "".join(
        rect(x + 16, y + 48 + i * 17, (w - 32) * (0.95, 0.8, 0.88, 0.7)[i % 4], 6, "#cfc6b3", 3) for i in range(rows)
    )  # fmt: skip
    return f"<g {more}>{rect(x, y, w, h, PAPER, 6)}{rect(x, y, w, 7, DARK, 0)}{text(x + 16, y + 34, title, 14, DARK, 700)}{lines}</g>"


def feature_conflict(en: bool) -> str:
    left, right = (
        ("Policy 2025", "Meeting, June 2025") if en else ("采购办法 2025 版", "2025 年 6 月例会")
    )
    unit = "days" if en else "天"
    css = (
        ".a{animation:a 6s infinite}.b{animation:b 6s infinite}.s{stroke-dasharray:190;animation:s 6s infinite}.p{transform-box:fill-box;transform-origin:center;animation:p 6s infinite}"
        "@keyframes a{0%{transform:translate(-60px,10px);opacity:0}10%,100%{transform:none;opacity:1}}"
        "@keyframes b{0%,12%{transform:translate(60px,10px);opacity:0}24%,100%{transform:none;opacity:1}}"
        "@keyframes s{0%,34%{stroke-dashoffset:190}44%,100%{stroke-dashoffset:0}}"
        "@keyframes p{0%,40%{transform:scale(1)}46%{transform:scale(1.12)}54%,100%{transform:scale(1)}}"
    )

    def page(x: int, name: str, number: str, turn: int, group: str, fill: str) -> str:
        return (
            f'<g class="{group}"><g transform="rotate({turn} {x + 105} 150)">{rect(x, 42, 210, 214, PAPER, 8)}{rect(x, 42, 210, 9, DARK)}'
            + text(x + 20, 82, name, 16, DARK, 700)
            + rect(x + 14, 104, 182, 118, fill, 4)
            + text(x + 24, 206, number, 124, DARK, 900, 'letter-spacing="-4"')
            + text(x + 104, 206, unit, 34, DARK, 800)
            + "</g></g>"
        )

    return card(
        560, 300,
        page(48, left, "5", -4, "a", "#e6dcc6")
        + f'<path class="s" d="M66 176 252 154" stroke="{HOT}" stroke-width="11" stroke-linecap="round"/>'
        + '<g class="p">' + page(302, right, "3", 4, "b", AMBER) + "</g>",
        css,
    )  # fmt: skip


def feature_quote(en: bool) -> str:
    fact = "File within 3 working days" if en else "3 个工作日内补单"
    when = "from 1 July 2025" if en else "2025 年 7 月 1 日起"
    line = "deadline is cut to 3 working days" if en else "补单期限缩短为 3 个工作日"
    css = (
        ".m{transform-box:fill-box;transform-origin:left;animation:m 5s infinite}.w{stroke-dasharray:7 6;animation:w 1s linear infinite}.k{animation:k 5s infinite}"
        "@keyframes m{0%,18%{transform:scaleX(0)}36%,100%{transform:none}}@keyframes w{to{stroke-dashoffset:-13}}@keyframes k{0%,38%{opacity:.15}48%,100%{opacity:1}}"
    )
    rows = "".join(rect(70, y, w, 8, "#cfc6b3", 4) for y, w in ((186, 380), (234, 410), (254, 300)))
    return card(
        560, 300,
        f'<g class="k">{rect(120, 26, 320, 78, "#14284a", 12, f"stroke={chr(34)}{BLUE}{chr(34)} stroke-width={chr(34)}2{chr(34)}")}'
        + text(280, 59, fact, 20, INK, 700, 'text-anchor="middle"') + text(280, 85, when, 15, SOFT, 400, 'text-anchor="middle"') + "</g>"
        + f'<path class="w" d="M280 104V206" stroke="{AMBER}" stroke-width="3"/>'
        + rect(46, 150, 468, 170, PAPER, 8) + rows + f'<path class="w" d="M280 104V206" stroke="{ORANGE}" stroke-width="3"/>'
        + rect(64, 202, 420, 26, "#f4eddf") + f'<rect class="m" x="64" y="202" width="{330 if en else 260}" height="26" rx="3" fill="{AMBER}"/>'
        + text(72, 221, line, 17, DARK, 700),
        css,
    ).replace('height="170" rx="8"', 'height="149" rx="0"')  # fmt: skip


def table(
    x: int,
    y: int,
    name: str,
    head: tuple[str, str],
    rows: list[tuple[str, str]],
    lit: int,
    cls: str,
) -> str:
    out = rect(x, y, 214, 128, "#101b2f", 8, f'stroke="{EDGE}"') + text(
        x + 12, y + 21, name, 13, SOFT, 600
    )
    for i, (a, b) in enumerate([head, *rows]):
        top = y + 32 + i * 24
        if i == lit:
            out += f'<rect class="{cls}" x="{x + 4}" y="{top}" width="206" height="23" rx="3" fill="{BLUE}"/>'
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
    css = (
        ".l{animation:l 5s infinite}.o{animation:o 5s infinite}.w{stroke-dasharray:7 6;animation:w 1s linear infinite}@keyframes w{to{stroke-dashoffset:-13}}"
        "@keyframes l{0%,14%{opacity:0}24%,100%{opacity:.85}}@keyframes o{0%,34%{opacity:0;transform:translateY(12px)}46%,100%{opacity:1;transform:none}}"
    )
    suppliers = ["S005", "S006", "S001"]  # real rows and totals of the demo
    return card(
        560, 300,
        table(38, 28, "contracts.csv" if en else "合同台账_2025.csv", ids, [(suppliers[0], "193,200"), (suppliers[1], "451,600"), (suppliers[2], "181,800")], 2, "l")
        + table(308, 28, "suppliers.csv" if en else "合格供应商名录.csv", names, [(suppliers[0], logistics), (suppliers[1], company), (suppliers[2], optics)], 2, "l")
        + f'<path class="w" d="M145 156v34h135v18M415 156v34H280" fill="none" stroke="{AMBER}" stroke-width="3"/>'
        + f'<g class="o">{rect(118, 210, 324, 62, AMBER, 10)}' + text(138, 249, company, 21, DARK, 800) + text(424, 249, "451,600", 21, DARK, 800, 'text-anchor="end"') + "</g>",
        css,
    )  # fmt: skip


def feature_versions(en: bool) -> str:
    names = (
        ("Policy 2024", "Policy 2025", "2025 (copy)")
        if en
        else ("采购办法 2024", "采购办法 2025", "2025 版副本")
    )
    tags = ("replaced", "in force", "same text") if en else ("已被替代", "现行", "内容相同")
    css = (
        ".u{animation:u 5s infinite}.t{animation:t 5s infinite}@keyframes u{0%,14%{transform:none}30%,100%{transform:translateY(-16px)}}"
        "@keyframes t{0%,26%{opacity:0}38%,100%{opacity:1}}"
    )
    out = ""
    for i, x in ((0, 34), (2, 366), (1, 200)):
        live = i == 1
        out += (
            f'<g{" class=" + chr(34) + "u" + chr(34) if live else " opacity=" + chr(34) + ".5" + chr(34)}>'
            + (rect(x - 5, 63, 170, 194, AMBER, 11) if live else "")
            + sheet(x, 68, 160, 184, names[i], rows=5)
            + f'<g class="t">{rect(x + 16, 208, 128, 30, AMBER if live else "#cfc6b3", 15)}'
            + text(x + 80, 228, tags[i], 14.5, DARK, 800, 'text-anchor="middle"') + "</g></g>"
        )  # fmt: skip
    return card(560, 300, out, css)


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
            AMBER,
        ),
        (
            "hr/**" if en else "人事/**",
            "never sent to the model" if en else "建图时不发给模型",
            HOT,
        ),
    ]
    css = "".join(f".r{i}{{animation:r{i} 6s infinite}}@keyframes r{i}{{0%,{6 + i * 12}%{{opacity:0;transform:translateX(-24px)}}{16 + i * 12}%,100%{{opacity:1;transform:none}}}}" for i in range(3))  # fmt: skip
    out = ""
    for i, (path, wish, color) in enumerate(rows):
        y = 34 + i * 80
        out += (
            f'<g class="r{i}">{rect(38, y, 484, 66, "#101b2f", 12, f"stroke={chr(34)}{EDGE}{chr(34)}")}{rect(38, y + 14, 6, 38, color, 3)}'
            + text(64, y + 41, path, 19, INK, 600, f'style="font-family:{MONO.replace(chr(39), "")}"')
            + text(500, y + 41, wish, 18, SOFT, 500, 'text-anchor="end"') + "</g>"
        )  # fmt: skip
    return card(560, 300, out, css)


def feature_file(en: bool) -> str:
    kinds = ["DOCX", "XLSX", "PPTX", "PDF", "CSV", "PNG"]
    css = "".join(f".f{i}{{animation:f{i} 5s infinite}}@keyframes f{i}{{0%,{i * 5}%{{opacity:0;transform:translateX(-30px)}}{10 + i * 5}%,100%{{opacity:1;transform:none}}}}" for i in range(6))  # fmt: skip
    css += ".w{stroke-dasharray:7 6;animation:w 1s linear infinite}@keyframes w{to{stroke-dashoffset:-13}}"
    out = ""
    for i, kind in enumerate(kinds):
        x, y = 36 + (i % 2) * 92, 34 + (i // 2) * 80
        out += (
            f'<path class="w" d="M{x + 80} {y + 33}C{x + 170} {y + 33} 260 150 330 150" fill="none" stroke="{EDGE}" stroke-width="2.5"/>'
            f'<g class="f{i}">{rect(x, y, 80, 66, PAPER, 6)}{rect(x, y, 80, 7, [BLUE, "#2b9a5f", HOT, "#d33c2c", GREY, AMBER][i])}'
            + text(x + 40, y + 43, kind, 18, DARK, 800, 'text-anchor="middle"') + "</g>"
        )  # fmt: skip
    disc = lambda y, fill: f'<ellipse cx="424" cy="{y}" rx="92" ry="25" fill="{fill}"/>'  # noqa: E731
    out += (
        f'<path d="M332 82V212a92 25 0 0 0 184 0V82z" fill="#1d4fa8"/>{disc(82, BLUE)}'
        + "".join(
            f'<path d="M332 {y}a92 25 0 0 0 184 0" fill="none" stroke="{BLUE}" stroke-width="3"/>'
            for y in (126, 169)
        )
    )
    out += text(424, 157, "map.sqlite", 22, INK, 800, 'text-anchor="middle"')
    out += text(
        424,
        272,
        "no server, no GPU" if en else "不用服务器，不用 GPU",
        17,
        SOFT,
        600,
        'text-anchor="middle"',
    )
    return card(560, 300, out, css)


# ------------------------------------------------------------------ how it works, 1200 x 330

STEPS = {
    "en": [("Survey", ["parse every file,", "tell versions apart"]), ("Choose", ["pick what deserves", "close reading"]), ("Extract", ["rules, definitions,", "metrics, columns"]), ("Check", ["quote and numbers", "against the file"]), ("Compile", ["nodes, relations,", "search index"])],
    "zh": [("盘点", ["解析每份文件，", "分清新旧版本"]), ("选材", ["挑出值得细读", "的段落"]), ("抽取", ["规定、定义、", "口径和数据列"]), ("核对", ["拿引句和数字", "去对原文"]), ("编译", ["节点、关系、", "检索索引"])],
}  # fmt: skip


def how(lang: str) -> str:
    en = lang == "en"
    css = (
        ".w{stroke-dasharray:9 8;animation:w 1s linear infinite}@keyframes w{to{stroke-dashoffset:-17}}"
        + "".join(f".n{i}{{animation:n 7.5s {i * 1.1}s infinite both}}" for i in range(5))
        + "@keyframes n{0%,12%,100%{stroke:#22314a}4%{stroke:#ffb42e}}"
    )
    icons = [
        '<path d="M4 3h13l7 7v19H4z"/><path d="M17 3v7h7M9 16h10M9 22h10"/>',
        '<path d="M3 5h26L19 17v11l-6-4v-7z"/>',
        '<path d="M5 10c0-4 3-6 7-6v6c-2 0-3 1-3 3h3v9H5zM18 10c0-4 3-6 7-6v6c-2 0-3 1-3 3h3v9h-7z"/>',
        '<circle cx="16" cy="16" r="13"/><path d="M9 16l5 5 9-10"/>',
        '<ellipse cx="16" cy="7" rx="12" ry="4"/><path d="M4 7v18c0 2 5 4 12 4s12-2 12-4V7M4 16c0 2 5 4 12 4s12-2 12-4"/>',
    ]
    out = text(40, 48, "BUILD ONCE" if en else "建一次", 15, AMBER, 800, 'letter-spacing="2"')
    out += text(
        40, 262, "ASK MANY TIMES" if en else "问很多次", 15, BLUE, 800, 'letter-spacing="2"'
    )
    for i, (title, lines) in enumerate(STEPS[lang]):
        x = 40 + i * 230
        out += f'<rect class="n{i}" x="{x}" y="66" width="200" height="150" rx="14" fill="#101b2f" stroke="{EDGE}" stroke-width="2"/>'
        out += f'<g transform="translate({x + 18} 84)" fill="none" stroke="{AMBER}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round">{icons[i]}</g>'
        out += text(x + 62, 109, title, 24, INK, 800) + "".join(
            text(x + 18, 156 + k * 25, s, 17, SOFT) for k, s in enumerate(lines)
        )
        if i < 4:
            out += f'<path class="w" d="M{x + 202} 141h26" stroke="{AMBER}" stroke-width="3"/>'
    ask = [("overview", "a whole task", "整个任务"), ("search", "one question", "一个问题"), ("get_node", "all about one thing", "一个对象的全部"), ("read", "files, folders, SQL", "文件、文件夹、SQL")]  # fmt: skip
    out += f'<path class="w" d="M1060 218v44H222" fill="none" stroke="{BLUE}" stroke-width="3"/>'
    out += rect(214, 240, 760, 44, BG)
    for i, (tool, a, b) in enumerate(ask):
        x = 270 + i * 194
        out += rect(x - 16, 236, 186, 62, "#14284a", 12, f'stroke="{BLUE}" stroke-width="1.5"')
        out += text(x, 262, tool, 18, INK, 800) + text(x, 285, a if en else b, 14.5, SOFT)
    return card(1200, 326, out, css)


# ------------------------------------------------------------------ results

#: Label, value without, with, shown as, change, 95% interval in words, includes zero
RESULTS = [
    (("Time per task", "每题用时"), 1053, 865, ("1,053 s", "865 s"), ("1,053 秒", "865 秒"), "−17.8%", "−25.7 … −9.6", False),
    (("Tokens per task", "每题 token"), 3.12, 2.76, ("3.12 M", "2.76 M"), ("312 万", "276 万"), "−11.5%", "−21.6 … −0.6", False),
    (("Pass rate", "通过率"), 56.0, 59.8, ("56.0%", "59.8%"), ("56.0%", "59.8%"), "+3.8", "−0.3 … +7.8", True),
]  # fmt: skip


def results(en: bool) -> str:
    """Three measures with their own units, so three small charts."""
    css = ".b{transform-box:fill-box;transform-origin:left;animation:b 1.1s cubic-bezier(.16,1,.3,1) both}@keyframes b{from{transform:scaleX(0)}}"
    names = ("Files only", "Files + map") if en else ("只有文件", "文件 + 图谱")
    out = rect(40, 27, 14, 14, GREY, 3) + text(62, 40, names[0], 16, SOFT, 600)
    out += rect(190, 27, 14, 14, BLUE, 3) + text(212, 40, names[1], 16, SOFT, 600)
    out += text(
        1160,
        40,
        "79 tasks × 2 runs per group" if en else "79 题，每组各跑 2 遍",
        16,
        SOFT,
        400,
        'text-anchor="end"',
    )
    for i, (label, a, b, shown_en, shown_zh, change, interval, zero) in enumerate(RESULTS):
        x, full = 40 + i * 384, max(a, b) if i < 2 else 100
        out += rect(x, 60, 352, 254, "#101b2f", 14, f'stroke="{EDGE}"') + text(
            x + 24, 96, label[0 if en else 1], 18, SOFT, 600
        )
        unit = (
            f' <tspan font-size="20" font-weight="600" letter-spacing="0" fill="{SOFT}">{"points" if en else "个百分点"}</tspan></text>'
            if zero
            else "</text>"
        )
        out += text(x + 22, 158, change, 56, INK, 900, 'letter-spacing="-2"').replace(
            "</text>", unit
        )
        note = f"95% interval {interval}" if en else f"95% 区间 {interval.replace(' … ', ' 到 ')}"
        out += text(x + 24, 188, note, 15, SOFT)
        if zero:
            out += text(
                x + 24,
                210,
                "includes zero: may be chance" if en else "包含 0，可能只是波动",
                15,
                AMBER,
                600,
            )
        for k, value in enumerate((a, b)):
            y, long = 228 + k * 36, round(216 * value / full, 1)
            out += f'<path class="b" style="animation-delay:{0.15 * i + 0.1 * k:.2f}s" d="M{x + 24} {y}h{long - 4}a4 4 0 0 1 4 4v14a4 4 0 0 1-4 4h-{long - 4}z" fill="{BLUE if k else GREY}"/>'
            out += text(x + 34 + long, y + 17, (shown_en if en else shown_zh)[k], 17, INK, 700)
    return card(1200, 338, out, css)


def per_task() -> list[float]:
    """Minutes saved (negative) or lost with the map, for every task, sorted."""
    rows = json.loads((HERE.parents[1] / "bench/results/n2.json").read_text(encoding="utf-8"))["R"]
    seconds = defaultdict(list)
    for row in rows:
        seconds[row["t"], row["c"] == "none"].append(row["sec"])
    tasks = {t for t, _ in seconds}
    return sorted(
        (statistics.mean(seconds[t, False]) - statistics.mean(seconds[t, True])) / 60 for t in tasks
    )


def tasks(en: bool) -> str:
    """One column per task, so that readers see the spread behind the average."""
    values = per_task()
    css = ".u{transform-box:fill-box;transform-origin:bottom;animation:c .7s cubic-bezier(.16,1,.3,1) both}.d{transform-box:fill-box;transform-origin:top;animation:c .7s cubic-bezier(.16,1,.3,1) both}@keyframes c{from{transform:scaleY(0)}}"
    left, step, zero, scale = 92, 13.5, 210, 5.4
    faster, slower = sum(v < 0 for v in values), sum(v > 0 for v in values)
    out = text(
        40, 46, "Every task, not only the average" if en else "不只看平均：逐题的差别", 22, INK, 800
    )
    out += text(
        40,
        72,
        "Change in time per task with the map, in minutes. Mean of 2 runs, sorted."
        if en
        else "加上图谱后每题用时的变化，单位分钟。取 2 遍的平均，从小到大排列。",
        16,
        SOFT,
    )
    for tick in (-20, -10, 0, 10, 20):
        y = zero - tick * scale
        out += f'<path d="M{left - 8} {y}H{left + step * len(values)}" stroke="{SOFT if not tick else EDGE}" stroke-width="1"/>'
        out += text(
            left - 16,
            y + 5,
            f"{tick:+d}".replace("-", "−") if tick else "0",
            14,
            SOFT,
            400,
            'text-anchor="end"',
        )
    for i, v in enumerate(values):
        x, high = round(left + i * step + 1.5, 1), round(max(1.5, abs(v) * scale), 1)
        r = min(3, high / 2)
        shape = (
            f"M{x} {zero}v{high - r}a{r} {r} 0 0 0 {r} {r}h{10.5 - 2 * r}a{r} {r} 0 0 0 {r}-{r}v-{high - r}z" if v < 0
            else f"M{x} {zero}v-{high - r}a{r} {r} 0 0 1 {r}-{r}h{10.5 - 2 * r}a{r} {r} 0 0 1 {r} {r}v{high - r}z"
        )  # fmt: skip
        out += f'<path class="{"d" if v < 0 else "u"}" style="animation-delay:{i * 0.012:.3f}s" d="{shape}" fill="{BLUE if v < 0 else ORANGE}"/>'
    out += rect(left + 440, 268, 14, 14, BLUE, 3) + text(
        left + 462, 281, f"faster on {faster} tasks" if en else f"{faster} 题更快", 18, INK, 700
    )
    out += rect(left + 440, 136, 14, 14, ORANGE, 3) + text(
        left + 462, 149, f"slower on {slower} tasks" if en else f"{slower} 题更慢", 18, INK, 700
    )
    return card(1200, 348, out, css)


# ------------------------------------------------------------------ the terminal

SESSION = {
    "en": [
        ("$ ", 'deepontology search "emergency purchase paperwork deadline"', INK, 0),
        ("", "Most relevant statements:", SOFT, 1),
        ("- ", "Rule: the deadline for emergency purchase paperwork is cut from 5 to", INK, 2),
        ("  ", "3 working days. | Condition: from 1 July 2025", INK, 2),
        ("    ", "source: Operations meeting, 18 June 2025", BLUE, 2),
        ("- ", "Caution: the change goes into the policy at its next revision;", INK, 3),
        ("  ", "the policy does not contain it yet.", INK, 3),
        ("    ", "source: Operations meeting, 18 June 2025", BLUE, 3),
        ("1. ", "Emergency purchase", AMBER, 4),
        ("   - ", "Rule: goods for a stopped line or a safety incident may be bought", INK, 4),
        ("     ", "first; file the request and approvals within 5 working days.", INK, 4),
        ("    ", "source: Purchasing Policy, 2025 edition", BLUE, 4),
    ],
    "zh": [
        ("$ ", 'deepontology search "紧急采购 补单 期限"', INK, 0),
        ("", "最相关的条目：", SOFT, 1),
        ("- ", "规则：紧急采购补单期限由 5 个工作日缩短为 3 个工作日。", INK, 2),
        ("  ", "｜条件：从 2025 年 7 月 1 日起", INK, 2),
        ("    ", "来源 2025-06-18_运营例会纪要.md", BLUE, 2),
        ("- ", "注意：补单期限缩短为 3 个工作日的调整在制度下次修订时写入，", INK, 3),
        ("  ", "目前尚未写入制度。", INK, 3),
        ("    ", "来源 2025-06-18_运营例会纪要.md", BLUE, 3),
        ("1. ", "紧急采购", AMBER, 4),
        ("   - ", "规则：产线停工或安全事故所需物资可以先采购后补单，", INK, 4),
        ("     ", "应在 5 个工作日内补齐请购单和审批。", INK, 4),
        ("    ", "来源 《采购管理办法（2025 版）》", BLUE, 4),
    ],
}


def terminal(lang: str) -> str:
    lines = SESSION[lang]
    css = (
        "".join(f".g{i}{{animation:g .35s {0.4 + i * 0.55:.2f}s both}}" for i in range(1, 5))
        + "@keyframes g{from{opacity:0;transform:translateY(6px)}}.c{animation:c 1.1s steps(2) infinite}@keyframes c{50%{opacity:0}}"
    )
    out = "".join(
        f'<circle cx="{30 + i * 24}" cy="28" r="7" fill="{c}"/>'
        for i, c in enumerate((HOT, AMBER, "#38b764"))
    )
    out += f'<path d="M1 54H1199" stroke="{EDGE}"/>' + text(
        600,
        34,
        "bundled demo, 25 files, translated from Chinese"
        if lang == "en"
        else "自带示例，25 份文件",
        15,
        SOFT,
        500,
        'text-anchor="middle"',
    )
    for i, (lead, words, color, group) in enumerate(lines):
        y = 94 + i * 31
        more = (
            f'xml:space="preserve" class="g{group}" style="font-family:{MONO.replace(chr(39), "")}"'
        )
        x = 34 + len(lead) * 11.4
        if lead.strip():
            out += text(34, y, lead, 19, AMBER, 700, more)
        if color == BLUE:
            out += f'<rect class="g{group}" x="{x - 2}" y="{y - 13}" width="3" height="16" fill="{BLUE}"/>'
            x += 12
        out += text(
            round(x, 1),
            y,
            words,
            19,
            SOFT if color == BLUE else color,
            700 if color == AMBER or not i else 400,
            more,
        )
    out += f'<rect class="c" x="34" y="{94 + len(lines) * 31 - 17}" width="11" height="22" fill="{AMBER}"/>'
    return card(1200, 94 + len(lines) * 31 + 26, out, css)


def main() -> None:
    def save(name: str, picture: str) -> None:
        (HERE / name).write_text(picture, encoding="utf-8")

    save("logo.svg", logo(LIGHT))
    save("logo-dark.svg", logo(NIGHT))
    save("icon.svg", svg(32, 32, mark(LIGHT)))
    play, spark = '<path d="M2 1 19 10 2 19z"/>', '<path d="M11 0 3 12h6L7 20 17 8h-6z"/>'
    for lang in ("en", "zh"):
        en = lang == "en"
        save(
            f"button-film-{lang}.svg",
            button("Watch the film" if en else "看宣传片", 236 if en else 176, AMBER, DARK, play),
        )
        save(
            f"button-start-{lang}.svg",
            button("Quick start" if en else "快速开始", 200 if en else 176, BG, INK, spark),
        )
        for name, draw in (
            ("conflict", feature_conflict), ("quote", feature_quote), ("sql", feature_sql),
            ("versions", feature_versions), ("rules", feature_rules), ("file", feature_file),
            ("results", results), ("tasks", tasks),
        ):  # fmt: skip
            save(f"{name}-{lang}.svg", draw(en))
        save(f"how-{lang}.svg", how(lang))
        save(f"terminal-{lang}.svg", terminal(lang))


if __name__ == "__main__":
    main()
