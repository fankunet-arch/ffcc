"""rc4 测试用的普通合成图片（Pillow 现场生成；不使用任何外部图片）。"""

from __future__ import annotations

import io
import struct
import zlib

from PIL import Image


def make(fmt: str, size=(64, 48), mode="RGB", color=(200, 60, 30), **save) -> bytes:
    fill = 3 if mode == "P" else 128 if mode == "L" else color
    image = Image.new(mode, size, fill)
    if mode == "P":
        image.putpalette([0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255] + [0] * (256 * 3 - 12))
    buffer = io.BytesIO()
    image.save(buffer, fmt, **save)
    return buffer.getvalue()


def jpeg(size=(64, 48)) -> bytes:
    return make("JPEG", size)


def png(size=(64, 48), mode="RGB") -> bytes:
    if mode == "RGBA":
        return make("PNG", size, "RGBA", (10, 200, 10, 0))
    if mode == "P":
        return make("PNG", size, "P", transparency=0)
    return make("PNG", size, mode)


def webp(size=(64, 48), lossless=False, mode="RGB") -> bytes:
    color = (10, 20, 230, 128) if mode == "RGBA" else (10, 20, 230)
    return make("WEBP", size, mode, color, lossless=lossless)


def truncated(data: bytes) -> bytes:
    return data[: len(data) // 2]


def png_with_header_size(width: int, height: int) -> bytes:
    """只有 IHDR 声明巨大尺寸（CRC 正确）、实际数据很小的 PNG：用于验证“解码前先按图片头判断尺寸”。"""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = b"IHDR" + ihdr
    body = struct.pack(">I", len(ihdr)) + chunk + struct.pack(">I", zlib.crc32(chunk))
    idat = zlib.compress(b"\x00" * 16)
    body += struct.pack(">I", len(idat)) + b"IDAT" + idat + struct.pack(">I", zlib.crc32(b"IDAT" + idat))
    body += struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    return b"\x89PNG\r\n\x1a\n" + body


def decode_size(data: bytes) -> tuple[str, tuple[int, int]]:
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        return image.format, image.size
