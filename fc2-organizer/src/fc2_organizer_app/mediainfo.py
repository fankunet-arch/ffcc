"""rc11：从 MP4 / MOV 文件头读取时长与分辨率（只读 ``moov`` 盒子，不解码视频，不读 ``mdat``）。

用途（审核报告 A1 / A3）：判断“同一部片的两个版本哪个更好”（分辨率 → 码率 → 时长）、识别 3 分钟以内的广告 / 样片短视频。
读不出来（不是 MP4 / MOV、``moov`` 缺失或损坏、文件被截断）一律返回 ``None``，调用方按“信息不足”处理，从不据此猜测。
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass

__all__ = ["MediaInfo", "read_media_info", "MP4_EXTENSIONS"]

MP4_EXTENSIONS = frozenset({".mp4", ".m4v", ".mov"})
_MAX_MOOV = 128 * 1024 * 1024          # moov 一般几十 KB 到几 MB；再大就不是正常文件了
_MAX_BOXES = 200_000


@dataclass(frozen=True, slots=True)
class MediaInfo:
    duration_seconds: float | None     # mvhd：时长 / 时间刻度
    width: int | None                  # 视频轨道 tkhd 的宽高（像素）
    height: int | None
    size: int                          # 文件大小（字节）

    @property
    def pixels(self) -> int:
        return (self.width or 0) * (self.height or 0)

    @property
    def bitrate(self) -> float:
        """平均码率（字节 / 秒）；时长未知返回 0。"""
        return self.size / self.duration_seconds if self.duration_seconds else 0.0


def _boxes(data: bytes, start: int, end: int):
    """产出 ``(类型, 载荷起点, 载荷终点)``；遇到不合法的长度就停止。"""
    pos, count = start, 0
    while pos + 8 <= end and count < _MAX_BOXES:
        size, kind = struct.unpack_from(">I4s", data, pos)
        header = 8
        if size == 1:
            if pos + 16 > end:
                return
            size = struct.unpack_from(">Q", data, pos + 8)[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            return
        yield kind, pos + header, pos + size
        pos += size
        count += 1


def _parse_moov(data: bytes, size: int) -> MediaInfo | None:
    duration = None
    width = height = None
    for kind, start, end in _boxes(data, 0, len(data)):
        if kind == b"mvhd" and end - start >= 20:
            version = data[start]
            if version == 1 and end - start >= 32:
                timescale = struct.unpack_from(">I", data, start + 20)[0]
                units = struct.unpack_from(">Q", data, start + 24)[0]
            else:
                timescale = struct.unpack_from(">I", data, start + 12)[0]
                units = struct.unpack_from(">I", data, start + 16)[0]
            if timescale:
                duration = units / timescale
        elif kind == b"trak":
            handler = None
            tkhd = None
            for sub, sub_start, sub_end in _boxes(data, start, end):
                if sub == b"tkhd":
                    tkhd = (sub_start, sub_end)
                elif sub == b"mdia":
                    for inner, inner_start, inner_end in _boxes(data, sub_start, sub_end):
                        if inner == b"hdlr" and inner_end - inner_start >= 12:
                            handler = data[inner_start + 8:inner_start + 12]
            if handler == b"vide" and tkhd is not None and width is None:
                version = data[tkhd[0]]
                offset = tkhd[0] + (88 if version == 1 else 76)
                if offset + 8 <= tkhd[1]:
                    w, h = struct.unpack_from(">II", data, offset)
                    width, height = (w >> 16) or None, (h >> 16) or None
    if duration is None and width is None:
        return None
    return MediaInfo(duration, width, height, size)


def read_media_info(path: str) -> MediaInfo | None:
    """MP4 / MOV 的时长与分辨率；其它格式或任何读不出的情况返回 ``None``。只做若干次小块读取和一次 ``moov`` 读取。"""
    if os.path.splitext(path)[1].lower() not in MP4_EXTENSIONS:
        return None
    try:
        with open(path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            pos = 0
            while pos + 8 <= size:
                handle.seek(pos)
                head = handle.read(16)
                if len(head) < 8:
                    return None
                box_size, kind = struct.unpack_from(">I4s", head, 0)
                header = 8
                if box_size == 1:
                    if len(head) < 16:
                        return None
                    box_size = struct.unpack_from(">Q", head, 8)[0]
                    header = 16
                elif box_size == 0:
                    box_size = size - pos
                if box_size < header:
                    return None
                if kind == b"moov":
                    if box_size - header > _MAX_MOOV or pos + box_size > size:
                        return None
                    handle.seek(pos + header)
                    body = handle.read(box_size - header)
                    return _parse_moov(body, size) if len(body) == box_size - header else None
                pos += box_size
    except (OSError, struct.error):
        return None
    return None
