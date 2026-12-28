"""The browser view: index, details, export and the local server."""

from __future__ import annotations

import gzip
import json
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator, Mapping
from importlib.resources import files
from pathlib import Path

import pytest

from deepontology import ui
from deepontology.build.state import State
from deepontology.store import Map


@pytest.fixture
def base(m: Map) -> Iterator[str]:
    """Serve the example map on a free port."""
    with ui.server(m, port=0) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
        httpd.shutdown()


def test_index_links_nodes_to_files(m: Map) -> None:
    data = ui.index(m)
    assert len(data["nodes"]) == len(m.nodes) and len(data["files"]) == len(m.sources)
    assert data["links"] and all(n in m.nodes and p in m.sources for n, p, _ in data["links"])
    counts = {(n, p): c for n, p, c in data["links"]}
    assert sum(c for (n, _), c in counts.items() if n == "n_approval") == len(
        m.node_evidence("n_approval")
    )


def test_every_item_and_segment_can_be_opened(m: Map) -> None:
    for ident in (*m.nodes, *m.edges, *m.sources):
        found = ui.item(m, ident)
        assert found is not None and found["id"] == ident
    for ident in m.segments:
        assert ui.segment(m, ident) is not None
    assert ui.item(m, "nothing") is None and ui.segment(m, "nothing") is None


def test_file_lists_who_cites_each_segment(m: Map) -> None:
    seg = m.segments["s_policy_approval"]
    found = ui.item(m, seg.source)
    assert found is not None
    owners = {s["id"]: dict(s["owners"]) for s in found["segments"]}
    assert "n_approval" in owners["s_policy_approval"]


def test_note_search_needs_every_word(m: Map) -> None:
    note = next(note for _, note in m.notes.values())
    assert note.id in {h["note"] for h in ui.note_hits(m, note.text)}
    assert not ui.note_hits(m, f"{note.text} 不存在的词")
    assert not ui.note_hits(m, "  ")


def test_offline_page_cannot_be_broken_by_text(m: Map) -> None:
    m.graph.workspace.name = "</script><b>"
    html = ui.page(m, offline=True)
    assert "</script><b>" not in html
    data = html.split("const DATA=", 1)[1].split(";\n", 1)[0]
    assert set(json.loads(data)["texts"]) == set(m.segments)


def test_tasks_are_listed_and_opened_on_demand(m: Map) -> None:
    seg = m.segments["s_policy_approval"]
    run = {"passed": [True, False], "reasons": ["有", "没有"], "tokens": 10, "seconds": 5}
    task = {
        "id": "7",
        "set": "验证题",
        "level": "简单",
        "text": "</script>谁审批",
        "inputs": [
            {"name": "a", "path": seg.source, "seen": "list"},
            {"name": "b", "path": None, "seen": ""},
        ],
        "outputs": ["x.md"],
        "nodes": ["n_approval"],
        "overview": "清单",
        "rubrics": [{"kind": "结果", "text": "对"}, {"kind": "结果", "text": "全"}],
        "runs": [{**run, "group": 1, "files": 1, "steps": [["search", "审批"]]}],
    }
    tasks = {"groups": ["无图谱", "图谱"], "tasks": [task]}
    html = ui.page(m, tasks=tasks)
    data = json.loads(html.split("const DATA=", 1)[1].split(";\n", 1)[0])
    assert data["tasks"][0]["files"] == [seg.source]
    assert data["tasks"][0]["score"] == [None, 0.5] and "rubrics" not in data["tasks"][0]
    assert "</script>谁审批" not in html
    with ui.server(m, port=0, tasks=tasks) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        with urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/task?q=7") as r:
            assert json.load(r) == task
        httpd.shutdown()
    assert "tasks" not in json.loads(ui.page(m).split("const DATA=", 1)[1].split(";\n", 1)[0])


def test_server_answers_and_refuses(base: str) -> None:
    with urllib.request.urlopen(f"{base}/item?q=n_approval") as r:
        assert json.load(r)["id"] == "n_approval"
        assert "default-src 'none'" in r.headers["Content-Security-Policy"]
    with urllib.request.urlopen(f"{base}/") as r:
        plain = r.read()
        assert b"<canvas" in plain
    packed = urllib.request.Request(f"{base}/", headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(packed) as r:
        assert gzip.decompress(r.read()) == plain
    foreign = urllib.request.Request(f"{base}/", headers={"Host": "evil.example"})
    for target, code in ((f"{base}/item?q=x", 404), (f"{base}/etc", 404), (foreign, 403)):
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(target)
        assert error.value.code == code


def test_asking_shows_what_the_agent_gets(base: str, m: Map) -> None:
    query = urllib.parse.quote("请购单由谁审批")
    with urllib.request.urlopen(f"{base}/ask?q={query}") as answer:
        found = json.load(answer)
    assert found["tool"] == "search" and found["text"].startswith("搜索") and found["tokens"] > 0
    task = "请购单由谁审批？\n把审批权限整理成一张表，写明依据的制度。"
    with urllib.request.urlopen(f"{base}/ask?q={urllib.parse.quote(task)}") as answer:
        whole = json.load(answer)
    assert whole["tool"] == "overview" and "## 相关文件夹" in whole["text"]
    assert set(found["nodes"]) <= set(m.nodes) and set(found["files"]) <= set(m.sources)
    assert ui.ask(m, "  ") is None


def _post(url: str, body: Mapping[str, object], key: str) -> tuple[int, object]:
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"X-Key": key, "Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def test_only_the_page_can_record_corrections(m: Map, base: str) -> None:
    fix = {"kind": "drop", "args": ["n_approval"]}
    assert _post(f"{base}/fix", fix, "")[0] == 403, "no build state, no corrections"
    State(m.path.parent).close()
    with ui.server(m, port=0) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        at = f"http://127.0.0.1:{httpd.server_address[1]}"
        with urllib.request.urlopen(at) as page:
            found = re.search(r'"key":"([\w-]+)"', page.read().decode())
        assert found
        assert _post(f"{at}/fix", fix, "guess")[0] == 403
        assert _post(f"{at}/fix", {"kind": "drop", "args": ["没有"]}, found[1])[0] == 400
        code, listed = _post(f"{at}/fix", fix, found[1])
        assert code == 200 and isinstance(listed, list) and listed[0]["pending"]
        entry = {"kind": "drop", "args": listed[0]["args"]}
        assert _post(f"{at}/undo", entry, found[1]) == (200, [])
        httpd.shutdown()
    with ui.server(m, host="0.0.0.0", port=0) as httpd:
        assert '"key":""' in ui.page(m)


def test_the_script_of_the_page_can_be_parsed(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs node")
    page = files("deepontology").joinpath("ui.html").read_text(encoding="utf-8")
    script = tmp_path / "page.js"
    script.write_text(page.rpartition("<script>")[2].partition("</script>")[0], encoding="utf-8")
    subprocess.run([node, "--check", script], check=True)
