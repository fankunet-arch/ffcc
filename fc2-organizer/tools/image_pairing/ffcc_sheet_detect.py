# -*- coding: utf-8 -*-
"""FFCC 小工具共用：快速缩略图（播放器“雪碧图”）与重复番号的识别（只用标准库；识别图片内容时用 Pillow，没有 Pillow 就不识别内容）。

背景（Owner 2026-12-02）：Jellyfin 等播放器会在影片旁边生成 ``320 - 10x10\\0.jpg``、``1.jpg``、``2.jpg`` …——每张是 10 × 10 个小截图拼成的大图
（320 宽的小图 × 10 列 = 3200 × 1800）。它们不是封面 / 截图，应原样留在名为 ``<宽> - <列>x<行>`` 的文件夹里；rc7 / rc8 的图片配对工具把它们
当成普通图片，改名成 ``<作品名>-image<K>.jpg`` 放进了作品目录。

识别方式（三条都要满足，宁可不认也不认错）：
  * 尺寸：宽、高都能被 10 整除，小图宽 100–1000、宽高比 1.0–2.6；
  * 拼接缝：小图之间的边界处，相邻像素列 / 行的差异远大于小图内部（真实拼图的比值 ≥ 6，普通照片约 1；阈值 3）；
  * （整组）最后一张之前的拼图格子都是满的，只有最后一张后面可以是黑色空格。
"""

from __future__ import annotations

import itertools
import math
import os
import re
import struct
from dataclasses import dataclass
from functools import lru_cache

VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".avi", ".wmv", ".mov", ".m4v", ".ts", ".flv", ".mpg", ".mpeg", ".rmvb", ".webm", ".iso"})
TRICKPLAY_SUFFIX = ".trickplay"  # Jellyfin：<影片主名>.trickplay\<宽> - <列>x<行>\0.jpg …（每部影片各有一个）
TILE_SECONDS = 10                # Jellyfin 默认每 10 秒一格
_CD_RE = re.compile(r"-cd([0-9]+)$", re.IGNORECASE)
GRID = 10                       # Jellyfin 默认 10 × 10
SEAM_MIN = 3.0                  # 拼接缝处的差异 / 小图内部的差异，真实拼图 ≥ 6，普通图片约 1
MAX_PIXELS = 40_000_000
EMPTY_TILE_MAX = 24             # 小图里最亮的像素不超过它 → 空（黑）格
_SEPARATORS = "-_:：|｜/／,，、.。·・"
_OPENERS = "([（【「『［"
_CLOSERS = ")]）】」』］"


class PillowMissing(RuntimeError):
    """没有 Pillow：无法识别图片内容。"""


def have_pillow() -> bool:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True


# ---- 名字 -------------------------------------------------------------------------------------------------------------------------

def is_trickplay_dir_name(name: str) -> bool:
    """``320 - 10x10``（小图宽 - 列数x行数；空格可有可无，x 大小写均可）。"""
    left, dash, right = name.partition("-")
    if not dash:
        return False
    width = left.strip()
    cols, x, rows = right.strip().lower().partition("x")
    return bool(x) and all(part.isascii() and part.isdigit() for part in (width, cols, rows)) \
        and 2 <= len(width) <= 4 and 1 <= len(cols) <= 2 and 1 <= len(rows) <= 2


def is_sheet_file_name(name: str) -> bool:
    """快速缩略图拼图的文件名：只有 1–3 位数字（``0.jpg``、``12.jpg``）。"""
    stem = os.path.splitext(name)[0]
    return 1 <= len(stem) <= 3 and stem.isascii() and stem.isdigit()


def _skip(text: str, index: int, chars: str) -> int:
    while index < len(text) and (text[index] in chars or text[index].isspace()):
        index += 1
    return index


def strip_leading_number(title: str, canonical_number: str) -> str:
    """去掉标题**开头**重复的本作品番号（``Fc2-Ppv 2213597 标题`` → ``标题``）。与 FFCC 1.0.0rc9 的
    ``fc2_organizer.planning.paths.strip_leading_number`` 规则相同（有测试核对）：只认 ``FC2`` + 可选 ``PPV`` + 与番号完全相同的整段数字
    （可被一对括号包住，后面跟分隔符）；别的番号、标题中间的番号都不动。"""
    digits = canonical_number.rsplit("-", 1)[-1]
    if not digits.isdigit():
        return title
    size = len(title)
    index = 1 if size and title[0] in _OPENERS else 0
    if title[index:index + 3].upper() != "FC2":
        return title
    index = _skip(title, index + 3, "-_")
    if title[index:index + 3].upper() == "PPV":
        index = _skip(title, index + 3, "-_")
    if title[index:index + len(digits)] != digits:
        return title
    index += len(digits)
    if index < size and (title[index].isdigit() or (title[index].isascii() and title[index].isalpha())):
        return title
    if index < size and title[index] in _CLOSERS:
        index += 1
    return title[_skip(title, index, _SEPARATORS):]


# ---- 图片内容 ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class SheetInfo:
    width: int
    height: int
    tile_width: int
    tile_height: int
    seam_v: float
    seam_h: float
    empty_tiles: int
    trailing_empty: int

    @property
    def folder_name(self) -> str:
        return f"{self.tile_width} - {GRID}x{GRID}"


def _mean_diff(gray, box_a, box_b) -> float:
    from PIL import ImageChops, ImageStat
    return ImageStat.Stat(ImageChops.difference(gray.crop(box_a), gray.crop(box_b))).mean[0]


def analyze_sheet(path: str) -> tuple[SheetInfo | None, str]:
    """``(信息, "")`` 是拼图；``(None, 原因)`` 不是（或读不了）。没有 Pillow → 抛 ``PillowMissing``。"""
    try:
        from PIL import Image
    except ImportError as error:
        raise PillowMissing("没有 Pillow") from error
    try:
        with Image.open(path) as image:
            width, height = image.size
            if width % GRID or height % GRID:
                return None, "尺寸不能被 10 整除"
            tile_w, tile_h = width // GRID, height // GRID
            if not 100 <= tile_w <= 1000 or not 1.0 <= tile_w / tile_h <= 2.6:
                return None, "小图尺寸 / 比例不像拼图"
            if width * height > MAX_PIXELS:
                return None, "图片太大"
            gray = image.convert("L")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        return None, f"无法读取图片：{error}"

    def mean(values):
        return sum(values) / len(values)

    seam_v = [_mean_diff(gray, (k * tile_w - 1, 0, k * tile_w, height), (k * tile_w, 0, k * tile_w + 1, height)) for k in range(1, GRID)]
    inner_v = [_mean_diff(gray, (k * tile_w + tile_w // 2 - 1, 0, k * tile_w + tile_w // 2, height),
                          (k * tile_w + tile_w // 2, 0, k * tile_w + tile_w // 2 + 1, height)) for k in range(GRID)]
    seam_h = [_mean_diff(gray, (0, k * tile_h - 1, width, k * tile_h), (0, k * tile_h, width, k * tile_h + 1)) for k in range(1, GRID)]
    inner_h = [_mean_diff(gray, (0, k * tile_h + tile_h // 2 - 1, width, k * tile_h + tile_h // 2),
                          (0, k * tile_h + tile_h // 2, width, k * tile_h + tile_h // 2 + 1)) for k in range(GRID)]
    ratio_v = mean(seam_v) / (mean(inner_v) + 0.05)
    ratio_h = mean(seam_h) / (mean(inner_h) + 0.05)
    if ratio_v < SEAM_MIN or ratio_h < SEAM_MIN:
        return None, f"没有拼接缝（比值 {ratio_v:.1f} / {ratio_h:.1f}，拼图应 ≥ {SEAM_MIN:g}）"
    flags = []
    for row in range(GRID):
        for col in range(GRID):
            tile = gray.crop((col * tile_w, row * tile_h, (col + 1) * tile_w, (row + 1) * tile_h))
            flags.append(tile.getextrema()[1] <= EMPTY_TILE_MAX)
    trailing = 0
    for flag in reversed(flags):
        if not flag:
            break
        trailing += 1
    return SheetInfo(width, height, tile_w, tile_h, ratio_v, ratio_h, sum(flags), trailing), ""


# ---- 影片：主名 / 次序 / 时长 ------------------------------------------------------------------------------------------------------
# 每部影片有自己的缩略图文件夹 ``<影片主名>.trickplay\320 - 10x10\``；多部影片（-cd1 / -cd2 …）的拼图不能混在一起。

def mp4_duration(path: str) -> float | None:
    """mp4 / m4v / mov 的时长（秒，读 moov/mvhd，只读几十个字节，不读影片本体）；别的格式或读不出来 → ``None``。"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as handle:
            position = 0
            while position + 8 <= size:
                handle.seek(position)
                head = handle.read(16)
                box_size, box_type = struct.unpack(">I4s", head[:8])
                header = 8
                if box_size == 1:
                    box_size, header = struct.unpack(">Q", head[8:16])[0], 16
                elif box_size == 0:
                    box_size = size - position
                if box_size < header:
                    return None
                if box_type == b"moov":
                    inner, end = position + header, min(position + box_size, size)
                    while inner + 8 <= end:
                        handle.seek(inner)
                        inner_size, inner_type = struct.unpack(">I4s", handle.read(8))
                        if inner_size < 8:
                            return None
                        if inner_type == b"mvhd":
                            body = handle.read(32)
                            if body[0] == 1:
                                scale, duration = struct.unpack(">IQ", body[20:32])
                            else:
                                scale, duration = struct.unpack(">II", body[12:20])
                            return duration / scale if scale else None
                        inner += inner_size
                    return None
                position += box_size
    except (OSError, struct.error, IndexError):
        return None
    return None


def expected_sheet_counts(duration: float | None) -> frozenset[int] | None:
    """按时长推算应有几张拼图（每 10 秒一格、每张 100 格；格数允许差 2，所以在边界上可能有两个候选）。时长未知 → ``None``。"""
    if not duration or duration <= 0:
        return None
    tiles = math.ceil(duration / TILE_SECONDS)
    per_sheet = GRID * GRID
    return frozenset(max(1, math.ceil(count / per_sheet)) for count in (tiles - 2, tiles, tiles + 2))


@dataclass(frozen=True)
class VideoInfo:
    name: str
    stem: str
    cd: int | None
    expected: frozenset[int] | None      # 按时长推算的拼图张数（读不出时长 → None）


def list_videos(work_dir: str, names: list[str] | None = None) -> list[VideoInfo]:
    """作品目录里的影片（只看这一层），按 ``-cd<N>`` 的数字排序（没有 -cd 的排在前面，再按文件名）。"""
    if names is None:
        try:
            names = os.listdir(work_dir)
        except OSError:
            return []
    videos = []
    for name in names:
        stem, extension = os.path.splitext(name)
        if extension.lower() not in VIDEO_EXTENSIONS or not os.path.isfile(os.path.join(work_dir, name)):
            continue
        match = _CD_RE.search(stem)
        duration = mp4_duration(os.path.join(work_dir, name)) if extension.lower() in (".mp4", ".m4v", ".mov") else None
        videos.append(VideoInfo(name, stem, int(match.group(1)) if match else None, expected_sheet_counts(duration)))
    return sorted(videos, key=lambda v: (v.cd if v.cd is not None else -1, v.name.casefold()))


def video_order_problem(videos: list[VideoInfo]) -> str:
    """多部影片时必须能确定先后（每部都有互不相同的 -cd<N>）；否则返回原因。"""
    if len(videos) > 1:
        cds = [v.cd for v in videos]
        if None in cds or len(set(cds)) != len(cds):
            return f"作品目录里有 {len(videos)} 部影片，但分不出 -cd1 / -cd2 的先后"
    return ""


# ---- 多部影片的拼图分段（-image<K> 形态） --------------------------------------------------------------------------------------------

def string_order(count: int) -> list[int]:
    """旧工具给一部影片的拼图编号的顺序（相对路径的字符串顺序：0,1,10,11,…,2,…）：第 p 个位置放原来的第 ``string_order(n)[p]`` 张。"""
    return sorted(range(count), key=str)


def split_sheets(partial: list[bool], expected: list[frozenset[int] | None]) -> tuple[list[int] | None, str]:
    """把按旧工具顺序排好的拼图（``partial[i]`` = 第 i 张后面有空格）分给 ``len(expected)`` 部影片，返回每部影片的拼图张数。

    每部影片自己的拼图按字符串顺序排（见 ``string_order``）；只有它的最后一张（原编号 n-1）可以有空格。能按影片时长推算张数时
    （``expected``）也要吻合。先严格按“空格位置”分；分不出时，对已知时长的影片放宽“空格位置”（时长更可靠，例如片头是黑场），
    仍然要求唯一解。时长与拼图张数怎么都对不上（例如播放器改过截图间隔）时，最后只按“空格位置”分，并在说明里提醒没能用时长核对。
    成功 → ``(张数列表, 提醒)``（提醒为空 = 时长也核对过）；解不唯一或无解 → ``(None, 原因)``，调用方不自动恢复。"""
    total, count = len(partial), len(expected)
    ambiguous = False
    for strict, use_expected in ((True, True), (False, True), (True, False)):
        limits = expected if use_expected else [None] * count

        @lru_cache(maxsize=None)
        def solve(index: int, start: int, strict: bool = strict, limits: tuple = tuple(limits)) -> tuple[tuple[int, ...], ...]:
            if index == count:
                return ((),) if start == total else ()
            found: list[tuple[int, ...]] = []
            known = limits[index]
            for size in range(1, total - start - (count - index - 1) + 1):
                if known is not None and size not in known:
                    continue
                if strict or known is None:
                    last = start + string_order(size).index(size - 1)
                    if any(partial[start + i] for i in range(size) if start + i != last):
                        continue
                for rest in solve(index + 1, start + size):
                    found.append((size,) + rest)
                    if len(found) >= 2:
                        return tuple(found)
            return tuple(found)

        if not use_expected and all(e is None for e in expected):
            break                                  # 第三轮和第一轮相同，不重复
        solutions = solve(0, 0)
        if len(solutions) == 1:
            return list(solutions[0]), ("" if use_expected else "没能用影片时长核对张数")
        ambiguous = ambiguous or len(solutions) > 1
    if ambiguous:
        return None, "分不出每部影片各有几张拼图"
    return None, "拼图的张数 / 先后顺序与影片对不上（前面的拼图里有大片空格，或和影片时长不符）"


def assign_groups(counts: list[int], videos: list[VideoInfo]) -> tuple[list[int] | None, str]:
    """把若干组拼图（每组 ``counts[i]`` 张，次序 = 旧工具 / 来源目录的排序）对应到作品目录里的影片，返回每组对应的影片序号。

    组数 = 影片数：按 -cd 先后一一对应（和 FFCC 给 -cd 编号的顺序一致）；能读出时长的影片还要核对张数，按次序不吻合而别的排法唯一吻合时才改用它。
    组数 < 影片数：只有张数核对后恰好一种排法才接受。组数 > 影片数、或无法确定 → ``(None, 原因)``。"""
    groups, total = len(counts), len(videos)
    if groups == 0 or groups > total:
        return None, f"有 {groups} 组缩略图，作品目录里只有 {total} 部影片"
    if groups == total == 1:
        return [0], ""                      # 一部影片、一组缩略图：没有歧义，不再用时长挑剔（播放器可能改过截图间隔）
    if total > 7:
        candidates = [tuple(range(total))] if groups == total else []
    else:
        candidates = list(itertools.permutations(range(total), groups))
    consistent = [c for c in candidates
                  if all(videos[v].expected is None or counts[g] in videos[v].expected for g, v in enumerate(c))]
    in_order = tuple(range(total))
    if groups == total and in_order in consistent:
        return list(in_order), ""
    if len(consistent) == 1:
        return list(consistent[0]), ""
    if len(consistent) > 1:
        return None, "分不出这些缩略图各属于哪一部影片"
    return None, "缩略图的张数与影片时长对不上"
