"""rc11 / rc12：读取影片的时长与分辨率（不解码视频）。

* MP4 / MOV（rc11）：只读 ``moov`` 盒子，不读 ``mdat``。``mvhd`` 时长为 0 或全 1（分片 MP4）→ 时长未知（rc12 F9）。
* MKV / WebM（rc12 F8）：EBML 头部的 ``Info``（TimecodeScale、Duration）与 ``Tracks``（视频轨的 PixelWidth / PixelHeight）；
  不在开头时按 ``SeekHead`` 找。
* MPEG-TS / M2TS（rc12 F8）：时长 = 文件开头与结尾各 4 MiB 里的第一个 / 最后一个 PCR 之差；分辨率取视频流开头的
  H.264 / H.265 SPS。

用途（审核报告 A1 / A3）：判断“同一部片的两个版本哪个更好”（分辨率 → 码率 → 时长）、识别 3 分钟以内的广告 / 样片短视频。
读不出来（不是 MP4 / MOV、``moov`` 缺失或损坏、文件被截断）一律返回 ``None``，调用方按“信息不足”处理，从不据此猜测。
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass

__all__ = ["MediaInfo", "read_media_info", "MP4_EXTENSIONS", "MKV_EXTENSIONS", "TS_EXTENSIONS"]

MP4_EXTENSIONS = frozenset({".mp4", ".m4v", ".mov"})
MKV_EXTENSIONS = frozenset({".mkv", ".webm"})
TS_EXTENSIONS = frozenset({".ts", ".m2ts", ".mts"})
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
            # rc12（F9）：时长为 0 / 全 1（分片 MP4 在 mvhd 里不写总时长）→ 未知，不能当作“短于 3 分钟”
            if timescale and units and units not in (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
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
    """时长与分辨率；不认识的格式或任何读不出的情况返回 ``None``。只读文件头 / 尾的小块。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in MKV_EXTENSIONS:
        return _read_mkv(path)
    if ext in TS_EXTENSIONS:
        return _read_ts(path)
    if ext not in MP4_EXTENSIONS:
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


# ---------------------------------------------------------------- MKV / WebM（EBML）

_EBML_HEADER, _SEGMENT, _SEEKHEAD, _SEEK, _SEEK_ID, _SEEK_POS = 0x1A45DFA3, 0x18538067, 0x114D9B74, 0x4DBB, 0x53AB, 0x53AC
_INFO, _TIMECODE_SCALE, _DURATION = 0x1549A966, 0x2AD7B1, 0x4489
_TRACKS, _TRACK_ENTRY, _TRACK_TYPE, _VIDEO, _PIXEL_W, _PIXEL_H = 0x1654AE6B, 0xAE, 0x83, 0xE0, 0xB0, 0xBA
_CLUSTER = 0x1F43B675
_MAX_ELEMENT = 4 * 1024 * 1024


def _vint(data: bytes, pos: int, *, keep_marker: bool) -> tuple[int, int, bool] | None:
    """EBML 变长整数：``(值, 长度, 是否“未知大小”)``。"""
    if pos >= len(data):
        return None
    first = data[pos]
    length = 1
    mask = 0x80
    while length <= 8 and not first & mask:
        mask >>= 1
        length += 1
    if length > 8 or pos + length > len(data):
        return None
    value = first if keep_marker else first & (mask - 1)
    for byte in data[pos + 1:pos + length]:
        value = (value << 8) | byte
    unknown = not keep_marker and value == (1 << (7 * length)) - 1
    return value, length, unknown


def _children(data: bytes, start: int, end: int):
    """产出 ``(ID, 载荷起点, 载荷终点)``。"""
    pos = start
    while pos < end:
        ident = _vint(data, pos, keep_marker=True)
        if ident is None:
            return
        size = _vint(data, pos + ident[1], keep_marker=False)
        if size is None:
            return
        body = pos + ident[1] + size[1]
        stop = end if size[2] else min(end, body + size[0])
        yield ident[0], body, stop
        pos = stop


def _uint(data: bytes, start: int, end: int) -> int:
    return int.from_bytes(data[start:end], "big") if end > start else 0


def _read_mkv(path: str) -> MediaInfo | None:
    try:
        with open(path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            head = handle.read(64)
            ident = _vint(head, 0, keep_marker=True)
            if ident is None or ident[0] != _EBML_HEADER:
                return None
            header_size = _vint(head, ident[1], keep_marker=False)
            if header_size is None:
                return None
            pos = ident[1] + header_size[1] + header_size[0]
            handle.seek(pos)
            raw = handle.read(16)
            seg_id = _vint(raw, 0, keep_marker=True)
            if seg_id is None or seg_id[0] != _SEGMENT:
                return None
            seg_size = _vint(raw, seg_id[1], keep_marker=False)
            if seg_size is None:
                return None
            segment_start = pos + seg_id[1] + seg_size[1]
            segment_end = size if seg_size[2] else min(size, segment_start + seg_size[0])
            bodies: dict[int, bytes] = {}
            seeks: dict[int, int] = {}

            def read_element(at: int) -> tuple[int, bytes] | None:
                handle.seek(at)
                top = handle.read(16)
                el = _vint(top, 0, keep_marker=True)
                el_size = _vint(top, el[1], keep_marker=False) if el is not None else None
                if el is None or el_size is None or el_size[2] or el_size[0] > _MAX_ELEMENT:
                    return None
                handle.seek(at + el[1] + el_size[1])
                return el[0], handle.read(el_size[0])
            cursor, count = segment_start, 0
            while cursor < segment_end and count < 64:
                count += 1
                handle.seek(cursor)
                top = handle.read(16)
                el = _vint(top, 0, keep_marker=True)
                el_size = _vint(top, el[1], keep_marker=False) if el is not None else None
                if el is None or el_size is None:
                    break
                if el[0] == _CLUSTER or el_size[2]:
                    break
                if el[0] in (_INFO, _TRACKS, _SEEKHEAD) and el_size[0] <= _MAX_ELEMENT:
                    handle.seek(cursor + el[1] + el_size[1])
                    body = handle.read(el_size[0])
                    if el[0] == _SEEKHEAD:
                        for sid, s0, s1 in _children(body, 0, len(body)):
                            if sid == _SEEK:
                                target = position = None
                                for kid, k0, k1 in _children(body, s0, s1):
                                    if kid == _SEEK_ID:
                                        target = _uint(body, k0, k1)
                                    elif kid == _SEEK_POS:
                                        position = _uint(body, k0, k1)
                                if target is not None and position is not None:
                                    seeks.setdefault(target, segment_start + position)
                    else:
                        bodies.setdefault(el[0], body)
                cursor += el[1] + el_size[1] + el_size[0]
            for wanted in (_INFO, _TRACKS):
                if wanted not in bodies and wanted in seeks and seeks[wanted] < size:
                    found = read_element(seeks[wanted])
                    if found is not None and found[0] == wanted:
                        bodies[wanted] = found[1]
    except OSError:
        return None
    duration = None
    info = bodies.get(_INFO)
    if info is not None:
        scale, raw_duration = 1_000_000, None
        for kid, k0, k1 in _children(info, 0, len(info)):
            if kid == _TIMECODE_SCALE:
                scale = _uint(info, k0, k1) or 1_000_000
            elif kid == _DURATION and k1 - k0 in (4, 8):
                raw_duration = struct.unpack(">f" if k1 - k0 == 4 else ">d", info[k0:k1])[0]
        if raw_duration and raw_duration > 0:
            duration = raw_duration * scale / 1e9
    width = height = None
    tracks = bodies.get(_TRACKS)
    if tracks is not None:
        for kid, k0, k1 in _children(tracks, 0, len(tracks)):
            if kid != _TRACK_ENTRY:
                continue
            kind, w, h = None, None, None
            for sub, s0, s1 in _children(tracks, k0, k1):
                if sub == _TRACK_TYPE:
                    kind = _uint(tracks, s0, s1)
                elif sub == _VIDEO:
                    for leaf, l0, l1 in _children(tracks, s0, s1):
                        if leaf == _PIXEL_W:
                            w = _uint(tracks, l0, l1)
                        elif leaf == _PIXEL_H:
                            h = _uint(tracks, l0, l1)
            if kind == 1 and w and h:
                width, height = w, h
                break
    if duration is None and width is None:
        return None
    return MediaInfo(duration, width, height, size)


# ---------------------------------------------------------------- MPEG-TS / M2TS

_TS_WINDOW = 4 * 1024 * 1024
_PCR_WRAP = (1 << 33) * 300


def _packets(data: bytes):
    """找到 188 / 192 字节的包结构，产出每个包（188 字节，含 0x47 同步字节）。"""
    for stride, lead in ((188, 0), (192, 4)):
        for start in range(min(len(data), stride * 2)):
            first = start + lead
            if first + stride * 4 > len(data):
                break
            if all(data[first + k * stride] == 0x47 for k in range(4)):
                pos = first
                while pos + 188 <= len(data):
                    if data[pos] != 0x47:
                        break
                    yield data[pos:pos + 188]
                    pos += stride
                return
    return


def _pcrs(data: bytes) -> list[int]:
    found = []
    for packet in _packets(data):
        if packet[3] & 0x20 and packet[4] >= 7 and packet[5] & 0x10:
            b = packet[6:12]
            base = (b[0] << 25) | (b[1] << 17) | (b[2] << 9) | (b[3] << 1) | (b[4] >> 7)
            found.append(base * 300 + (((b[4] & 1) << 8) | b[5]))
    return found


class _Bits:
    def __init__(self, data: bytes) -> None:
        self.data, self.pos = data, 0

    def bit(self) -> int:
        if self.pos >= len(self.data) * 8:
            raise ValueError("end of SPS")
        value = (self.data[self.pos >> 3] >> (7 - (self.pos & 7))) & 1
        self.pos += 1
        return value

    def bits(self, n: int) -> int:
        value = 0
        for _ in range(n):
            value = (value << 1) | self.bit()
        return value

    def ue(self) -> int:
        zeros = 0
        while self.bit() == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError("bad exp-golomb")
        return (1 << zeros) - 1 + self.bits(zeros)

    def se(self) -> int:
        value = self.ue()
        return (value + 1) // 2 if value & 1 else -(value // 2)


def _unescape(nal: bytes) -> bytes:
    return nal.replace(b"\x00\x00\x03", b"\x00\x00")


def _h264_size(sps: bytes) -> tuple[int, int]:
    r = _Bits(_unescape(sps[1:]))
    profile = r.bits(8)
    r.bits(16)
    r.ue()
    chroma = 1
    if profile in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
        chroma = r.ue()
        if chroma == 3:
            r.bit()
        r.ue()
        r.ue()
        r.bit()
        if r.bit():
            for i in range(8 if chroma != 3 else 12):
                if r.bit():
                    last = nxt = 8
                    for _ in range(16 if i < 6 else 64):
                        if nxt:
                            nxt = (last + r.se() + 256) % 256
                        last = nxt or last
    r.ue()
    poc = r.ue()
    if poc == 0:
        r.ue()
    elif poc == 1:
        r.bit()
        r.se()
        r.se()
        for _ in range(r.ue()):
            r.se()
    r.ue()
    r.bit()
    width_mbs, height_units = r.ue() + 1, r.ue() + 1
    frame_mbs_only = r.bit()
    if not frame_mbs_only:
        r.bit()
    r.bit()
    width, height = width_mbs * 16, (2 - frame_mbs_only) * height_units * 16
    if r.bit():
        left, right, top, bottom = r.ue(), r.ue(), r.ue(), r.ue()
        unit_x = 1 if chroma in (0, 3) else 2
        unit_y = (1 if chroma in (0, 2, 3) else 2) * (2 - frame_mbs_only)
        width -= (left + right) * unit_x
        height -= (top + bottom) * unit_y
    return width, height


def _h265_size(sps: bytes) -> tuple[int, int]:
    r = _Bits(_unescape(sps[2:]))
    r.bits(4)
    sub_layers = r.bits(3)
    r.bit()
    r.bits(88)                                       # general profile
    r.bits(8)                                        # general level
    flags = [(r.bit(), r.bit()) for _ in range(sub_layers)]
    if sub_layers:
        for _ in range(sub_layers, 8):
            r.bits(2)
    for profile_present, level_present in flags:
        if profile_present:
            r.bits(88)
        if level_present:
            r.bits(8)
    r.ue()
    chroma = r.ue()
    if chroma == 3:
        r.bit()
    width, height = r.ue(), r.ue()
    if r.bit():
        left, right, top, bottom = r.ue(), r.ue(), r.ue(), r.ue()
        unit_x = 2 if chroma in (1, 2) else 1
        unit_y = 2 if chroma == 1 else 1
        width -= (left + right) * unit_x
        height -= (top + bottom) * unit_y
    return width, height


def _ts_resolution(data: bytes) -> tuple[int, int] | None:
    """PAT → PMT → 视频流（H.264 0x1B / H.265 0x24）→ 开头的 SPS。"""
    packets = list(_packets(data))
    pmt_pid = video_pid = codec = None
    for packet in packets:
        pid = ((packet[1] & 0x1F) << 8) | packet[2]
        start = packet[1] & 0x40
        offset = 4 + (1 + packet[4] if packet[3] & 0x20 else 0)
        if offset >= 188 or not start:
            continue
        payload = packet[offset:]
        if pid == 0 and pmt_pid is None:
            section = payload[1 + payload[0]:]
            if len(section) >= 12:
                length = ((section[1] & 0x0F) << 8) | section[2]
                for k in range(8, min(3 + length - 4, len(section) - 3), 4):
                    program = (section[k] << 8) | section[k + 1]
                    if program:
                        pmt_pid = ((section[k + 2] & 0x1F) << 8) | section[k + 3]
                        break
        elif pid == pmt_pid and video_pid is None:
            section = payload[1 + payload[0]:]
            if len(section) >= 12:
                length = ((section[1] & 0x0F) << 8) | section[2]
                info = ((section[10] & 0x0F) << 8) | section[11]
                k = 12 + info
                end = min(3 + length - 4, len(section))
                while k + 5 <= end:
                    stream_type = section[k]
                    es_pid = ((section[k + 1] & 0x1F) << 8) | section[k + 2]
                    es_info = ((section[k + 3] & 0x0F) << 8) | section[k + 4]
                    if stream_type in (0x1B, 0x24):
                        video_pid, codec = es_pid, stream_type
                        break
                    k += 5 + es_info
    if video_pid is None:
        return None
    stream = bytearray()
    for packet in packets:
        pid = ((packet[1] & 0x1F) << 8) | packet[2]
        if pid != video_pid:
            continue
        offset = 4 + (1 + packet[4] if packet[3] & 0x20 else 0)
        if offset >= 188:
            continue
        payload = packet[offset:]
        if packet[1] & 0x40 and payload[:3] == b"\x00\x00\x01" and len(payload) > 9:
            payload = payload[9 + payload[8]:]           # PES 头
        stream += payload
        if len(stream) > 2 * 1024 * 1024:
            break
    data = bytes(stream)
    pos = 0
    while True:
        pos = data.find(b"\x00\x00\x01", pos)
        if pos < 0 or pos + 4 > len(data):
            return None
        nal_start = pos + 3
        nal_end = data.find(b"\x00\x00\x01", nal_start)
        nal = data[nal_start:nal_end if nal_end >= 0 else len(data)].rstrip(b"\x00")
        try:
            if codec == 0x1B and nal and nal[0] & 0x1F == 7:
                return _h264_size(nal)
            if codec == 0x24 and nal and (nal[0] >> 1) & 0x3F == 33:
                return _h265_size(nal)
        except (ValueError, IndexError):
            return None
        pos = nal_start


def _read_ts(path: str) -> MediaInfo | None:
    try:
        with open(path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            head = handle.read(_TS_WINDOW)
            tail = b""
            if size > _TS_WINDOW:
                handle.seek(max(_TS_WINDOW, size - _TS_WINDOW))
                tail = handle.read(_TS_WINDOW)
    except OSError:
        return None
    first = _pcrs(head)
    last = _pcrs(tail) if tail else first
    duration = None
    if first and last:
        delta = last[-1] - first[0]
        if delta < 0:
            delta += _PCR_WRAP
        if delta > 0:
            duration = delta / 27_000_000
    try:
        resolution = _ts_resolution(head)
    except (ValueError, IndexError):
        resolution = None
    width, height = resolution if resolution and resolution[0] > 0 and resolution[1] > 0 else (None, None)
    if duration is None and width is None:
        return None
    return MediaInfo(duration, width, height, size)
