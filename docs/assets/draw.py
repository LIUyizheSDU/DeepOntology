"""Draw the pictures of the README: python docs/assets/draw.py

Every picture exists for light and dark pages; pictures with words also in Chinese.
The benchmark numbers come from bench/results/n2.json (see bench/stats.py).
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent
FONT = "system-ui,-apple-system,'Segoe UI','PingFang SC','Noto Sans CJK SC','Microsoft YaHei',sans-serif"
LIGHT = {
    "ink": "#17202b", "soft": "#5a6673", "line": "#c9d1d6", "card": "#ffffff", "page": "#f6f8f6",
    "blue": "#1d4e7a", "ochre": "#b7791f", "none": "#a7b0b8", "on": "#ffffff",
}  # fmt: skip
DARK = {
    "ink": "#e2e8ef", "soft": "#a0acb8", "line": "#36424f", "card": "#141e2a", "page": "#0f1721",
    "blue": "#6fa3d8", "ochre": "#e2b35a", "none": "#5d6a77", "on": "#0f1721",
}  # fmt: skip

#: Label, unit, without, with, change, 95% interval, whether the interval excludes zero.
RESULTS = [
    (("Pass rate", "通过率"), "%", 56.0, 59.8, "+3.8 pt", "−0.3 … +7.8", False),
    (("Tokens per task (M)", "每题 token（百万）"), "", 3.12, 2.76, "−11.5%", "−21.6 … −0.6", True),
    (("Time per task (s)", "每题用时（秒）"), "", 1053, 865, "−17.8%", "−25.7 … −9.6", True),
]


def svg(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="{FONT}">{body}</svg>\n'
    )


def text(x: float, y: float, value: str, size: float, fill: str, more: str = "") -> str:
    value = value.replace("&", "&amp;").replace("<", "&lt;")
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" {more}>{value}</text>'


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
        + text(112, 62, "DeepOntology", 46, c["ink"], 'font-weight="700" letter-spacing="-1"'),
    )  # fmt: skip


def box(
    x: int, y: int, w: int, h: int, title: str, lines: list[str], c: dict[str, str], edge: str
) -> str:
    out = (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{c["card"]}" '
        f'stroke="{c["line"]}"/><path d="M{x + 16} {y}h36" stroke="{edge}" stroke-width="3"/>'
        + text(x + 16, y + 30, title, 16, c["ink"], 'font-weight="700"')
    )
    for i, line in enumerate(lines):
        out += text(x + 16, y + 54 + i * 20, line, 13, c["soft"])
    return out


def arrow(x: int, y: int, length: int, c: dict[str, str]) -> str:
    """An arrow whose dashes flow, unless the reader has asked for less motion."""
    return (
        f'<path class="flow" d="M{x} {y}h{length - 7}" stroke="{c["soft"]}" stroke-width="1.8" stroke-dasharray="4 3"/>'
        f'<path d="M{x + length} {y}l-9-5v10z" fill="{c["soft"]}"/>'
    )


FLOW = {
    "en": [
        ("Your files", ["Word, Excel, PDF, PPT,", "CSV, Markdown, scans", "", "Never modified"]),
        ("Build", ["Parse and group versions", "Extract rules, definitions,", "metrics, tables", "Check quotes, find conflicts"]),
        ("One SQLite file", ["Nodes and relations", "Rules with exact quotes", "Full-text + vector index", "Incremental updates"]),
        ("Your agent", ["MCP server: 4 tools", "Command line with --json", "Skill for Claude Code", "Browser view for you"]),
    ],
    "zh": [
        ("你的文件", ["Word、Excel、PDF、PPT、", "CSV、Markdown、扫描件", "", "原文件不会被修改"]),
        ("建图", ["解析文件，识别新旧版本", "抽取规定、定义、口径、表格", "逐条核对原文引句", "找出互相矛盾的说法"]),
        ("一个 SQLite 文件", ["节点和关系", "每条规定都带原文引句", "全文索引和向量索引", "更新时只处理变化的文件"]),
        ("你的 agent", ["MCP 服务：4 个工具", "命令行，支持 --json", "Claude Code 技能", "给人看的网页界面"]),
    ],
}  # fmt: skip


def flow(c: dict[str, str], lang: str) -> str:
    w, gap = 218, 24
    body = (
        "<style>.flow{animation:flow .9s linear infinite}@keyframes flow{to{stroke-dashoffset:-14}}"
        "@media (prefers-reduced-motion:reduce){.flow{animation:none}}</style>"
    )
    edges = [c["ochre"], c["soft"], c["blue"], c["blue"]]
    for i, (title, lines) in enumerate(FLOW[lang]):
        x = 2 + i * (w + gap)
        body += box(x, 6, w, 144, title, lines, c, edges[i])
        if i:
            body += arrow(x - gap + 2, 78, gap - 4, c)
    return svg(950, 156, body)


def results(c: dict[str, str], lang: str) -> str:
    """Three small charts, because the measures have different units."""
    en = lang == "en"
    names = ("Files only", "Files + map") if en else ("只有文件", "文件 + 图谱")
    ci = "95% interval" if en else "95% 区间"
    w, body = 306, ""
    for i, (label, unit, a, b, change, interval, solid) in enumerate(RESULTS):
        x = 2 + i * (w + 16)
        full = max(a, b) if i else 100
        body += (
            f'<rect x="{x}" y="2" width="{w}" height="196" rx="10" fill="{c["card"]}" stroke="{c["line"]}"/>'
            + text(x + 18, 32, label[0 if en else 1], 14, c["soft"])
            + text(
                x + 18,
                66,
                change if en else change.replace(" pt", " 个百分点"),
                27,
                c["ink"],
                'font-weight="700"',
            )
        )
        note = "" if solid else (" · includes 0" if en else " · 包含 0")
        body += text(x + 18, 88, f"{ci} {interval}{note}", 12, c["soft"])
        for k, name in enumerate(names):
            value = b if k else a
            y = 112 + k * 40
            length = round((w - 100) * value / full, 1)
            shown = f"{value:,.0f}" if value > 100 else f"{value:.1f}" if unit else f"{value:.2f}"
            body += (
                text(x + 18, y, name, 12, c["soft"])
                + f'<path d="M{x + 18} {y + 7}h{length - 4}a4 4 0 0 1 4 4v6a4 4 0 0 1-4 4h-{length - 4}z" '
                f'fill="{c["blue"] if k else c["none"]}"/>'
                + text(x + 26 + length, y + 19, shown + unit, 13, c["ink"], 'font-weight="600"')
            )
    return svg(954, 200, body)


def main() -> None:
    for tail, c in (("", LIGHT), ("-dark", DARK)):
        (HERE / f"logo{tail}.svg").write_text(logo(c), encoding="utf-8")
        for lang in ("en", "zh"):
            (HERE / f"how-{lang}{tail}.svg").write_text(flow(c, lang), encoding="utf-8")
            (HERE / f"results-{lang}{tail}.svg").write_text(results(c, lang), encoding="utf-8")
    (HERE / "icon.svg").write_text(svg(32, 32, mark(LIGHT)), encoding="utf-8")


if __name__ == "__main__":
    main()
