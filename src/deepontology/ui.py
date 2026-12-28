"""Browser view of a compiled map: ontology layer above, evidence layer below.

The page gets a light index of nodes, edges and files, and asks for details when
something is opened. An exported page carries the details and works offline.

The map itself is never written. Next to a build state the page can record corrections,
which the next build applies; only pages of this server on this machine may do that.

Benchmark tasks can be shown next to the map. They come from a JSON file:
{"groups": [name, ...], "note": text, "tasks": [task, ...]}, where a task has id, set, level, text,
inputs [{name, path, seen}], outputs, nodes, overview, rubrics [{kind, text}] and
runs [{group, passed, reasons, tokens, seconds, files, steps [[tool, argument]]}].
"""

from __future__ import annotations

import gzip
import json
import secrets
import threading
from collections import Counter
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

from .corrections import CorrectionError, Corrections, Entry
from .i18n import answer_in, t, w, workspace_language
from .model import Edge, EvidenceRef, Node, Note, normalize
from .search import search
from .store import Map
from .text import estimate_tokens, pairs
from .views import (
    CATEGORY_LABELS,
    KIND_LABELS,
    ROLE_LABELS,
    SOURCE_LABELS,
    STATUS_LABELS,
    conflict_rows,
    find_material,
    overview,
    run_search,
)

if TYPE_CHECKING:
    from .embed import VectorIndex

MAX_HITS = 40
#: Share of the shorter text's character pairs that two notes have in common.
LIKE = 0.5
MAX_BODY = 20_000
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _task_line(task: dict[str, Any], groups: int) -> dict[str, Any]:
    """Return what the list of tasks needs; the rest is loaded when a task is opened."""
    runs = [[r for r in task["runs"] if r["group"] == g] for g in range(groups)]
    return {
        **{k: task[k] for k in ("id", "set", "level", "text", "nodes")},
        "files": [x["path"] for x in task["inputs"] if x["path"]],
        "score": [_mean([sum(r["passed"]) / len(r["passed"]) for r in rs]) for rs in runs],
        "tokens": [_mean([r["tokens"] for r in rs]) for rs in runs],
    }


def _links(m: Map) -> list[tuple[str, str, int]]:
    """Return node, file and number of cited places, 0 for files related without a quote."""
    out: list[tuple[str, str, int]] = []
    related: dict[str, list[str]] = {}
    for path, owners in m.file_nodes.items():
        for owner in owners:
            related.setdefault(owner, []).append(path)
    for n in m.graph.nodes:
        count = Counter(m.segments[r.segment].source for r in m.node_evidence(n.id))
        out += [(n.id, path, count[path]) for path in related.get(n.id, [])]
    return out


def index(m: Map) -> dict[str, Any]:
    """Return what the page needs to draw both layers."""
    g = m.graph
    cited = {m.segments[s].source for s in m.segment_owners}
    return {
        "workspace": {"name": g.workspace.name, "summary": g.workspace.summary},
        "compiled": m.meta.get("compiled_at", ""),
        "labels": {
            "kind": KIND_LABELS,
            "status": STATUS_LABELS,
            "role": ROLE_LABELS,
            "source": SOURCE_LABELS,
            "category": CATEGORY_LABELS,
        },
        "domains": [{"id": d.id, "name": d.name, "summary": d.summary} for d in g.domains],
        "nodes": [
            {
                "id": n.id,
                "name": n.name,
                "kind": n.kind,
                "domain": n.domain,
                "core": n.relevance == "core",
                "status": n.status,
                "notes": len(n.notes),
                "aliases": n.aliases,
                "weight": m.importance[n.id],
            }
            for n in g.nodes
        ],
        "edges": [
            {"id": e.id, "s": e.source, "t": e.target, "name": e.name, "status": e.status}
            for e in g.edges
        ],
        "files": [
            {
                "path": s.path,
                "domain": s.domain,
                "role": s.role,
                "parsed": s.parsed,
                "cited": s.path in cited,
                "linked": bool(m.file_nodes.get(s.path)),
            }
            for s in g.sources
        ],
        "links": [list(x) for x in _links(m)],
        "notes": dict(Counter(note.type for _, note in g.notes())),
        "segments": len(g.segments),
        "disputes": conflict_rows(m),
        "lang": g.workspace.language,
        "uncompared": g.uncompared,
    }


def _refs(m: Map, refs: list[EvidenceRef]) -> list[dict[str, str]]:
    return [
        {
            "segment": r.segment,
            "file": m.segments[r.segment].source,
            "title": m.segments[r.segment].title,
            "role": r.role,
            "quote": r.quote,
        }
        for r in refs
    ]


#: People look for what holds first and for remarks later.
_READING = {"rule": 0, "metric": 1, "procedure": 2, "definition": 3, "caveat": 4}
_TRUST = {"disputed": 0, "verified": 1, "proposed": 2}


def _notes(m: Map, notes: list[Note]) -> list[dict[str, Any]]:
    """Return notes by kind, the ones that matter most first.

    A note that says much the same as an earlier one of its kind names it in ``like``.
    """

    def rank(note: Note) -> tuple[int, int, float, int]:
        trust = 0 if note.id in m.disputed else _TRUST[note.status]
        return _READING[note.type], trust, -m.note_weight(note), -len(note.evidence)

    out: list[dict[str, Any]] = []
    leads: list[tuple[Note, set[str]]] = []
    for note in sorted(notes, key=rank):
        said = pairs(note.text)
        like = next(
            (
                lead.id
                for lead, words in leads
                if lead.type == note.type
                and len(said & words) >= LIKE * max(1, min(len(said), len(words)))
            ),
            "",
        )
        if not like or note.id in m.disputed:
            leads.append((note, said))
            like = ""
        out.append(
            {
                **note.model_dump(exclude_defaults=True, exclude={"evidence"}),
                "status": note.status,
                "evidence": _refs(m, note.evidence),
                **({"like": like} if like else {}),
                **(
                    {"disputes": [d.id for d in found]}
                    if (found := m.disputed.get(note.id))
                    else {}
                ),
            }
        )
    return out


def _node(m: Map, n: Node) -> dict[str, Any]:
    keep = {"summary", "description", "aliases", "attributes", "data"}
    return {
        "type": "node",
        "id": n.id,
        **n.model_dump(include=keep, exclude_defaults=True),
        "notes": _notes(m, n.notes),
        "evidence": _refs(m, n.evidence),
        "files": [f.model_dump(exclude_defaults=True) for f in n.files],
    }


def _edge(m: Map, e: Edge) -> dict[str, Any]:
    keep = {"summary", "join", "cardinality", "inverse_name", "category"}
    return {
        "type": "edge",
        "id": e.id,
        **e.model_dump(include=keep, exclude_defaults=True),
        "notes": _notes(m, e.notes),
        "evidence": _refs(m, e.evidence),
    }


def _file(m: Map, path: str) -> dict[str, Any]:
    s = m.sources[path]
    parts = []
    for seg in m.graph.segments:
        if seg.source == path:
            owners = Counter(m.segment_owners.get(seg.id, []))
            parts.append(
                {
                    "id": seg.id,
                    "title": seg.title or " / ".join(seg.heading_path),
                    "locator": seg.locator,
                    "owners": [list(x) for x in owners.most_common()],
                }
            )
    keep = {"summary", "title", "applies", "issue", "copies", "authoritative", "version_group"}
    return {
        "type": "file",
        "id": path,
        **s.model_dump(include=keep, exclude_defaults=True),
        "stale": m.source_stale(path),
        "segments": parts,
    }


def item(m: Map, ident: str) -> dict[str, Any] | None:
    """Return the details of a node, an edge or a file."""
    if ident in m.nodes:
        return _node(m, m.nodes[ident])
    if ident in m.edges:
        return _edge(m, m.edges[ident])
    return _file(m, ident) if ident in m.sources else None


def segment(m: Map, ident: str) -> dict[str, Any] | None:
    """Return the text of one segment with its place in the file."""
    if ident not in m.segments:
        return None
    seg = m.segments[ident]
    found = m.segment_text(ident)
    return {
        "id": ident,
        "file": seg.source,
        "title": seg.title,
        "heading": seg.heading_path,
        "locator": seg.locator,
        "text": found.text,
        "error": found.error,
        "stale": found.stale,
    }


def note_hits(m: Map, query: str) -> list[dict[str, str]]:
    """Return notes that contain every word of the query."""
    words = [normalize(w) for w in query.split()]
    out: list[dict[str, str]] = []
    for owner, note in m.notes.values() if words else ():
        text = normalize(f"{note.text} {note.condition} {note.value}")
        if all(w in text for w in words):
            out.append({"owner": owner, "note": note.id, "text": note.text})
            if len(out) == MAX_HITS:
                break
    return out


#: Longer texts are taken for a whole task.
QUESTION_TOKENS = 40


def ask(m: Map, task: str, vector: VectorIndex | None = None) -> dict[str, Any] | None:
    """Return exactly what an agent gets for a question or a task, and what to highlight."""
    if not task.strip():
        return None
    # An agent asks one question with search and passes a whole task to overview.
    single = "\n" not in task.strip() and estimate_tokens(task) <= QUESTION_TOKENS
    text = (run_search if single else overview)(m, task, vector=vector)
    found = find_material(m, task, vector)
    leads = []
    for ident in search(m, task, vector=vector).leads:
        owner, note = m.notes[ident]
        leads.append({**_notes(m, [note])[0], "owner": owner})
    return {
        "text": text,
        "tool": "search" if single else "overview",
        "leads": leads,
        "tokens": estimate_tokens(text),
        "nodes": found.nodes,
        "files": [p for f in found.files for p in f.paths],
        "folders": [f.path for f in found.folders],
    }


def fixes(m: Map) -> list[dict[str, Any]]:
    """Return the corrections of this map and whether a build has applied them."""
    from .manage import describe, pending

    waiting = pending(m.path.parent)
    said = {
        frozenset(normalize(m.notes[i][1].text) for s in d.sides for i in s): d.id
        for d in m.graph.disputes
    }
    return [
        {
            "kind": e.kind,
            "args": e.args,
            "text": describe(e),
            "pending": e in waiting,
            "dispute": said.get(frozenset(normalize(a) for a in e.args if a), ""),
        }
        for e in Corrections.load(m.path.parent).entries()
    ]


def change(m: Map, action: str, kind: str, args: list[str]) -> list[dict[str, Any]]:
    """Record a correction or take one back; return the new list."""
    from .manage import correct

    folder = m.path.parent
    if action == "undo":
        found = Corrections.load(folder)
        if not found.remove(Entry(kind, tuple(args))):  # type: ignore[arg-type]
            raise CorrectionError(t("这条修正已经不在了"))
        found.save(folder)
    else:
        correct(folder, m, kind, args)
    return fixes(m)


def _script(value: object) -> str:
    # A "<" inside the data could otherwise close the script element.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def examples(m: Map) -> list[str]:
    """Make questions from the most important processes and metrics."""

    def top(kind: str, count: int) -> list[str]:
        found = [n for n in m.graph.nodes if n.kind == kind]
        return [n.name for n in sorted(found, key=lambda n: -m.importance[n.id])[:count]]

    return [w("办理{0}要走哪些步骤，由谁批准", x) for x in top("process", 2)] + [
        w("{0}怎么计算，数据在哪里", x) for x in top("metric", 1)
    ]


def page(
    m: Map,
    *,
    offline: bool = False,
    tasks: dict[str, Any] | None = None,
    key: str = "",
    questions: list[str] | None = None,
    vector: VectorIndex | None = None,
) -> str:
    """Return the page; *offline* puts all details in, *key* allows it to record corrections.

    *questions* are offered on the first page. An offline page holds their answers.
    """
    data = index(m)
    data["key"] = key
    data["examples"] = questions or examples(m)
    if tasks:
        data["groups"] = tasks["groups"]
        data["tasksNote"] = tasks.get("note", "")
        data["tasks"] = [_task_line(t, len(tasks["groups"])) for t in tasks["tasks"]]
    if offline:
        data["items"] = {i: item(m, i) for i in (*m.nodes, *m.edges, *m.sources)}
        data["asks"] = {q: ask(m, q, vector) for q in data["examples"]}
        data["texts"] = {i: segment(m, i) for i in m.segments}
        data["details"] = {t["id"]: t for t in tasks["tasks"]} if tasks else {}
    html = files("deepontology").joinpath("ui.html").read_text(encoding="utf-8")
    return html.replace("/*DATA*/null", _script(data), 1)


def server(
    m: Map,
    host: str = "127.0.0.1",
    port: int = 8790,
    tasks: dict[str, Any] | None = None,
    vector: VectorIndex | None = None,
    questions: list[str] | None = None,
) -> ThreadingHTTPServer:
    """Return a server that is bound but not started."""
    editable = host in LOCAL_HOSTS and (m.path.parent / "state.sqlite").is_file()
    key = secrets.token_urlsafe(24) if editable else ""
    html = page(m, tasks=tasks, key=key, questions=questions).encode()
    details = {t["id"]: t for t in tasks["tasks"]} if tasks else {}
    lock = threading.Lock()
    routes: dict[str, Callable[[str], object]] = {
        "/item": lambda q: item(m, q),
        "/segment": lambda q: segment(m, q),
        "/search": lambda q: note_hits(m, q),
        "/task": details.get,
        "/ask": lambda q: ask(m, q, vector),
        "/fixes": lambda _: fixes(m) if editable else [],
    }

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, kind: str, body: bytes) -> None:
            # The page is often opened through a slow tunnel.
            small = "gzip" in self.headers.get("Accept-Encoding", "")
            body = gzip.compress(body, 6) if small else body
            self.send_response(code)
            if small:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", POLICY)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, value: object) -> None:
            self._send(code, "application/json", json.dumps(value, ensure_ascii=False).encode())

        def _known_host(self) -> bool:
            # Another site must not read the map through a name that points to this machine.
            name = urlsplit(f"//{self.headers.get('Host', '')}").hostname
            if host not in LOCAL_HOSTS or name in LOCAL_HOSTS:
                return True
            self._send(403, "text/plain", b"unknown host")
            return False

        def do_POST(self) -> None:  # noqa: N802
            if not self._known_host():
                return
            answer_in(self.headers.get("X-Lang", workspace_language()))
            # Another site can send requests here, but cannot read the key out of the page.
            given = self.headers.get("X-Key", "")
            if not key or not secrets.compare_digest(given.encode(), key.encode()):
                self._json(403, {"error": t("页面已过期，请刷新")})
                return
            size = self.headers.get("Content-Length", "")
            if self.path not in {"/fix", "/undo"} or not size.isdigit() or int(size) > MAX_BODY:
                self._json(400, {"error": t("请求有误")})
                return
            try:
                body = json.loads(self.rfile.read(int(size)))
                kind, args = str(body["kind"]), [str(x) for x in body["args"]]
                with lock:
                    answer = change(m, self.path[1:], kind, args)
            except CorrectionError as error:
                self._json(400, {"error": str(error)})
            except (ValueError, KeyError, TypeError):
                self._json(400, {"error": t("请求有误")})
            else:
                self._json(200, answer)

        def do_GET(self) -> None:  # noqa: N802
            if not self._known_host():
                return
            url = urlsplit(self.path)
            if url.path == "/":
                self._send(200, "text/html", html)
                return
            answer = None
            if url.path in routes:
                with lock:
                    answer = routes[url.path](parse_qs(url.query).get("q", [""])[0])
            self._json(404 if answer is None else 200, answer)

        def log_message(self, format: str, *args: object) -> None:
            """Keep the terminal quiet."""

    return ThreadingHTTPServer((host, port), Handler)
