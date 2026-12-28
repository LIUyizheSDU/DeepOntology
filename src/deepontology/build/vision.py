"""P1: read images and scanned pages with the vision model."""

from __future__ import annotations

import io
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..i18n import w
from ..text import clip
from .blocks import Block, Parsed
from .content import features
from .inventory import kind_of
from .llm import NotAsked
from .parsers import office_convert, sniff
from .pipeline import Document
from .schemas import PageBlock, PageText
from .segment import pieces
from .work import Work

MAX_SIDE = 1800
MIN_SIDE = 48
#: Pictures taken from one slide or document.
MAX_PICTURES = 4


@dataclass(frozen=True)
class Page:
    """One page to read; a whole image file is page 0."""

    uid: str
    number: int


def _jpeg(image: Any) -> bytes:
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def _pictures(blobs: Iterator[bytes]) -> list[bytes]:
    from PIL import Image

    found: list[tuple[int, int, bytes]] = []
    for n, blob in enumerate(blobs):
        try:
            with Image.open(io.BytesIO(blob)) as image:
                if min(image.size) >= MIN_SIDE:
                    found.append((image.size[0] * image.size[1], n, _jpeg(image)))
        except (OSError, ValueError):
            continue  # Vector formats such as EMF cannot be decoded.
    largest = sorted(found, reverse=True)[:MAX_PICTURES]
    return [data for _, _, data in sorted(largest, key=lambda f: f[1])]


def _slide_blobs(shapes: Any) -> Iterator[bytes]:
    for shape in shapes:
        if hasattr(shape, "shapes"):
            yield from _slide_blobs(shape.shapes)
            continue
        try:
            yield shape.image.blob
        except (AttributeError, ValueError, KeyError):
            continue


def _kind(path: Path) -> str:
    """Return the format by content: some files carry a wrong extension."""
    suffix = path.suffix.casefold()
    return suffix if kind_of(path.name) == "image" else sniff(path, suffix)


def render(path: Path, number: int) -> list[bytes]:
    """Return the JPEG images that show one page, slide, document or picture."""
    from PIL import Image

    suffix = _kind(path)
    file = path.read_bytes() if suffix in {".pdf", ".pptx", ".docx"} else b""
    if suffix in {".ppt", ".doc"}:
        suffix += "x"
        file = office_convert(path, suffix[1:], suffix[:-1])
    if suffix == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(file)
        try:
            page = pdf[number - 1]
            scale = min(3.0, MAX_SIDE / max(page.get_size()))
            return [_jpeg(page.render(scale=scale).to_pil())]
        finally:
            pdf.close()
    if suffix == ".pptx":
        from pptx import Presentation

        return _pictures(_slide_blobs(Presentation(io.BytesIO(file)).slides[number - 1].shapes))
    if suffix == ".docx":
        import docx

        parts = docx.Document(io.BytesIO(file)).part.package.iter_parts()
        blobs = (p.blob for p in parts if str(p.content_type).startswith("image/"))
        return _pictures(iter(blobs))
    with Image.open(path) as image:
        return [_jpeg(image)] if min(image.size) >= MIN_SIDE else []


def _markdown(rows: list[list[str]]) -> str:
    width = max((len(r) for r in rows), default=0)
    if not width:
        return ""
    lines = [
        "| " + " | ".join(c.replace("\n", " ") for c in r + [""] * (width - len(r))) + " |"
        for r in rows
    ]
    return "\n".join([lines[0], "|" + " --- |" * width, *lines[1:]])


def _block(item: PageBlock, locator: str) -> Block | None:
    text = item.text.strip()
    if item.type == "table":
        table = _markdown(item.rows)
        text = f"{text}\n\n{table}".strip() if table else text
        return Block(kind="table", text=text, locator=locator) if text else None
    if not text:
        return None
    if item.type == "heading":
        return Block(kind="heading", text=text, locator=locator, level=min(max(item.level, 1), 6))
    return Block(text=w("图：{0}", text) if item.type == "figure" else text, locator=locator)


def _pages(doc: Document, per_file: int) -> list[Page]:
    content = doc.content
    if content.needs != "vision":
        return []
    numbers = content.vision_pages or [0]
    if kind_of(doc.path) == "image":
        numbers = [0]
    return [Page(doc.uid, n) for n in numbers[:per_file]]


def choose_pages(work: Work) -> tuple[list[Page], int]:
    """Pick pages within the limits, files with the fewest pages first."""
    limits = work.config.limits
    wanted = [_pages(d, limits.vision_pages_per_file) for d in work.docs.values()]
    wanted = sorted((w for w in wanted if w), key=lambda w: (len(w), work.docs[w[0].uid].path))
    pages = [p for w in wanted for p in w]
    return pages[: limits.vision_pages], max(0, len(pages) - limits.vision_pages)


async def transcribe(work: Work) -> int:
    """Add the text of scanned pages and images to the documents."""
    pages, skipped = choose_pages(work)
    if skipped:
        work.problem(w("读图"), w("超过页数上限，{0} 页没有读取", skipped))
    if not pages:
        return 0
    work.say(w("读图：{0} 页", len(pages)))

    async def one(page: Page) -> PageText:
        doc = work.docs[page.uid]
        key = work.key("transcribe", PageText, [doc.key, str(page.number)])
        known = work.recall(key, PageText)
        if known is not None:
            return known
        if work.llm.dry:
            raise NotAsked("transcribe")
        try:
            images = render(work.root / doc.path, page.number)
        except Exception as error:  # noqa: BLE001 - image libraries raise anything
            work.problem(
                w("读图"),
                w("{0} 第 {1} 页无法渲染：{2}", doc.path, page.number, clip(str(error), 100)),
            )
            return PageText(blocks=[], unreadable=True)
        if not images:
            return PageText(blocks=[], unreadable=True)
        where = f"pages:{page.number}" if page.number else "all"
        have = [p.text for p in doc.content.pieces if p.locator.endswith(f":{page.number}")]
        material = {
            w("文件和页码"): f"{doc.path}" + (w("，第 {0} 页", page.number) if page.number else ""),
            w("该页已提取到的文字"): "\n".join(have)[:2000],
        }
        shown = [("image/jpeg", data) for data in images]
        answer = await work.llm.run("transcribe", material, PageText, images=shown)
        work.keep(key, f"transcribe {where}", answer)
        return answer

    answers = await work.each(w("读图"), pages, one)
    blocks: dict[str, list[Block]] = {}
    read = 0
    for page, answer in zip(pages, answers, strict=True):
        if answer is None or answer.unreadable:
            continue
        read += 1
        kind = _kind(work.root / work.docs[page.uid].path) if page.number else ""
        unit = "slides" if kind in {".ppt", ".pptx"} else "pages"
        locator = f"{unit}:{page.number}" if page.number else "all"
        for item in answer.blocks:
            block = _block(item, locator)
            if block:
                blocks.setdefault(page.uid, []).append(block)
    for uid, found in blocks.items():
        doc = work.docs[uid]
        old = doc.content
        parsed = Parsed(blocks=found)
        # Pages are independent; the parser's own segments stay as they are.
        added = [p for p in pieces(parsed) if p.text.strip()]
        changes: dict[str, Any] = {"pieces": [*old.pieces, *added]}
        if not old.pieces:
            changes["features"] = features(parsed)
            changes["title"] = next((b.text for b in found if b.level), old.title)
        if uid not in {p.uid for p, a in zip(pages, answers, strict=True) if a is None}:
            changes["issue"] = w("文字由视觉模型读取，可能有误")
        doc.content = old.model_copy(update=changes)
    work.index()
    return read
