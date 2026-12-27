"""Pack PNG frames into an animated WebP: uv run --with pillow --with numpy webp.py FRAMES/ out.webp [fps]

The usual encoders skip small differences to save space, which leaves traces of earlier frames on plain
backgrounds. Here every block of 16 x 16 pixels that changed is drawn again, at a low quality while the
whole picture moves, and once more at a high quality as soon as it rests.
"""

import io
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

FAST, FINE, BLOCK = 38, 82, 16


def chunks(data):  # the parts of a still WebP that belong into an animation frame
    at, found = 12, b""
    while at < len(data):
        kind, size = data[at : at + 4], struct.unpack("<I", data[at + 4 : at + 8])[0]
        size += size % 2
        if kind in (b"ALPH", b"VP8 ", b"VP8L"):
            found += data[at : at + 8 + size]
        at += 8 + size
    return found


def chunk(kind, body):
    return kind + struct.pack("<I", len(body)) + body + b"\0" * (len(body) % 2)


def u24(*values):
    return b"".join(struct.pack("<I", v)[:3] for v in values)


def main(folder, out, fps=20):
    files = sorted(Path(folder).glob("*.png"))
    frames, before, rough = [], None, None
    for file in files:
        now = np.asarray(Image.open(file).convert("RGB")).astype(np.int16)
        h, w = now.shape[:2]
        rows, cols = -(-h // BLOCK), -(-w // BLOCK)
        if before is None:
            fresh = np.ones((rows, cols), bool)
            rough = np.zeros_like(fresh)
            quality = FINE
        else:
            moved = np.abs(now - before).max(2) > 1
            moved = np.pad(moved, ((0, rows * BLOCK - h), (0, cols * BLOCK - w)))
            fresh = moved.reshape(rows, BLOCK, cols, BLOCK).any((1, 3))
            quality = FAST if fresh.mean() > 0.4 else FINE
            if quality == FINE:
                fresh |= rough
        rough = (rough | fresh) if quality == FAST else rough & ~fresh
        before = now
        if not fresh.any():
            frames[-1][1] += 1
            continue
        ys, xs = np.where(fresh.any(1))[0], np.where(fresh.any(0))[0]
        top, left = ys[0] * BLOCK, xs[0] * BLOCK
        bottom, right = min(h, (ys[-1] + 1) * BLOCK), min(w, (xs[-1] + 1) * BLOCK)
        shown = np.repeat(np.repeat(fresh, BLOCK, 0), BLOCK, 1)[top:bottom, left:right]
        part = now[top:bottom, left:right].astype(np.uint8)
        if not shown.all():
            part = np.dstack([part, shown.astype(np.uint8) * 255])
        data = io.BytesIO()
        Image.fromarray(part).save(data, "WEBP", quality=quality, method=6)
        frames.append(
            [(left // 2, top // 2, right - left - 1, bottom - top - 1), 1, data.getvalue()]
        )
    body = chunk(b"VP8X", struct.pack("<I", 0x12) + u24(w - 1, h - 1))
    body += chunk(b"ANIM", b"\xff\xff\xff\xff" + struct.pack("<H", 0))
    for where, shows, data in frames:
        body += chunk(b"ANMF", u24(*where, round(shows * 1000 / fps)) + b"\0" + chunks(data))
    Path(out).write_bytes(b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body)
    print(f"{out}: {len(files)} frames, {(len(body) + 12) / 1e6:.1f} MB")


main(sys.argv[1], sys.argv[2], *map(float, sys.argv[3:]))
