"""rc11（审核报告 A1）：用播放器已经生成的快速缩略图（``<影片主名>.trickplay\\<宽> - <列>x<行>\\N.jpg``，每 10 秒一格）做“画面指纹”，
判断两个文件是不是**同一部片的不同版本**。时长不可靠（报告实测：不同片可以时长只差 0.7 秒，也可以一样长），画面才可靠。

做法：每格缩成 9×8 灰度图，取相邻像素的大小关系得到 64 位 dHash；同时记下每格的反差（太平的画面——黑场、片头卡——不参与比较）。
比较时取格数较少的一方作为探针：探针里每个有信息的格，只要对方有一格的汉明距离 ≤ ``MAX_DISTANCE`` 就算“画面一致”，
一致的比例就是相似度（不要求时间对齐，所以删减 / 加片头的版本也能对上）。报告里的实测：同一部片的两个版本一致比例 25–46%，不同片 ≤ 7%。

只读缩略图（每部几百 KB），不读视频本体；没有 Pillow / 没有缩略图 / 能用的格数太少 → ``None``（信息不足，调用方不下结论）。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

__all__ = ["Fingerprint", "fingerprint_for", "similarity", "MAX_DISTANCE", "SAME_FILM_RATIO", "MAYBE_RATIO", "MIN_COMPARABLE"]

MAX_DISTANCE = 6            # 64 位 dHash 中允许的不同位数
MIN_CONTRAST = 8.0          # 灰度标准差低于它的格（黑场 / 纯色卡）不参与比较
MIN_COMPARABLE = 100        # 探针里至少有这么多个有信息的格才下结论（约 17 分钟的画面）
SAME_FILM_RATIO = 0.15      # ≥ 15%：确定是同一部片的不同版本
MAYBE_RATIO = 0.08          # 8%–15%：疑似，不自动处理
MAX_SHEETS = 60             # 每部片最多读这么多张拼图（10 小时）
_FOLDER_RE = re.compile(r"\A\s*([0-9]{2,4})\s*-\s*([0-9]{1,2})x([0-9]{1,2})\s*\Z")


@dataclass(frozen=True, slots=True)
class Fingerprint:
    frames: tuple[tuple[int, int], ...]      # (格序号 = 第几个 10 秒, 64 位 dHash)，只含有信息的格
    total_frames: int                        # 拼图里全部非空的格数

    @property
    def usable(self) -> int:
        return len(self.frames)


def _trickplay_folder(video_path: str) -> str | None:
    directory = os.path.dirname(video_path)
    wanted = (os.path.splitext(os.path.basename(video_path))[0] + ".trickplay").casefold()
    try:
        names = os.listdir(directory)
    except OSError:
        return None
    for name in names:
        if name.casefold() == wanted and os.path.isdir(os.path.join(directory, name)) \
                and not os.path.islink(os.path.join(directory, name)):
            return os.path.join(directory, name)
    return None


def _dhash(tile) -> tuple[int, float]:
    from PIL import Image, ImageStat
    gray = tile.convert("L")
    contrast = float(ImageStat.Stat(gray).stddev[0])
    small = gray.resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(small.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[row * 9 + col] > pixels[row * 9 + col + 1] else 0)
    return bits, contrast


def fingerprint_for(video_path: str) -> Fingerprint | None:
    """影片旁边 ``<主名>.trickplay`` 里的拼图指纹；没有 Pillow / 没有缩略图 / 读不出 → ``None``。"""
    try:
        from PIL import Image
    except ImportError:
        return None
    folder = _trickplay_folder(video_path)
    if folder is None:
        return None
    try:
        subfolders = [n for n in os.listdir(folder) if _FOLDER_RE.match(n) and os.path.isdir(os.path.join(folder, n))]
    except OSError:
        return None
    if len(subfolders) != 1:
        return None                                  # 没有 / 有多种尺寸：不猜
    match = _FOLDER_RE.match(subfolders[0])
    columns, rows = int(match.group(2)), int(match.group(3))
    sheet_dir = os.path.join(folder, subfolders[0])
    try:
        sheets = sorted((int(os.path.splitext(n)[0]), n) for n in os.listdir(sheet_dir)
                        if os.path.splitext(n)[0].isdigit() and os.path.splitext(n)[1].lower() == ".jpg")
    except OSError:
        return None
    if not sheets:
        return None
    frames: list[tuple[int, int]] = []
    total = 0
    per_sheet = columns * rows
    for position, (index, name) in enumerate(sheets[:MAX_SHEETS]):
        try:
            with Image.open(os.path.join(sheet_dir, name)) as sheet:
                sheet.load()
                width, height = sheet.size
                tile_w, tile_h = width // columns, height // rows
                if tile_w < 16 or tile_h < 16:
                    return None
                for slot in range(per_sheet):
                    left, top = (slot % columns) * tile_w, (slot // columns) * tile_h
                    tile = sheet.crop((left, top, left + tile_w, top + tile_h))
                    bits, contrast = _dhash(tile)
                    if contrast < 1.0:
                        continue                     # 整格纯色（最后一张后面的黑格）：不算画面
                    total += 1
                    if contrast >= MIN_CONTRAST:
                        frames.append((index * per_sheet + slot, bits))
        except (OSError, ValueError):
            return None
    return Fingerprint(tuple(frames), total)


def similarity(a: Fingerprint, b: Fingerprint) -> tuple[float, int] | None:
    """``(画面一致的比例, 探针格数)``；任何一边有信息的格数不足 ``MIN_COMPARABLE`` → ``None``（不下结论）。"""
    probe, other = (a, b) if a.usable <= b.usable else (b, a)
    if probe.usable < MIN_COMPARABLE:
        return None
    others = [bits for _index, bits in other.frames]
    matched = 0
    for _index, bits in probe.frames:
        for candidate in others:
            if (bits ^ candidate).bit_count() <= MAX_DISTANCE:
                matched += 1
                break
    return matched / probe.usable, probe.usable
