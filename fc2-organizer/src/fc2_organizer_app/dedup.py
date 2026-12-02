"""rc11（审核报告 A1 / A3 / B2）：同一番号的多个文件里，哪些是“同一部片的重复副本 / 另一个版本”，哪些是广告 / 样片。

只读（读文件头尾、必要时读全文算摘要、读缩略图；不移动任何文件）。移动由 ``archive`` 在整理成功之后做。

判定（保守：宁可留在原处让人确认，也不自动丢掉）：

* **逐字节相同**：先比大小，再比头 / 中 / 尾三小块的摘要，三块都相同才对整个文件算一次摘要（每个文件最多读一遍）——自动保留一份，其余是“重复副本”。
* **同一部片的不同版本**：播放器缩略图画面一致的比例 ≥ 15%（且有信息的格数 ≥ 100，见 ``trickfp``）——自动保留最好的一份，其余是“重复副本”。
  8%–15%：**疑似重复**，质量较低的那份进“待确认”，不自动判定。< 8%：当作真分段（照常按分段规则整理）。
  已经有明确分段后缀的完整分段组（``-1/-2``、``-cd1/-cd2``）不做画面比较——写明了是第几段。
* **保留哪一份**：分辨率 → 平均码率 → 时长（长的往往是完整版）→ 文件大小 → 文件名顺序。读不出分辨率 / 时长（非 MP4 / MOV）时只比文件大小。
* **广告 / 样片**：文件名里没有番号、番号是借文件夹名确认的、并且时长短于 3 分钟 → “疑似广告 / 样片”，进“待确认”，不整理。
  读不出时长（非 MP4 / MOV）就不下结论。
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from fc2_organizer_app.mediainfo import read_media_info
from fc2_organizer_app.trickfp import MAYBE_RATIO, SAME_FILM_RATIO, fingerprint_for, similarity

__all__ = ["SideFile", "Resolution", "AD_MAX_SECONDS", "identical_clusters", "quality_key", "is_suspected_ad", "resolve_group"]

AD_MAX_SECONDS = 180.0
_BLOCK = 1 << 20
_PROBE = 64 * 1024


@dataclass(frozen=True, slots=True)
class SideFile:
    """不交给 P4 的同号文件：``category`` = ``duplicate``（重复副本）/ ``hold``（待确认）。"""
    path: str
    category: str
    reason: str
    kept: str | None = None          # 保留的那份（重复副本才有）


@dataclass(frozen=True, slots=True)
class Resolution:
    remaining: list[str]             # 继续按分段规则处理的文件
    sides: list[SideFile]
    warning: str = ""                # 没有缩略图可核对时的提醒


def _probe_signature(path: str, size: int) -> bytes | None:
    """头 / 中 / 尾各 64 KiB 的摘要；读不出返回 ``None``。"""
    digest = hashlib.blake2b(digest_size=16)
    try:
        with open(path, "rb") as handle:
            for offset in (0, max(0, size // 2 - _PROBE // 2), max(0, size - _PROBE)):
                handle.seek(offset)
                digest.update(handle.read(_PROBE))
    except OSError:
        return None
    return digest.digest()


def _full_digest(path: str) -> bytes | None:
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(_BLOCK), b""):
                digest.update(block)
    except OSError:
        return None
    return digest.digest()


def identical_clusters(paths: list[str]) -> list[list[str]] | None:
    """逐字节相同的文件簇（只含 ≥ 2 个的簇）；任一文件无法读取 → ``None``。每个文件最多完整读一遍。"""
    sizes: dict[int, list[str]] = {}
    for path in paths:
        try:
            sizes.setdefault(os.path.getsize(path), []).append(path)
        except OSError:
            return None
    clusters: list[list[str]] = []
    for size, same in sizes.items():
        if len(same) < 2:
            continue
        by_probe: dict[bytes, list[str]] = {}
        for path in same:
            signature = _probe_signature(path, size)
            if signature is None:
                return None
            by_probe.setdefault(signature, []).append(path)
        for group in by_probe.values():
            if len(group) < 2:
                continue
            by_digest: dict[bytes, list[str]] = {}
            for path in group:
                digest = _full_digest(path)
                if digest is None:
                    return None
                by_digest.setdefault(digest, []).append(path)
            clusters.extend(c for c in by_digest.values() if len(c) >= 2)
    return clusters


def quality_key(path: str) -> tuple:
    """越大越好：分辨率、平均码率、时长、文件大小。读不出的项记 0。"""
    info = read_media_info(path)
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    if info is None:
        return (0, 0.0, 0.0, size)
    return (info.pixels, info.bitrate, info.duration_seconds or 0.0, size)


def _best(paths: list[str], order_key) -> str:
    """质量最好的一份；质量相同取文件名顺序靠前的。"""
    ranked = sorted(paths, key=order_key)
    return max(ranked, key=quality_key)       # max 在并列时取第一个（即文件名顺序靠前的）


def is_suspected_ad(path: str, name_has_number: bool) -> bool:
    """文件名里没有番号（番号是借文件夹名确认的）且时长短于 3 分钟。读不出时长 → ``False``。"""
    if name_has_number:
        return False
    info = read_media_info(path)
    return bool(info and info.duration_seconds is not None and info.duration_seconds < AD_MAX_SECONDS)


def _describe(kept: str) -> str:
    info = read_media_info(kept)
    if info is None or not info.pixels:
        return os.path.basename(kept)
    return f"{os.path.basename(kept)}（{info.width}×{info.height}）"


def resolve_group(paths: list[str], order_key, explicit_parts) -> Resolution | None:
    """同一番号的 ≥ 2 个文件：去掉重复副本 / 另一个版本，返回 ``Resolution``。文件无法读取 → ``None``（整组照旧处理）。

    ``order_key``：文件名顺序键；``explicit_parts(paths)``：这些文件是否已经是带明确分段后缀、序号恰好 1..N 的完整分段组。"""
    clusters = identical_clusters(paths)
    if clusters is None:
        return None
    sides: list[SideFile] = []
    removed: set[str] = set()
    for cluster in clusters:
        keep = _best(cluster, order_key)
        for path in cluster:
            if path != keep:
                sides.append(SideFile(path, "duplicate", f"与 {_describe(keep)} 逐字节相同（重复下载）", keep))
                removed.add(path)
    remaining = [p for p in paths if p not in removed]
    warning = ""
    if len(remaining) >= 2 and not explicit_parts(remaining):
        prints = {p: fingerprint_for(p) for p in remaining}
        same: list[tuple[str, str, float]] = []
        maybe: list[tuple[str, str, float]] = []
        comparable = False
        for i, a in enumerate(remaining):
            for b in remaining[i + 1:]:
                fa, fb = prints[a], prints[b]
                result = similarity(fa, fb) if fa is not None and fb is not None else None
                if result is None:
                    continue
                comparable = True
                ratio = result[0]
                if ratio >= SAME_FILM_RATIO:
                    same.append((a, b, ratio))
                elif ratio >= MAYBE_RATIO:
                    maybe.append((a, b, ratio))
        # 同一部片的类（并查集）
        parent = {p: p for p in remaining}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for a, b, _ratio in same:
            parent[find(a)] = find(b)
        classes: dict[str, list[str]] = {}
        for p in remaining:
            classes.setdefault(find(p), []).append(p)
        ratios = {frozenset((a, b)): r for a, b, r in same}
        for members in classes.values():
            if len(members) < 2:
                continue
            keep = _best(members, order_key)
            for path in members:
                if path != keep:
                    best_ratio = max(r for pair, r in ratios.items() if path in pair)
                    sides.append(SideFile(path, "duplicate",
                                          f"与 {_describe(keep)} 是同一部片的不同版本（缩略图画面一致 {best_ratio:.0%}），保留了分辨率 / 码率更高的",
                                          keep))
                    removed.add(path)
        remaining = [p for p in remaining if p not in removed]
        for a, b, ratio in maybe:
            if a in removed or b in removed or a not in remaining or b not in remaining:
                continue
            weaker = a if quality_key(a) < quality_key(b) else b
            if weaker in remaining and len(remaining) >= 2:
                sides.append(SideFile(weaker, "hold",
                                      f"疑似与 {os.path.basename(b if weaker == a else a)} 是同一部片的不同版本"
                                      f"（缩略图画面一致 {ratio:.0%}，不足以自动判定），请确认", None))
                remaining.remove(weaker)
        if len(remaining) >= 2 and not comparable:
            warning = (f"同一番号有 {len(remaining)} 个内容不同的文件，没有可比对的缩略图，无法确认它们是不是同一部片的不同版本；"
                       "已按先后编号整理，请确认")
    return Resolution(remaining, sides, warning)
