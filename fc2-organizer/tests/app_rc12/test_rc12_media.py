"""rc12（F8 / F9）：MKV / TS 的时长与分辨率；时长为 0 的 MP4 是“未知”；纯数字文件名算“有番号”。"""

from __future__ import annotations

import struct
from pathlib import Path

from fc2_organizer_app.mediainfo import read_media_info
from fc2_organizer_app.multipart import analyse

from app_rc11._media import mp4_bytes


class _Item:
    def __init__(self, path):
        self.source_path = str(path)


# ---------------------------------------------------------------- MKV（EBML）

def _id(value: int) -> bytes:
    return value.to_bytes((value.bit_length() + 7) // 8, "big")


def _el(ident: int, payload: bytes) -> bytes:
    return _id(ident) + bytes([0x01]) + len(payload).to_bytes(7, "big") + payload


def _uint(ident: int, value: int) -> bytes:
    return _el(ident, value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big"))


def mkv_bytes(seconds: float, width: int, height: int, *, tracks_after_cluster: bool = False) -> bytes:
    header = _el(0x1A45DFA3, _el(0x4282, b"matroska"))
    info = _el(0x1549A966, _uint(0x2AD7B1, 1_000_000) + _el(0x4489, struct.pack(">d", seconds * 1000.0)))
    audio = _el(0xAE, _uint(0x83, 2))
    video = _el(0xAE, _uint(0x83, 1) + _el(0xE0, _uint(0xB0, width) + _uint(0xBA, height)))
    tracks = _el(0x1654AE6B, audio + video)
    cluster = _el(0x1F43B675, bytes(64))
    if not tracks_after_cluster:
        return header + _el(0x18538067, info + tracks + cluster)
    # SeekHead 指向 Cluster 之后的 Tracks（位置相对于 Segment 数据起点）
    seek_len = len(_el(0x114D9B74, _el(0x4DBB, _el(0x53AB, _id(0x1654AE6B)) + _el(0x53AC, bytes(8)))))
    position = seek_len + len(info) + len(cluster)
    seekhead = _el(0x114D9B74, _el(0x4DBB, _el(0x53AB, _id(0x1654AE6B)) + _el(0x53AC, position.to_bytes(8, "big"))))
    return header + _el(0x18538067, seekhead + info + cluster + tracks)


def test_mkv_duration_and_resolution_are_read(tmp_path):
    path = tmp_path / "a.mkv"
    path.write_bytes(mkv_bytes(3725.5, 1920, 1080))
    info = read_media_info(str(path))
    assert info is not None and (info.width, info.height) == (1920, 1080) and abs(info.duration_seconds - 3725.5) < 0.01


def test_mkv_tracks_after_the_first_cluster_are_found_through_the_seek_head(tmp_path):
    path = tmp_path / "b.webm"
    path.write_bytes(mkv_bytes(60.0, 3840, 2160, tracks_after_cluster=True))
    info = read_media_info(str(path))
    assert info is not None and (info.width, info.height) == (3840, 2160)


def test_broken_mkv_is_unknown(tmp_path):
    path = tmp_path / "c.mkv"
    path.write_bytes(b"\x1aE\xdf\xa3" + bytes(50))
    assert read_media_info(str(path)) is None


# ---------------------------------------------------------------- MPEG-TS

# 审计样本 FSOG-097_U3C3.TS 开头的 H.264 SPS（1920×1080，High@4.1，带 8 行裁剪）
REAL_SPS = bytes.fromhex("674d402995900780227e5c04400000fa00003a9821")


def _packet(pid: int, payload: bytes, *, start: bool) -> bytes:
    head = bytes([0x47, (0x40 if start else 0) | (pid >> 8), pid & 0xFF, 0x10])
    return head + payload + b"\xff" * (184 - len(payload))


def _pcr_packet(pid: int, pcr: int) -> bytes:
    base, ext = pcr // 300, pcr % 300
    field = bytes([0x10, base >> 25 & 0xFF, base >> 17 & 0xFF, base >> 9 & 0xFF, base >> 1 & 0xFF,
                   (base & 1) << 7 | 0x7E | ext >> 8, ext & 0xFF])
    return bytes([0x47, pid >> 8, pid & 0xFF, 0x20, 183]) + field + b"\xff" * (183 - len(field))


def ts_bytes(seconds: float, sps: bytes = REAL_SPS, *, stride: int = 188) -> bytes:
    pat = bytes([0x00, 0xB0, 13, 0x00, 0x01, 0xC1, 0x00, 0x00, 0x00, 0x01, 0xF0, 0x00]) + bytes(4)
    pmt = bytes([0x02, 0xB0, 18, 0x00, 0x01, 0xC1, 0x00, 0x00, 0xE1, 0x00, 0xF0, 0x00,
                 0x1B, 0xE1, 0x00, 0xF0, 0x00]) + bytes(4)
    pes = bytes([0, 0, 1, 0xE0, 0, 0, 0x80, 0x80, 5]) + bytes(5) + b"\x00\x00\x00\x01" + sps + b"\x00\x00\x00\x01\x68\xeb"
    packets = [_packet(0, b"\x00" + pat, start=True), _packet(0x1000, b"\x00" + pmt, start=True),
               _pcr_packet(0x100, 27_000_000), _packet(0x100, pes, start=True)]
    packets += [_packet(0x100, bytes(184), start=False)] * 20 + [_pcr_packet(0x100, 27_000_000 + int(seconds * 27_000_000))]
    lead = bytes(stride - 188)
    return b"".join(lead + p for p in packets)


def test_ts_duration_from_pcr_and_resolution_from_the_sps(tmp_path):
    path = tmp_path / "a.ts"
    path.write_bytes(ts_bytes(1500.0))
    info = read_media_info(str(path))
    assert info is not None and (info.width, info.height) == (1920, 1080) and abs(info.duration_seconds - 1500.0) < 0.01


def test_m2ts_with_192_byte_packets(tmp_path):
    path = tmp_path / "a.m2ts"
    path.write_bytes(ts_bytes(90.0, stride=192))
    info = read_media_info(str(path))
    assert info is not None and info.width == 1920 and abs(info.duration_seconds - 90.0) < 0.01


def test_non_ts_bytes_are_unknown(tmp_path):
    path = tmp_path / "x.ts"
    path.write_bytes(b"not a transport stream" * 100)
    assert read_media_info(str(path)) is None


# ---------------------------------------------------------------- F9 / TC-12

def test_tc12_an_mp4_with_zero_duration_is_unknown_and_never_an_ad(tmp_path):
    clip = tmp_path / "FC2-PPV-4200010 t" / "clip.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(mp4_bytes(0, 1920, 1080, pad=500))          # 分片 MP4：mvhd 里没有总时长
    info = read_media_info(str(clip))
    assert info is not None and info.duration_seconds is None and info.width == 1920
    assert not analyse([_Item(clip)]).held


def test_a_bare_digit_file_name_counts_as_having_the_number(tmp_path):
    clip = tmp_path / "FC2-PPV-4569231 t" / "4569231.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(mp4_bytes(90, 1280, 720, pad=500))
    assert not analyse([_Item(clip)]).held
    other = tmp_path / "FC2-PPV-4569232 t" / "promo 2024.mp4"          # 名字里的数字不是番号：仍是疑似广告
    other.parent.mkdir(parents=True)
    other.write_bytes(mp4_bytes(90, 1280, 720, pad=500))
    assert analyse([_Item(other)]).held
