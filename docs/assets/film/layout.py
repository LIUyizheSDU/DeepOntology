"""Lay out the bundled demo map for the film: python docs/assets/film/layout.py

Reads the real demo graph and writes data.js: every file, node, relation and
evidence link that the film shows comes from there. Same input, same output.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

HERE = Path(__file__).parent
GRAPH = HERE.parents[2] / "src/deepontology/example/graph.json"

#: English names for the labels that appear in the film; the demo itself is in Chinese.
ENGLISH = {
    "紧急采购": "Emergency purchase", "请购单": "Purchase request", "供应商": "Supplier",
    "年度预算": "Annual budget", "采购合同": "Contract", "可用库存": "Available stock",
    "安全库存": "Safety stock", "工单": "Support ticket", "预算执行率": "Budget use",
    "差旅报销单": "Travel claim", "质检": "Inspection", "退款": "Refund", "北辰驱动": "Beichen Drive",
    "运营例会": "Operations meeting", "盘点差异": "Stock difference", "付款流水": "Payments",
}  # fmt: skip
FOLDERS = {
    "01_制度": "policies", "02_采购": "purchasing", "03_财务": "finance",
    "04_仓储": "warehouse", "05_客服": "support", "06_会议": "meetings",
}  # fmt: skip


def place_files(paths: list[str]) -> dict[str, tuple[float, float]]:
    """Folders become a 3 x 2 grid of plots; the files of a folder lie in rows of up to four."""
    spots = {}
    for number, folder in enumerate(FOLDERS):
        inside = [p for p in paths if p.startswith(folder + "/")]
        x0, z0 = -0.63 + 0.63 * (number % 3), -0.45 + 0.9 * (number // 3)
        columns = 4 if len(inside) > 6 else 3
        for i, path in enumerate(inside):
            row = i // columns
            spots[path] = (x0 + (i % columns - (columns - 1) / 2) * 0.145, z0 - 0.06 + row * 0.23)
    for path in paths:
        spots.setdefault(path, (0.0, 0.0))
    return spots


def main() -> None:
    graph = json.loads(GRAPH.read_text(encoding="utf-8"))
    paths = [s["path"] for s in graph["sources"]]
    spots = place_files(paths)
    segments = {s["id"]: s["source"] for s in graph["segments"]}
    nodes, index = [], {n["id"]: i for i, n in enumerate(graph["nodes"])}
    for i, node in enumerate(graph["nodes"]):
        sources = {f["path"] for f in node.get("files", [])}
        for item in [node, *node.get("notes", [])]:
            sources |= {segments[e["segment"]] for e in item.get("evidence", [])}
        sources &= set(spots)
        near = [spots[p] for p in sorted(sources)] or [(0.0, 0.0)]
        turn = i * 2.399963
        nodes.append({
            "name": node["name"], "files": sorted(paths.index(p) for p in sources),
            "x": sum(p[0] for p in near) / len(near) + 0.1 * math.cos(turn),
            "z": sum(p[1] for p in near) / len(near) + 0.1 * math.sin(turn),
            "home": [sum(p[k] for p in near) / len(near) * 1.15 for k in (0, 1)],
        })  # fmt: skip
    edges = [(index[e["source"]], index[e["target"]]) for e in graph["edges"]]
    for step in range(500):
        heat = 0.02 * (1 - step / 500)
        push = [[0.0, 0.0] for _ in nodes]
        for a in range(len(nodes)):
            for b in range(a):
                dx, dz = nodes[a]["x"] - nodes[b]["x"], nodes[a]["z"] - nodes[b]["z"]
                gap = max(dx * dx + dz * dz, 1e-4)
                for axis, d in enumerate((dx, dz)):
                    push[a][axis] += d * 0.0035 / gap
                    push[b][axis] -= d * 0.0035 / gap
        for a, b in edges:
            for axis, key in enumerate("xz"):
                d = nodes[b][key] - nodes[a][key]
                push[a][axis] += d * 0.35
                push[b][axis] -= d * 0.35
        for node, (px, pz) in zip(nodes, push, strict=True):
            px += (node["home"][0] - node["x"]) * 0.8
            pz += (node["home"][1] - node["z"]) * 0.8
            size = max(math.hypot(px, pz), 1e-6)
            move = min(size * 0.05, heat) / size
            node["x"] = max(-0.93, min(0.93, node["x"] + px * move))
            node["z"] = max(-0.93, min(0.93, node["z"] + pz * move))
    degree = [sum(i in e for e in edges) for i in range(len(nodes))]
    data = {
        "files": [
            {"path": p, "x": round(spots[p][0], 3), "z": round(spots[p][1], 3)} for p in paths
        ],
        "folders": [
            {"zh": f, "en": e, "x": round(-0.63 + 0.63 * (i % 3), 3), "z": -0.45 + 0.9 * (i // 3)}
            for i, (f, e) in enumerate(FOLDERS.items())
        ],
        "nodes": [
            {
                "x": round(n["x"], 3), "z": round(n["z"], 3), "files": n["files"], "degree": degree[i],
                "zh": n["name"] if n["name"] in ENGLISH else "",
                "en": ENGLISH.get(n["name"], ""),
            }
            for i, n in enumerate(nodes)
        ],
        "edges": edges,
        "statements": 164,  # as counted by `deepontology status` for the demo
    }  # fmt: skip
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (HERE / "data.js").write_text(f"window.MAP = {text};\n", encoding="utf-8")


if __name__ == "__main__":
    main()
