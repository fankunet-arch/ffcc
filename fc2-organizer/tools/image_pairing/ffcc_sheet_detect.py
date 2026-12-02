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

import os
from dataclasses import dataclass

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
