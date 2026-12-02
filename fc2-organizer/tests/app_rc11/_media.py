"""rc11 测试用的合成媒体：最小的 MP4 文件头（只有 moov）和用随机图案合成的 trickplay 拼图（每格一个固定种子的低频图案）。"""

from __future__ import annotations

import io
import random
import struct
from pathlib import Path

from PIL import Image


def box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def mp4_bytes(seconds: float, width: int, height: int, *, pad: int = 0, timescale: int = 1000) -> bytes:
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, timescale, int(seconds * timescale)) + bytes(80)
    tkhd = bytes(76) + struct.pack(">II", width << 16, height << 16)
    hdlr = bytes(8) + b"vide" + bytes(12)
    trak = box(b"trak", box(b"tkhd", tkhd) + box(b"mdia", box(b"hdlr", hdlr)))
    return box(b"ftyp", b"isom" + bytes(8)) + box(b"moov", box(b"mvhd", mvhd) + trak) + box(b"mdat", bytes(pad))


def _tile(seed: int, index: int) -> Image.Image:
    rng = random.Random(f"{seed}-{index}")
    grid = Image.new("L", (8, 8))
    grid.putdata([rng.randrange(256) for _ in range(64)])
    return grid.resize((320, 180), Image.Resampling.BICUBIC).convert("RGB")


def write_sheets(video: Path, seed: int, *, frames: int = 110, scale: float = 1.0, quality: int = 80) -> None:
    """Sheets under <video stem>.trickplay/320 - 10x10/N.jpg: ``frames`` tiles, 10x10 per sheet. ``scale`` / ``quality`` imitate another encode."""
    folder = video.parent / f"{video.stem}.trickplay" / "320 - 10x10"
    folder.mkdir(parents=True, exist_ok=True)
    for sheet in range((frames + 99) // 100):
        canvas = Image.new("RGB", (3200, 1800))
        for slot in range(100):
            index = sheet * 100 + slot
            if index < frames:
                canvas.paste(_tile(seed, index), ((slot % 10) * 320, (slot // 10) * 180))
        if scale != 1.0:
            canvas = canvas.resize((int(3200 * scale), int(1800 * scale)))
        buffer = io.BytesIO()
        canvas.save(buffer, "JPEG", quality=quality)
        (folder / f"{sheet}.jpg").write_bytes(buffer.getvalue())
