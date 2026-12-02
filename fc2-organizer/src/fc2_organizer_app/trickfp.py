"""rc11 / rc12（审核报告 A1、rc11 审计 P1-1）：用播放器已经生成的快速缩略图（``<影片主名>.trickplay\\<宽> - <列>x<行>\\N.jpg``，
每格默认 10 秒）做“画面指纹”，判断同一番号的两个文件是什么关系。

每格缩成 9×8 灰度图，取相邻像素的大小关系得到 64 位 dHash；反差太低的格（黑场、片头卡）不参与比较。

rc12 改为**按时间对齐**比较（rc11 拿一方的每一格去对方任意位置找相近的一格，分段与它所在的完整版、真分段之间的片头片尾和
固定机位都会得到 27–90% 的高分，见 rc11 审计报告）：

1. 两边各去掉首尾 ``EDGE_SECONDS``（3 分钟，片头 / 片尾 / 广告卡）；
2. 找最佳时间偏移（用 dHash 分段索引找出候选偏移，再逐个偏移精确计数，取一致格数最多的偏移）；
   两边缩略图间隔不同时（例如 10 秒与 12 秒，间隔 = 时长 / 格数），先换算到同一个时间网格上；
3. 在这个偏移下统计：一致的比例、一致的格落在**较短者**的哪几个十分位、双方各有多少被重叠覆盖、时长比。

一对文件分三类（阈值由 rc11 审计镜像上的真实样本校准，见 ``docs/review/RC12_F1_CALIBRATION.md`` 与 tests/app_rc12）：

* ``version``（同一部片的不同版本）：时长比 ≥ 0.95，且一致的格分布在较短者 ≥ 7 个十分位，一致比例 ≥ 10%；
* ``contained``（较短者是较长者的一部分，例如分段与完整版）：时长比 < 0.95，较短者 ≥ 7 个十分位有一致，一致比例 ≥ 10%；
* ``segment``（其余：真分段、不同的片）；其中一致的格分布 ≥ 7 个十分位、但比例只有 3%–10% 的标记 ``suspect``（只提醒，不处理）。
* ``None``：缩略图不足以下结论（较短者去掉首尾后不足 ``MIN_CORE`` 格，或任何偏移下可比较的格不足 ``MIN_OVERLAP``）。

只读缩略图（每部几百 KB），不读视频本体；没有 Pillow / 没有缩略图 / 读不出 → ``fingerprint_for`` 返回 ``None``。
"""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass

__all__ = ["Fingerprint", "Relation", "fingerprint_for", "compare", "MAX_DISTANCE", "EDGE_SECONDS", "MIN_CORE",
           "MIN_OVERLAP", "VERSION_DURATION_RATIO", "SPREAD_DECILES", "MIN_ALIGNED", "SUSPECT_ALIGNED", "TILE_SECONDS"]

MAX_DISTANCE = 6            # 64 位 dHash 中允许的不同位数
MIN_CONTRAST = 8.0          # 灰度标准差低于它的格（黑场 / 纯色卡）不参与比较
MAX_SHEETS = 60             # 每部片最多读这么多张拼图（10 小时）
TILE_SECONDS = 10.0         # 读不出时长时假定的每格秒数（Jellyfin 默认间隔）
EDGE_SECONDS = 180.0        # 首尾各去掉 3 分钟
MIN_CORE = 30               # 较短者去掉首尾后至少这么多格（约 5 分钟）才下结论
MIN_OVERLAP = 30            # 最佳偏移下至少比较这么多格
VERSION_DURATION_RATIO = 0.95
SPREAD_DECILES = 7          # 一致的格至少分布在较短者的 7 个十分位
MIN_ALIGNED = 0.10          # 一致比例下限（校准：真版本 ≥ 13%，分段对完整版 ≥ 14%）
SUSPECT_ALIGNED = 0.03      # 分布很广但比例在 3%–10% 之间：只提醒“疑似”（例如 4588428 为 10%、4595758 为 4%）
_CANDIDATE_OFFSETS = 12
_FOLDER_RE = re.compile(r"\A\s*([0-9]{2,4})\s*-\s*([0-9]{1,2})x([0-9]{1,2})\s*\Z")
# 64 位分成 7 段：汉明距离 ≤ 6 时至少有一段完全相同（抽屉原理），用来快速找候选偏移
_BANDS = ((0, 10), (10, 19), (19, 28), (28, 37), (37, 46), (46, 55), (55, 64))


@dataclass(frozen=True, slots=True)
class Fingerprint:
    frames: tuple[tuple[int, int], ...]      # (格序号 = 第几个间隔, 64 位 dHash)，只含有信息的格
    total_frames: int                        # 拼图里全部非空的格数
    length: int = 0                          # 最后一个非空格的序号 + 1（影片的格数长度）

    @property
    def usable(self) -> int:
        return len(self.frames)

    @property
    def span(self) -> int:
        return self.length or ((self.frames[-1][0] + 1) if self.frames else 0)


@dataclass(frozen=True, slots=True)
class Relation:
    kind: str | None             # "version" / "contained" / "segment"；None = 信息不足
    aligned: float = 0.0         # 最佳偏移下一致的比例
    offset: int = 0              # 最佳偏移（格；b 的序号 = a 的序号 + offset）
    compared: int = 0            # 最佳偏移下比较的格数
    hits: int = 0
    deciles: int = 0             # 一致的格落在较短者的几个十分位
    duration_ratio: float = 0.0  # 较短 / 较长
    cover_short: float = 0.0     # 较短者（去掉首尾后）被重叠覆盖的比例
    cover_long: float = 0.0      # 较长者（去掉首尾后）被重叠覆盖的比例
    shorter: str = "a"           # "a" / "b"
    suspect: bool = False        # segment 但一致的格分布很广（比例偏低）：只提醒“疑似”，不自动处理

    def describe(self) -> str:
        return (f"按时间对齐一致 {self.aligned:.0%}，分布在较短者 {self.deciles}/10 段，时长比 {self.duration_ratio:.2f}，"
                f"较短者被覆盖 {self.cover_short:.0%}、较长者被覆盖 {self.cover_long:.0%}")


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
    last = -1
    per_sheet = columns * rows
    for index, name in sheets[:MAX_SHEETS]:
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
                    position = index * per_sheet + slot
                    last = max(last, position)
                    if contrast >= MIN_CONTRAST:
                        frames.append((position, bits))
        except (OSError, ValueError):
            return None
    return Fingerprint(tuple(frames), total, last + 1)


def _interval(fp: Fingerprint, duration: float | None) -> float:
    """每格秒数：影片时长 / 格数（接近整秒时取整秒）；读不出时长时用 ``TILE_SECONDS``。"""
    if duration and duration > 0 and fp.span > 0:
        step = max(1.0, min(60.0, duration / fp.span))
        whole = round(step)
        return float(whole) if abs(step - whole) <= 0.02 * whole else step
    return TILE_SECONDS


def _regrid(fp: Fingerprint, step: float, grid: float) -> tuple[dict[int, int], int]:
    """把指纹换算到每格 ``grid`` 秒的时间网格上（两边缩略图间隔不同时，例如 10 秒与 12 秒）。返回 ``(序号 → dHash, 格数)``。"""
    if abs(step - grid) < 1e-9:
        return dict(fp.frames), fp.span
    frames: dict[int, int] = {}
    for i, bits in fp.frames:
        frames.setdefault(round(i * step / grid), bits)
    return frames, max(1, round(fp.span * step / grid))


def _band_index(frames: dict[int, int]) -> list[dict[int, list[int]]]:
    index: list[dict[int, list[int]]] = [{} for _ in _BANDS]
    for j, bits in frames.items():
        for k, (lo, hi) in enumerate(_BANDS):
            index[k].setdefault((bits >> lo) & ((1 << (hi - lo)) - 1), []).append(j)
    return index


def _align(frames_a: dict[int, int], span_a: int, frames_b: dict[int, int], span_b: int, grid: float, shorter: str):
    """在一个时间网格上找最佳偏移。返回 ``(一致格数, 比例, 偏移, 比较格数, 十分位数, 较短者覆盖, 较长者覆盖)``；
    可比较的格不足 → ``None``；没有任何候选偏移 → 全 0 的结果。"""
    edge = round(EDGE_SECONDS / grid)
    range_a, range_b = (edge, span_a - edge), (edge, span_b - edge)
    core_a = {i: x for i, x in frames_a.items() if range_a[0] <= i < range_a[1]}
    core_b = {i: x for i, x in frames_b.items() if range_b[0] <= i < range_b[1]}
    short_range = range_a if shorter == "a" else range_b
    long_range = range_b if shorter == "a" else range_a
    min_core = max(1, round(MIN_CORE * TILE_SECONDS / grid))
    min_overlap = max(1, round(MIN_OVERLAP * TILE_SECONDS / grid))
    if short_range[1] - short_range[0] < min_core or len(core_a) < min_overlap or len(core_b) < min_overlap:
        return None
    # 候选偏移：至少有一段 dHash 相同、且汉明距离 ≤ MAX_DISTANCE 的格对
    index = _band_index(core_b)
    votes: Counter[int] = Counter()
    for i, x in core_a.items():
        seen: set[int] = set()
        for k, (lo, hi) in enumerate(_BANDS):
            for j in index[k].get((x >> lo) & ((1 << (hi - lo)) - 1), ()):
                if j not in seen:
                    seen.add(j)
                    if (x ^ core_b[j]).bit_count() <= MAX_DISTANCE:
                        votes[j - i] += 1
    best = None
    for offset, _count in votes.most_common(_CANDIDATE_OFFSETS):
        compared = 0
        hits: list[int] = []
        for i, x in core_a.items():
            y = core_b.get(i + offset)
            if y is None:
                continue
            compared += 1
            if (x ^ y).bit_count() <= MAX_DISTANCE:
                hits.append(i)
        if compared < min_overlap:
            continue
        candidate = (len(hits), len(hits) / compared, offset, compared, hits)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    if best is None:
        return (0, 0.0, 0, 0, 0, 0.0, 0.0)
    count, aligned, offset, compared, hits = best
    # 一致的格落在较短者的哪几个十分位（较短者坐标：a 的序号，或 a 的序号 + 偏移）
    lo, hi = short_range
    width = max(1, hi - lo)
    positions = hits if shorter == "a" else [i + offset for i in hits]
    deciles = len({min(9, max(0, (p - lo) * 10 // width)) for p in positions})
    # 重叠覆盖：在 a 坐标下两段核心区间的交集
    b_in_a = (range_b[0] - offset, range_b[1] - offset)
    overlap = max(0, min(range_a[1], b_in_a[1]) - max(range_a[0], b_in_a[0]))
    cover_short = min(1.0, overlap / max(1, short_range[1] - short_range[0]))
    cover_long = min(1.0, overlap / max(1, long_range[1] - long_range[0]))
    return (count, aligned, offset, compared, deciles, cover_short, cover_long)


def compare(a: Fingerprint, b: Fingerprint, *, duration_a: float | None = None,
            duration_b: float | None = None) -> Relation:
    """两个指纹的关系（见模块说明）。``duration_*``：影片时长（秒），读不出时传 ``None``。

    时长比优先用两边的影片时长（缩略图可能没生成完，格数会偏少）；只有一边或两边读不出时长时才用缩略图格数。
    对齐先在“时长 / 格数”推算出的同一时间网格上做；两边推算的间隔不同时，再按两边都是 ``TILE_SECONDS``（缩略图没生成完）
    试一次，取一致格数多的那个。"""
    if a is None or b is None:
        return Relation(None)
    step_a, step_b = _interval(a, duration_a), _interval(b, duration_b)
    if duration_a and duration_a > 0 and duration_b and duration_b > 0:
        len_a, len_b = duration_a, duration_b
    else:
        len_a, len_b = a.span * TILE_SECONDS, b.span * TILE_SECONDS
    if len_a <= 0 or len_b <= 0:
        return Relation(None)
    duration_ratio = min(len_a, len_b) / max(len_a, len_b)
    shorter = "a" if len_a <= len_b else "b"
    grids = [max(step_a, step_b)]
    if abs(step_a - step_b) > 1e-9:
        grids.append(None)                           # 原始序号（两边都按 TILE_SECONDS）
    best = None
    for grid in grids:
        if grid is None:
            fa, sa, fb, sb, g = dict(a.frames), a.span, dict(b.frames), b.span, TILE_SECONDS
        else:
            (fa, sa), (fb, sb), g = _regrid(a, step_a, grid), _regrid(b, step_b, grid), grid
        result = _align(fa, sa, fb, sb, g, shorter)
        if result is not None and (best is None or result[:2] > best[:2]):
            best = result
    if best is None:
        return Relation(None, duration_ratio=duration_ratio, shorter=shorter)
    count, aligned, offset, compared, deciles, cover_short, cover_long = best
    spread = deciles >= SPREAD_DECILES
    if spread and aligned >= MIN_ALIGNED:
        kind = "version" if duration_ratio >= VERSION_DURATION_RATIO else "contained"
    else:
        kind = "segment"
    suspect = kind == "segment" and spread and aligned >= SUSPECT_ALIGNED
    return Relation(kind, aligned, offset, compared, count, deciles, duration_ratio, cover_short, cover_long,
                    shorter, suspect)
