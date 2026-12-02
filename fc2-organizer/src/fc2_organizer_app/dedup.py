"""rc11（审核报告 A1 / A3 / B2）/ rc12（rc11 审计 P1-1、P2-2、P2-5）：同一番号的多个文件里，哪些是“同一部片的重复副本 / 另一个版本”，哪些是广告 / 样片。

只读（读文件头尾、必要时读全文算摘要、读缩略图；不移动任何文件）。移动由 ``archive`` 在整理成功之后做。

判定（保守：宁可留在原处让人确认，也不自动丢掉）：

* **逐字节相同**：先比大小，再比头 / 中 / 尾三小块的摘要，三块都相同才对整个文件算一次摘要（每个文件最多读一遍）——自动保留一份，其余是“重复副本”。
* **同一部片的不同版本**（rc12：``trickfp.compare`` 按时间对齐判为 ``version``：时长比 ≥ 0.95、全片 ≥ 7 个十分位画面一致）——
  自动保留最好的一份，其余是“重复副本”。分辨率 / 时长读不出时不比较，其余几份进“待确认”。
* **包含**（``contained``：一份是另一份的一部分，例如分段与完整版）——**永不归档**，全部照旧按先后编号整理，预览里提醒。
* 一致的格分布很广、但比例只有 3%–10%（``suspect``）——只提醒，不处理。
* 已写明分段序号的完整分段组（``-1/-2``、``-cd1/-cd2``）也比较；发现版本 / 包含关系时只提醒“疑似以前整理成假分段”。
* **保留哪一份**：能单独成片（没有分段后缀）→ 分辨率 → 平均码率 → 时长 → 文件大小 → 文件名顺序。
* **广告 / 样片**：文件名里没有番号、番号是借文件夹名确认的、并且时长短于 3 分钟 → “疑似广告 / 样片”，进“待确认”，不整理。
  读不出时长（或时长为 0）就不下结论。
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from fc2_organizer_app.mediainfo import read_media_info
from fc2_organizer_app.trickfp import VERSION_DURATION_RATIO, Relation, compare, fingerprint_for

__all__ = ["SideFile", "Resolution", "AD_MAX_SECONDS", "identical_clusters", "quality_key", "quality_known", "standalone",
           "is_suspected_ad", "resolve_group"]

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


def standalone(path: str) -> bool:
    """rc12（F2）：文件名里没有分段后缀（番号后紧跟的 ``-1`` / ``_2`` / ``-cd1``，或末尾的 ``-cd1`` / ``part2``），能单独成片。
    只剩一个带分段后缀的文件时整条会按“单独的分段”阻塞，所以它不能当“保留的那一份”。"""
    from fc2_organizer_app.multipart import segment_info, trailing_info
    name = os.path.basename(path)
    return segment_info(name) is None and trailing_info(name) is None


def quality_known(path: str) -> bool:
    """rc12（F8）：分辨率和时长都读得出来（才能比较哪个版本更好）。"""
    info = read_media_info(path)
    return bool(info is not None and info.pixels and info.duration_seconds)


def quality_key(path: str) -> tuple:
    """越大越好：能单独成片（rc12 F2：完整度优先）→ 分辨率 → 平均码率 → 时长 → 文件大小。读不出的项记 0。"""
    info = read_media_info(path)
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    whole = 1 if standalone(path) else 0
    if info is None:
        return (whole, 0, 0.0, 0.0, size)
    return (whole, info.pixels, info.bitrate, info.duration_seconds or 0.0, size)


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


def _duration(path: str) -> float | None:
    info = read_media_info(path)
    return info.duration_seconds if info is not None else None


def _relations(paths: list[str]) -> dict[tuple[str, str], Relation]:
    """每一对都有缩略图的文件之间的关系（``trickfp.compare``）；缩略图不足以下结论的对不在结果里。"""
    prints = {p: fingerprint_for(p) for p in paths}
    durations = {p: _duration(p) for p in paths}
    found: dict[tuple[str, str], Relation] = {}
    for i, a in enumerate(paths):
        for b in paths[i + 1:]:
            if prints[a] is None or prints[b] is None:
                continue
            relation = compare(prints[a], prints[b], duration_a=durations[a], duration_b=durations[b])
            if relation.kind is not None:
                found[(a, b)] = relation
    return found


def _pair_text(a: str, b: str, relation: Relation) -> str:
    short, long_ = (a, b) if relation.shorter == "a" else (b, a)
    if relation.kind == "version" or (relation.suspect and relation.duration_ratio >= VERSION_DURATION_RATIO):
        return f"{os.path.basename(a)} 与 {os.path.basename(b)} 像是同一部片的两个版本（{relation.describe()}）"
    return (f"{os.path.basename(short)} 的画面包含在 {os.path.basename(long_)} 之中，像是它的一段"
            f"（{relation.describe()}）")


def resolve_group(paths: list[str], order_key, explicit_parts) -> Resolution | None:
    """同一番号的 ≥ 2 个文件：去掉重复副本 / 另一个版本，返回 ``Resolution``。文件无法读取 → ``None``（整组照旧处理）。

    ``order_key``：文件名顺序键；``explicit_parts(paths)``：这些文件是否已经是带明确分段后缀、序号恰好 1..N 的完整分段组。

    rc12（rc11 审计 P1-1，F1 / F2 / F5 / F8）：
    * 只有 ``version``（时长相近、全片画面按时间对齐一致）才自动去重；保留能单独成片的那份（完整度优先），其次分辨率 / 码率。
      其中有文件读不出分辨率或时长（例如读不出的 MKV / TS）时不比较，其余几份进“待确认”。
    * ``contained``（一份是另一份的一部分，例如分段与完整版）**永不归档**：全部照旧按先后编号整理，并提醒。
    * 已写明分段序号的完整分段组也做比较：发现版本 / 包含关系时只提醒“疑似以前整理成假分段”，不改动任何文件。
    * 去重之后只剩一个带分段后缀的文件（会被当成“单独的分段”阻塞）时不去重，全部照旧整理并提醒。"""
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
    warnings: list[str] = []
    if len(remaining) < 2:
        return Resolution(remaining, sides, "")
    relations = _relations(remaining)
    if explicit_parts(remaining):
        flagged = [_pair_text(a, b, r) for (a, b), r in relations.items() if r.kind in ("version", "contained")]
        if flagged:
            warnings.append("疑似以前整理成假分段：" + "；".join(flagged[:3]) + ("……" if len(flagged) > 3 else "")
                            + "。没有自动处理（仍按分段整理），请确认")
        return Resolution(remaining, sides, "；".join(warnings))
    # 同一部片的不同版本（并查集）
    parent = {p: p for p in remaining}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for (a, b), relation in relations.items():
        if relation.kind == "version":
            parent[find(a)] = find(b)
    classes: dict[str, list[str]] = {}
    for p in remaining:
        classes.setdefault(find(p), []).append(p)
    version_sides: list[SideFile] = []
    for members in classes.values():
        if len(members) < 2:
            continue
        members = sorted(members, key=order_key)

        def best_relation(path: str) -> Relation:
            return max((r for pair, r in relations.items() if path in pair and r.kind == "version"),
                       key=lambda r: r.aligned)
        unknown = [p for p in members if not quality_known(p)]
        if unknown:
            keep = next((p for p in members if standalone(p)), members[0])
            for path in members:
                if path != keep:
                    version_sides.append(SideFile(
                        path, "hold",
                        f"疑似与 {os.path.basename(keep)} 是同一部片的不同版本（{best_relation(path).describe()}），"
                        f"但读不出 {'、'.join(os.path.basename(u) for u in unknown)} 的分辨率 / 时长，无法比较哪份更好；"
                        "没有自动判定，请确认", None))
            continue
        keep = _best(members, order_key)
        for path in members:
            if path != keep:
                version_sides.append(SideFile(
                    path, "duplicate",
                    f"与 {_describe(keep)} 是同一部片的不同版本（{best_relation(path).describe()}），"
                    "保留了能单独成片、分辨率 / 码率更高的那份", keep))
    after = [p for p in remaining if p not in {s.path for s in version_sides}]
    if version_sides and len(after) == 1 and not standalone(after[0]):
        warnings.append("同一部片的几个版本都带分段后缀，无法确定哪一份是完整作品：没有去重，全部照旧整理，请确认")
        version_sides = []
        after = remaining
    sides.extend(version_sides)
    remaining = after
    contained = [(a, b, r) for (a, b), r in relations.items() if r.kind == "contained" and a in remaining and b in remaining]
    if contained:
        warnings.append("；".join(_pair_text(a, b, r) for a, b, r in contained[:3]) + ("……" if len(contained) > 3 else "")
                        + "。没有归档任何文件（分段与完整版都照旧整理），请确认后自行删除多余的分段")
    suspects = [(a, b, r) for (a, b), r in relations.items() if r.suspect and a in remaining and b in remaining]
    if suspects:
        warnings.append("疑似：" + "；".join(_pair_text(a, b, r) for a, b, r in suspects[:3])
                        + "。画面一致的比例偏低，没有自动处理，请确认")
    if len(remaining) >= 2 and not relations:
        warnings.append(f"同一番号有 {len(remaining)} 个内容不同的文件，没有可比对的缩略图，无法确认它们是不是同一部片的不同版本；"
                        "已按先后编号整理，请确认")
    return Resolution(remaining, sides, "；".join(warnings))
