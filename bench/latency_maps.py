"""Make two pairs of maps for latency.py without sending any text to a service."""

import shutil
import sys
from pathlib import Path

from deepontology.demo import FOLDER, MAP, prepare
from deepontology.embed import FastEmbedder, build_vectors
from deepontology.model import EvidenceRef, Graph, Node, Note, Segment, Source
from deepontology.store import compile_graph


def synthetic(folder: Path) -> Path:
    graph = Graph(workspace={"name": "合成办公库"})
    topics = (
        "采购 预算 财务 销售 客服 退货 物流 生产 研发 合同 "
        "仓储 付款 审计 报销 质量 库存 设备 发票 考勤 出差"
    ).split()
    for i in range(1500):
        topic = topics[i % len(topics)]
        name = f"{topic}审批{i:05}"
        path = f"部门{i // 25}/{name}.md"
        text = f"{name}由部门经理在{1 + i % 9}个工作日内审批。变更申请需复核，编号X{i:05}。"
        doc = folder / path
        doc.parent.mkdir(exist_ok=True, parents=True)
        doc.write_text(text, encoding="utf-8")
        graph.sources.append(Source(path=path, summary=f"{topic}审批和变更流程"))
        seg = Segment(id=f"s_{i}", source=path, text=text)
        graph.segments.append(seg)
        note = Note(
            id=f"r_{i}", type="rule", text=text, evidence=[EvidenceRef(segment=seg.id, quote=text)]
        )
        graph.nodes.append(Node(id=f"n_{i}", name=name, notes=[note]))
    db = folder / FOLDER / MAP
    compile_graph(graph, folder, db)
    return db


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=False)
    encoder = FastEmbedder("bge-small-zh", threads=4)
    for name, db in [
        ("demo", prepare(out / "demo") / FOLDER / MAP),
        ("medium", synthetic(out / "medium")),
    ]:
        shutil.copyfile(db, out / f"{name}-off.sqlite")
        copy = out / f"{name}-on.sqlite"
        shutil.copyfile(db, copy)
        print(name, build_vectors(copy, encoder, out / "embeddings.sqlite"), flush=True)


if __name__ == "__main__":
    main()
