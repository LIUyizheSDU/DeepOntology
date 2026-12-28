"""Draw the still pictures of the README: python docs/assets/draw.py

Light cards, in English and Chinese. The benchmark numbers are read from
bench/results/n2.json, the terminal shows the bundled demo. The film and the animation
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


def mark() -> str:
    """The logo in a 32 x 32 box: the map above, the files below, joined by evidence."""
    dots = "".join(
        f'<circle cx="{x}" cy="{y}" r="1.6"/>' for x, y in ((9.5, 8), (16, 5), (22.5, 8), (16, 11))
    )
    return (
        '<path d="M9.5 8v15M22.5 8v15" stroke="#f0b13c" stroke-width="1.6" stroke-dasharray="2 1.3"/>'
        '<path d="M16 17 30 23.5 16 30 2 23.5z" fill="#f0b13c"/>'
        f'<path d="M16 1.5 30 8 16 14.5 2 8z" fill="{BLUE}"/><g fill="#fff">{dots}</g>'
    )


# "Deep" and "Ontology" set in Outfit (SIL Open Font License) and kept as outlines, so no font is needed.
DEEP = (
    "M15.3 0V-11.5H31.7Q37.9 -11.5 42.6 -14Q47.2 -16.6 49.8 -21.3Q52.3 -26 52.3 -32.5Q52.3 -38.8 49.7 -43.5Q47.1 -4"
    "8.2 42.5 -50.7Q37.9 -53.3 31.7 -53.3H15V-64.7H31.9Q39.1 -64.7 45.3 -62.3Q51.4 -59.9 56 -55.6Q60.5 -51.2 63.1 -"
    "45.3Q65.6 -39.4 65.6 -32.4Q65.6 -25.4 63.1 -19.4Q60.5 -13.5 56 -9.1Q51.5 -4.8 45.4 -2.4Q39.2 0 32.1 0ZM6.5 0V-"
    "64.7H19.4V0ZM95.1 1Q88.1 1 82.6 -2Q77.1 -5 73.9 -10.3Q70.8 -15.6 70.8 -22.2Q70.8 -28.9 73.9 -34.1Q77 -39.4 82."
    "3 -42.4Q87.7 -45.5 94.3 -45.5Q100.7 -45.5 105.7 -42.6Q110.6 -39.7 113.4 -34.7Q116.3 -29.7 116.3 -23.3Q116.3 -2"
    "2.1 116.1 -20.8Q116 -19.5 115.6 -18L78 -17.9V-27L110 -27.1L104.8 -23.3Q104.7 -27.2 103.4 -29.9Q102.2 -32.5 99."
    "9 -33.9Q97.6 -35.3 94.3 -35.3Q90.7 -35.3 88.1 -33.7Q85.5 -32.1 84.1 -29.3Q82.7 -26.4 82.7 -22.4Q82.7 -18.4 84."
    "2 -15.4Q85.7 -12.5 88.5 -10.9Q91.3 -9.3 95 -9.3Q98.4 -9.3 101.1 -10.5Q103.9 -11.6 105.9 -13.9L113.1 -6.7Q109.9"
    " -2.9 105.2 -1Q100.6 1 95.1 1ZM144.6 1Q137.6 1 132.1 -2Q126.6 -5 123.4 -10.3Q120.3 -15.6 120.3 -22.2Q120.3 -28"
    ".9 123.4 -34.1Q126.5 -39.4 131.8 -42.4Q137.2 -45.5 143.8 -45.5Q150.2 -45.5 155.2 -42.6Q160.1 -39.7 162.9 -34.7"
    "Q165.7 -29.7 165.7 -23.3Q165.7 -22.1 165.6 -20.8Q165.5 -19.5 165.1 -18L127.5 -17.9V-27L159.5 -27.1L154.3 -23.3"
    "Q154.2 -27.2 152.9 -29.9Q151.7 -32.5 149.4 -33.9Q147.1 -35.3 143.8 -35.3Q140.2 -35.3 137.6 -33.7Q135 -32.1 133"
    ".6 -29.3Q132.2 -26.4 132.2 -22.4Q132.2 -18.4 133.7 -15.4Q135.2 -12.5 138 -10.9Q140.8 -9.3 144.5 -9.3Q147.9 -9."
    "3 150.6 -10.5Q153.4 -11.6 155.4 -13.9L162.6 -6.7Q159.4 -2.9 154.7 -1Q150.1 1 144.6 1ZM197.6 0.9Q192.8 0.9 189 "
    "-1Q185.1 -2.9 182.8 -6.3Q180.5 -9.6 180.3 -13.9V-30.3Q180.5 -34.6 182.8 -38Q185.2 -41.4 189 -43.4Q192.9 -45.4 "
    "197.6 -45.4Q203.8 -45.4 208.7 -42.4Q213.6 -39.3 216.4 -34.1Q219.2 -28.8 219.2 -22.2Q219.2 -15.6 216.4 -10.4Q21"
    "3.6 -5.2 208.7 -2.1Q203.8 0.9 197.6 0.9ZM172.7 18.7V-44.5H185.2V-32.9L183.1 -22L185 -11.2V18.7ZM195.4 -10.5Q19"
    "8.6 -10.5 201.1 -12Q203.6 -13.5 205 -16.2Q206.4 -18.8 206.4 -22.3Q206.4 -25.7 205 -28.3Q203.6 -31 201.1 -32.5Q"
    "198.7 -34 195.4 -34Q192.2 -34 189.7 -32.5Q187.2 -31 185.8 -28.4Q184.4 -25.7 184.4 -22.2Q184.4 -18.8 185.8 -16."
    "2Q187.1 -13.5 189.7 -12Q192.2 -10.5 195.4 -10.5Z"
)
ONTOLOGY = (
    "M258.2 1Q251.1 1 245 -1.5Q238.8 -4.1 234.2 -8.7Q229.6 -13.3 227 -19.4Q224.5 -25.4 224.5 -32.5Q224.5 -39.5 227 "
    "-45.5Q229.6 -51.6 234.1 -56.1Q238.7 -60.7 244.8 -63.2Q250.9 -65.8 258.1 -65.8Q265.2 -65.8 271.3 -63.2Q277.4 -6"
    "0.7 282 -56.1Q286.6 -51.6 289.1 -45.5Q291.7 -39.4 291.7 -32.4Q291.7 -25.4 289.1 -19.3Q286.6 -13.2 282 -8.6Q277"
    ".5 -4.1 271.4 -1.5Q265.3 1 258.2 1ZM258.1 -10.9Q264.2 -10.9 268.7 -13.6Q273.3 -16.4 275.9 -21.2Q278.5 -26.1 27"
    "8.5 -32.5Q278.5 -37.2 277 -41.1Q275.5 -45 272.8 -47.9Q270.1 -50.8 266.3 -52.3Q262.6 -53.8 258.1 -53.8Q252 -53."
    "8 247.4 -51.1Q242.8 -48.5 240.3 -43.7Q237.7 -38.9 237.7 -32.5Q237.7 -27.7 239.2 -23.7Q240.6 -19.7 243.3 -16.9Q"
    "246 -14 249.8 -12.5Q253.5 -10.9 258.1 -10.9ZM329.6 0V-25.5Q329.6 -29.3 327.2 -31.8Q324.8 -34.2 321 -34.2Q318.5"
    " -34.2 316.5 -33.1Q314.5 -32 313.4 -30Q312.3 -28 312.3 -25.5L307.4 -27.9Q307.4 -33.1 309.7 -37.1Q312 -41 316 -"
    "43.2Q320 -45.4 325.1 -45.4Q330 -45.4 333.9 -43Q337.7 -40.6 339.9 -36.7Q342.1 -32.7 342.1 -28.2V0ZM299.8 0V-44."
    "5H312.3V0ZM357.3 0V-62.9H369.8V0ZM347 -33.6V-44.5H380.1V-33.6ZM406.3 1Q399.5 1 394.1 -2.1Q388.7 -5.2 385.5 -10"
    ".5Q382.4 -15.8 382.4 -22.3Q382.4 -28.9 385.5 -34.1Q388.7 -39.3 394.1 -42.4Q399.5 -45.5 406.3 -45.5Q413.1 -45.5"
    " 418.5 -42.4Q423.9 -39.4 427.1 -34.1Q430.2 -28.9 430.2 -22.3Q430.2 -15.8 427.1 -10.5Q423.9 -5.2 418.5 -2.1Q413"
    ".1 1 406.3 1ZM406.3 -10.6Q409.6 -10.6 412.1 -12.1Q414.7 -13.6 416.1 -16.2Q417.5 -18.9 417.5 -22.3Q417.5 -25.7 "
    "416 -28.3Q414.6 -30.9 412.1 -32.4Q409.6 -33.9 406.3 -33.9Q403 -33.9 400.5 -32.4Q397.9 -30.9 396.5 -28.3Q395.1 "
    "-25.7 395.1 -22.3Q395.1 -18.9 396.5 -16.2Q397.9 -13.6 400.5 -12.1Q403 -10.6 406.3 -10.6ZM437.4 0V-66.6H449.9V0"
    "ZM481 1Q474.3 1 468.8 -2.1Q463.4 -5.2 460.2 -10.5Q457.1 -15.8 457.1 -22.3Q457.1 -28.9 460.2 -34.1Q463.4 -39.3 "
    "468.8 -42.4Q474.2 -45.5 481 -45.5Q487.8 -45.5 493.2 -42.4Q498.6 -39.4 501.8 -34.1Q504.9 -28.9 504.9 -22.3Q504."
    "9 -15.8 501.8 -10.5Q498.6 -5.2 493.2 -2.1Q487.8 1 481 1ZM481 -10.6Q484.3 -10.6 486.8 -12.1Q489.4 -13.6 490.8 -"
    "16.2Q492.2 -18.9 492.2 -22.3Q492.2 -25.7 490.7 -28.3Q489.3 -30.9 486.8 -32.4Q484.3 -33.9 481 -33.9Q477.7 -33.9"
    " 475.2 -32.4Q472.7 -30.9 471.2 -28.3Q469.8 -25.7 469.8 -22.3Q469.8 -18.9 471.2 -16.2Q472.7 -13.6 475.2 -12.1Q4"
    "77.7 -10.6 481 -10.6ZM530.8 19.8Q523.7 19.8 518.2 17.2Q512.8 14.7 509.6 10.1L517.4 2.3Q519.9 5.3 523.1 6.9Q526"
    ".2 8.4 530.7 8.4Q536.2 8.4 539.4 5.6Q542.6 2.8 542.6 -2.1V-13.3L544.7 -23.1L542.7 -32.8V-44.5H555.1V-2.3Q555.1"
    " 4.3 552 9.3Q548.9 14.2 543.4 17Q537.9 19.8 530.8 19.8ZM530.3 -1.2Q524.3 -1.2 519.5 -4.1Q514.7 -7 512 -12.1Q50"
    "9.2 -17.1 509.2 -23.4Q509.2 -29.6 512 -34.6Q514.7 -39.6 519.5 -42.5Q524.3 -45.4 530.3 -45.4Q535.1 -45.4 538.9 "
    "-43.5Q542.7 -41.6 544.9 -38.3Q547.1 -35 547.3 -30.6V-16Q547.1 -11.7 544.9 -8.3Q542.6 -5 538.8 -3.1Q535.1 -1.2 "
    "530.3 -1.2ZM532.7 -12.5Q535.9 -12.5 538.3 -13.9Q540.7 -15.3 542 -17.7Q543.4 -20.2 543.4 -23.3Q543.4 -26.5 542 "
    "-28.9Q540.7 -31.4 538.3 -32.8Q536 -34.2 532.7 -34.2Q529.5 -34.2 527.1 -32.8Q524.6 -31.4 523.3 -28.9Q522 -26.5 "
    "522 -23.3Q522 -20.3 523.3 -17.8Q524.6 -15.3 527.1 -13.9Q529.5 -12.5 532.7 -12.5ZM579.1 0.3 560.5 -44.5H574.1L5"
    "86.2 -10H581.6L594.2 -44.5H607.8L588.1 0.3ZM566.9 18.7 580.5 -10 588.1 0.3 580.1 18.7Z"
)


def logo(deep: str, rest: str) -> str:
    """The mark with the name beside it."""
    return svg(
        748, 116,
        f'<g transform="translate(0 2) scale(3.5)">{mark()}</g><g transform="translate(130 88)">'
        f'<path d="{DEEP}" fill="{deep}"/><path d="{ONTOLOGY}" fill="{rest}"/></g>',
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
    "zh": [("盘点", ["解析每份文件，", "分清新旧版本"]), ("选材", ["挑出值得细读", "的段落"]), ("抽取", ["规定、定义、", "口径和数据列"]), ("核对", ["对照原文核对", "引文和数字"]), ("编译", ["节点、关系、", "检索索引"])],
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

    save("logo.svg", logo(BLUE, INK))
    save("logo-dark.svg", logo("#5b93f5", "#e6edf3"))
    save("icon.svg", svg(32, 32, mark()))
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
