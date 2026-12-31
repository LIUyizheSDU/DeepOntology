"""Optional semantic search: local embedding models and a sqlite-vec index.

Install with ``uv sync --extra vector``. Without the extra, or without a built
index, search runs on names and full text only and reports that semantic
search is off.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from .i18n import pick, t
from .store import KNOWLEDGE, Map, units
from .text import cache_dir


@dataclass(frozen=True)
class ModelSpec:
    """Describe an ONNX embedding model stored as a flat local directory."""

    key: str
    repo: str
    dim: int
    query_prefix: str
    files: tuple[str, ...]
    model_file: str
    mirrors: tuple[str, ...]
    native: str = ""
    pooling: str = "cls"
    note: str = ""

    @property
    def additional_files(self) -> list[str]:
        """Return ONNX external-data files that sit next to the model file."""
        return [f for f in self.files if f.startswith(("model.onnx_", "Constant_"))]


_TOKENIZER = ("config.json", "special_tokens_map.json", "tokenizer_config.json", "tokenizer.json")

MODELS: dict[str, ModelSpec] = {
    "bge-small-zh": ModelSpec(
        key="bge-small-zh",
        repo="BAAI/bge-small-zh-v1.5",
        dim=512,
        query_prefix="为这个句子生成表示以用于检索相关文章：",
        files=(*_TOKENIZER, "model_optimized.onnx"),
        model_file="model_optimized.onnx",
        mirrors=("https://huggingface.co/Qdrant/bge-small-zh-v1.5/resolve/main/{file}",),
        native="BAAI/bge-small-zh-v1.5",
        note="中文图谱默认使用。约 0.1 GB，CPU 即可",
    ),
    "bge-small-en": ModelSpec(
        key="bge-small-en",
        repo="BAAI/bge-small-en-v1.5",
        dim=384,
        query_prefix="Represent this sentence for searching relevant passages: ",
        files=(*_TOKENIZER, "model_optimized.onnx"),
        model_file="model_optimized.onnx",
        mirrors=("https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/resolve/main/{file}",),
        native="BAAI/bge-small-en-v1.5",
        note="英文图谱默认使用。约 0.1 GB，CPU 即可",
    ),
    "bge-m3": ModelSpec(
        key="bge-m3",
        repo="BAAI/bge-m3",
        dim=1024,
        query_prefix="",
        files=(*_TOKENIZER, "Constant_7_attr__value", "model.onnx", "model.onnx_data"),
        model_file="model.onnx",
        mirrors=(
            "https://www.modelscope.cn/models/BAAI/bge-m3/resolve/master/onnx/{file}",
            "https://huggingface.co/BAAI/bge-m3/resolve/main/onnx/{file}",
        ),
        note="效果更好。约 2.3 GB，中英文及多语言",
    ),
}
#: Embedded questions kept in memory; one call asks the index several times.
QUERY_CACHE = 64
#: Per index, retain at most 128 small ranked lists. Large ad hoc requests bypass it.
RESULT_CACHE = 128
MAX_CACHED_K = 64
#: One short question gains nothing from more, and in a container more would block each other.
QUERY_THREADS = 2


def default_model() -> str:
    """Return the small model for the language of the workspace."""
    return pick("bge-small-zh", "bge-small-en")


class EmbeddingUnavailable(RuntimeError):
    """Raised when the vector extra or a model is not available."""


class Embedder(Protocol):
    """Turn texts into unit-length vectors."""

    key: str
    dim: int

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed documents."""
        ...

    def query(self, text: str) -> list[float]:
        """Embed one search query."""
        ...


def model_dir(key: str | None = None) -> Path:
    """Return the model cache directory, or the directory of one model."""
    path = cache_dir() / "models"
    if key:
        path = path / key
    path.mkdir(parents=True, exist_ok=True)
    return path


def missing_files(key: str) -> list[str]:
    """Return the files of a model that are not yet in its directory."""
    spec = MODELS[key]
    folder = cache_dir() / "models" / key
    return [f for f in spec.files if not (folder / f).is_file()]


def download_model(key: str, mirror: str | None = None) -> Path:
    """Download a model's files, resuming partial files and trying each mirror.

    Requests honour the usual ``https_proxy`` environment variables. Pass
    *mirror* as a URL template with ``{file}`` to override the built-in list.
    """
    import urllib.error
    import urllib.request

    if key not in MODELS:
        raise EmbeddingUnavailable(f"unknown model {key}; choose from {', '.join(MODELS)}")
    spec = MODELS[key]
    folder = model_dir(key)
    for name in spec.files:
        target = folder / name
        if target.is_file():
            continue
        part = folder / (name + ".part")
        errors = []
        for template in (mirror,) if mirror else spec.mirrors:
            offset = part.stat().st_size if part.exists() else 0
            request = urllib.request.Request(template.format(file=name))
            if offset:
                request.add_header("Range", f"bytes={offset}-")
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    mode = "ab" if offset and response.status == 206 else "wb"
                    with part.open(mode) as stream:
                        while block := response.read(1 << 20):
                            stream.write(block)
                part.replace(target)
                break
            except (urllib.error.URLError, OSError) as error:
                errors.append(f"{template}: {error}")
        else:
            raise EmbeddingUnavailable(f"cannot download {name}: {'; '.join(errors)}")
    return folder


class FastEmbedder:
    """Run a model from :data:`MODELS` with fastembed on the CPU."""

    def __init__(self, key: str, *, threads: int | None = None) -> None:
        if key not in MODELS:
            raise EmbeddingUnavailable(f"unknown model {key}; choose from {', '.join(MODELS)}")
        missing = missing_files(key)
        if missing:
            raise EmbeddingUnavailable(
                f"model {key} is not downloaded (missing {', '.join(missing)}); "
                f"run: deepontology models --download {key}"
            )
        self.spec = MODELS[key]
        self.key = key
        self.dim = self.spec.dim
        try:
            from fastembed import TextEmbedding
            from fastembed.common.model_description import ModelSource, PoolingType
        except ImportError as error:
            raise EmbeddingUnavailable(
                "install the vector extra: uv sync --extra vector"
            ) from error
        name = self.spec.native or self.spec.repo
        if not self.spec.native:
            pooling = PoolingType.CLS if self.spec.pooling == "cls" else PoolingType.MEAN
            try:
                TextEmbedding.add_custom_model(
                    model=self.spec.repo,
                    pooling=pooling,
                    normalization=True,
                    sources=ModelSource(hf=self.spec.repo),
                    dim=self.spec.dim,
                    model_file=self.spec.model_file,
                    additional_files=self.spec.additional_files,
                )
            except ValueError:
                pass
        try:
            self._model: Any = TextEmbedding(
                name, threads=threads, specific_model_path=str(model_dir(key))
            )
        except Exception as error:
            raise EmbeddingUnavailable(f"cannot load {name}: {error}") from error

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed documents in batches."""
        return [[float(x) for x in v] for v in self._model.embed(list(texts), batch_size=32)]

    def query(self, text: str) -> list[float]:
        """Embed a query with the model's retrieval instruction."""
        return self.query_batch([text])[0]

    def query_batch(self, texts: Sequence[str]) -> list[list[float]]:
        """Use the same retrieval instruction for every part of a task."""
        return self.passages([self.spec.query_prefix + text for text in texts])


def _connect_vec(db: sqlite3.Connection) -> None:
    try:
        import sqlite_vec
    except ImportError as error:
        raise EmbeddingUnavailable("install the vector extra: uv sync --extra vector") from error
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)


def _blob(vector: Sequence[float]) -> bytes:
    import struct

    return struct.pack(f"{len(vector)}f", *vector)


def build_vectors(map_path: Path, embedder: Embedder, cache: Path | None = None) -> int:
    """Embed every searchable unit of a compiled map and store a vec0 index.

    Embeddings are cached by model and text hash in *cache* (default: the
    user cache), so recompiling a map only embeds changed cards.
    """
    reader = Map(map_path)
    try:
        texts = {sid: reader.segment_text(sid).text for sid in reader.segments}
        rows = units(reader.graph, texts)
    finally:
        reader.close()
    cards = [u.card() for u in rows]
    hashes = [hashlib.sha256(c.encode()).hexdigest() for c in cards]

    store = sqlite3.connect(cache or cache_dir() / "embeddings.sqlite")
    try:
        store.execute(
            "CREATE TABLE IF NOT EXISTS emb(model TEXT, hash TEXT, vec BLOB, "
            "PRIMARY KEY(model, hash))"
        )
        known = {
            h: v
            for h, v in store.execute("SELECT hash, vec FROM emb WHERE model = ?", (embedder.key,))
        }
        missing = {h for h in hashes if h not in known}
        if missing:
            todo = {h: c for h, c in zip(hashes, cards, strict=True) if h in missing}
            order = list(todo)
            for start in range(0, len(order), 256):
                chunk = order[start : start + 256]
                vectors = embedder.passages([todo[h] for h in chunk])
                for h, vec in zip(chunk, vectors, strict=True):
                    known[h] = _blob(vec)
                    store.execute(
                        "INSERT OR REPLACE INTO emb VALUES (?,?,?)", (embedder.key, h, known[h])
                    )
                store.commit()
    finally:
        store.close()

    db = sqlite3.connect(map_path)
    try:
        _connect_vec(db)
        db.executescript("DROP TABLE IF EXISTS vec; DROP TABLE IF EXISTS vec_units;")
        db.execute(
            "CREATE TABLE vec_units(rowid INTEGER PRIMARY KEY, unit TEXT, target TEXT, "
            "field TEXT, detail TEXT)"
        )
        db.execute(
            f"CREATE VIRTUAL TABLE vec USING vec0(embedding float[{embedder.dim}] "
            "distance_metric=cosine)"
        )
        for rowid, (u, h) in enumerate(zip(rows, hashes, strict=True), start=1):
            db.execute(
                "INSERT INTO vec_units VALUES (?,?,?,?,?)",
                (rowid, u.unit, u.target, u.field, u.detail),
            )
            db.execute("INSERT INTO vec(rowid, embedding) VALUES (?, ?)", (rowid, known[h]))
        meta = {
            "vector_model": embedder.key,
            "vector_dim": str(embedder.dim),
            "vector_count": str(len(rows)),
        }
        db.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)", meta.items())
        db.commit()
    finally:
        db.close()
    return len(rows)


VectorHit = tuple[str, str, str, str, float]


def _nearest(
    db: sqlite3.Connection, embedding: bytes, k: int, fields: tuple[str, ...], _version: int
) -> tuple[VectorHit, ...]:
    """Read immutable candidates. The database revision is part of the cache key."""
    marks = ",".join("?" * len(fields))
    rows = db.execute(
        "SELECT u.unit, u.target, u.field, u.detail, v.distance FROM vec v "
        "JOIN vec_units u ON u.rowid = v.rowid "
        "WHERE v.embedding MATCH ? AND k = ? "
        f"AND v.rowid IN (SELECT rowid FROM vec_units WHERE field IN ({marks})) "
        "ORDER BY v.distance",
        (embedding, k, *fields),
    )
    return tuple((r[0], r[1], r[2], r[3], float(r[4])) for r in rows)


class VectorIndex:
    """Query the vec0 index of a map, loading the embedder on first use."""

    def __init__(self, m: Map, embedder: Embedder | None = None) -> None:
        self.map = m
        self.model = m.meta.get("vector_model", "")
        self._embedder = embedder
        self._queries: dict[str, bytes] = {}
        self._cached_nearest = lru_cache(maxsize=RESULT_CACHE)(_nearest)
        self.status = "off"
        self.reason = t("地图没有向量索引")
        if not self.model:
            return
        if embedder is not None and embedder.key != self.model:
            self.reason = t("索引模型 {0} 与查询模型 {1} 不一致", self.model, embedder.key)
            return
        try:
            _connect_vec(m.db)
        except EmbeddingUnavailable as error:
            self.reason = str(error)
            return
        self.status = "ready"
        self.reason = ""

    def _remember(self, text: str, vector: Sequence[float]) -> None:
        if len(self._queries) >= QUERY_CACHE:
            self._queries.pop(next(iter(self._queries)))
        self._queries[text] = _blob(vector)

    def prefetch(self, parts: Sequence[str]) -> None:
        """Batch similar-length misses after the whole task has loaded the model."""
        if self.status != "ready" or not isinstance(self._embedder, FastEmbedder):
            return
        # Padding every sentence to the longest one can cost more than separate calls.
        groups: dict[int, list[str]] = {}
        for part in dict.fromkeys(parts):
            if part not in self._queries:
                groups.setdefault(len(part) // 16, []).append(part)
        for group in groups.values():
            if len(group) > 1:
                vectors = self._embedder.query_batch(group)
                for text, vector in zip(group, vectors, strict=True):
                    self._remember(text, vector)

    def search(self, query: str, k: int = 30, fields: Sequence[str] = KNOWLEDGE) -> list[VectorHit]:
        """Return (unit, target, field, detail, distance) for the nearest units of some kinds."""
        if self.status != "ready":
            return []
        if self._embedder is None:
            try:
                self._embedder = FastEmbedder(self.model, threads=QUERY_THREADS)
            except EmbeddingUnavailable as error:
                self.status, self.reason = "off", str(error)
                return []
        if query not in self._queries:
            self._remember(query, self._embedder.query(query))
        db = self.map.db
        embedding = self._queries[query]
        if not 0 < k <= MAX_CACHED_K:
            return list(_nearest(db, embedding, k, tuple(fields), 0))
        # A different connection can rebuild the vector tables in place.
        version = db.execute("PRAGMA data_version").fetchone()[0]
        return list(self._cached_nearest(db, embedding, k, tuple(fields), version))


def model_status() -> list[dict[str, Any]]:
    """List known models and whether each is fully downloaded."""
    out = []
    for spec in MODELS.values():
        folder = cache_dir() / "models" / spec.key
        size = (
            sum(p.stat().st_size for p in folder.glob("*") if p.is_file()) if folder.exists() else 0
        )
        out.append(
            {
                "key": spec.key,
                "model": spec.repo,
                "dim": spec.dim,
                "default": spec.key == default_model(),
                "ready": not missing_files(spec.key),
                "size_gb": round(size / 1e9, 2),
                "path": str(folder),
                "note": t(spec.note),
            }
        )
    return out


def describe_models() -> str:
    """Render :func:`model_status` as JSON for the CLI."""
    return json.dumps(model_status(), ensure_ascii=False, indent=2)
