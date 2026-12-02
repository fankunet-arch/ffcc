"""rc11 / rc12 / rc13：同一番号的多个文件里，哪些进媒体库、哪些是重复副本、哪些要人确认。

只读（读文件头尾、必要时读全文算摘要、读缩略图；不移动任何文件）。移动由 ``archive`` 在整理之后做。

rc13（rc12 审核 P1 R12-01，《FFCC rc13 修复任务卡》）：验收看的是媒体库里最后的结果——

1. 一个番号在库里只放一部完整的片。``-N`` / ``-cdN`` 编号只用于同一套分段；能单独成片的文件不和别的文件编进同一套。
2. 完整版优先：同一部片既有完整版又有分段时保留完整版，即使分段的分辨率更高。
3. 拿不准就整组进“待确认”，不按分段编号；原因里写清每个文件的时长、分辨率、大小和建议保留哪一份。

同号文件按下面的规则从上往下匹配（编号与任务卡一致；“长片”= 时长 ≥ 10 分钟；“版本 / 包含 / 不同片段”= ``trickfp.compare``）：

* R1 只有一个文件 → 正片。
* R2 逐字节相同 → 保留一份，其余进“重复”（保留的那份继承副本的缩略图）。
* R3 读不出时长 → 这个文件单独进“待确认”，其余继续；缩略图确认它是同一套里不同的一段时照旧作为分段（TC-06 4568698）。
  同号文件**都**读不出时长 → 没有可比的对象，照旧按分段编号并提醒（rc12 行为；偏离任务卡，见 RC13_REVIEW）。
* R6 / R7 长片之间缩略图确认是同一部片的版本：分辨率 / 码率最好的那份比最长的那份短不到 60 秒 → 保留它，其余进“重复”（R6）；
  短 60 秒以上 → 整组待确认（R7）。保留的那份带分段后缀、又不能证明是完整作品 → 整组待确认。
* R4 一个完整版 + 一套分段，每一段都包含在完整版里（缩略图太短判断不了的段，要求整套分段的时长合计是完整版的 90–105%）
  → 完整版作正片，整套分段进“重复”（“已有完整版”）。完整版可以是没有分段后缀的长片，也可以是带 ``-N`` 但包含了其余全部文件的长片
  （旧版 FFCC 可能把完整版改名成 ``-1`` / ``-0``）。
* R5 一个完整版 + 分段，但只有部分分段被判为包含，或分段时长合计是完整版的 90–105%（没有缩略图）→ 整组待确认。
  带分段后缀的长片时长等于其余 ≥ 2 个文件之和（±2%）也按 R5 处理（完整版混在分段里，例：4589371 ``-cd1``）。
* R8 两个长片分辨率不同（含横 / 竖屏）、时长比 ≥ 0.95，缩略图没有确认是版本（横竖屏不同的画面无法比较）→ 整组待确认。
  分辨率相同、时长完全一样（差 ≤ 1 秒）、缩略图不能区分 → 同样整组待确认（原则 3 的扩展，例：4588254 两段都是 5,607 秒）。
* R9 两套分段，两套合计时长相差 ≤ 2% 且缩略图确认是同一部片 → 保留分辨率高的一套，另一套进“重复”；R10 否则整组待确认。
* R11 一个完整版 + 不被它包含的短片（< 10 分钟）→ 完整版作正片，短片不参与编号（extras 子目录没有在 Jellyfin / Emby 上实测，
  按任务卡改为进“待确认”，原因里写明）。
* 原则 1 有 ≥ 2 个能单独成片的长片、有缩略图但不能确认它们是不同的片段（也不是版本）→ 整组待确认；
  长片之间完全没有缩略图可比 → 按任务卡备注走 R12 编号并提醒。
* R12 一套分段，没有完整版 → 套内按 ``-1 … -N`` 编号（两段分辨率相同、等长、缩略图不能区分时提醒）。

广告 / 样片（文件名里没有番号、借文件夹名、短于 3 分钟）在这之前已经分出去（``multipart.analyse``），规则不变。
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field

from fc2_organizer_app.mediainfo import read_media_info
from fc2_organizer_app.trickfp import Relation, compare, fingerprint_for

__all__ = ["SideFile", "Resolution", "AD_MAX_SECONDS", "LONG_SECONDS", "identical_clusters", "quality_key", "quality_known",
           "standalone", "is_suspected_ad", "resolve_group"]

AD_MAX_SECONDS = 180.0
LONG_SECONDS = 600.0                 # rc13：“长片”= 时长 ≥ 10 分钟
VERSION_LENGTH_SLACK = 60.0          # R6 / R7：保留的那份最多比最长的那份短 60 秒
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
    remaining: list[str]             # 进媒体库的文件：一部完整的片（1 个）或一套分段（按分段规则编号）
    sides: list[SideFile]
    warning: str = ""                # 照常整理、但需要人看一眼的提醒（显示在预览 / 结果里）
    hold_all: str = ""               # rc13：非空 = 整组进“待确认”，这是写进 原因.txt / 预览 / 结果的完整原因
    rule: str = ""                   # rc13：命中的规则（R1 … R12）
    complete: str | None = None      # rc13：带分段后缀、但已确认是完整版的那份（不按“单独的分段”阻塞）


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
    """rc12（F2）：文件名里没有分段后缀（番号后紧跟的 ``-1`` / ``_2`` / ``-cd1``，或末尾的 ``-cd1`` / ``part2``），能单独成片。"""
    from fc2_organizer_app.multipart import segment_info, trailing_info
    name = os.path.basename(path)
    return segment_info(name) is None and trailing_info(name) is None


def quality_known(path: str) -> bool:
    """rc12（F8）：分辨率和时长都读得出来（才能比较哪个版本更好）。"""
    info = read_media_info(path)
    return bool(info is not None and info.pixels and info.duration_seconds)


def quality_key(path: str) -> tuple:
    """越大越好：能单独成片 → 分辨率 → 平均码率 → 时长 → 文件大小。读不出的项记 0（逐字节相同的副本之间选哪份用）。"""
    info = read_media_info(path)
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    whole = 1 if standalone(path) else 0
    if info is None:
        return (whole, 0, 0.0, 0.0, size)
    return (whole, info.pixels, info.bitrate, info.duration_seconds or 0.0, size)


def is_suspected_ad(path: str, name_has_number: bool) -> bool:
    """文件名里没有番号（番号是借文件夹名确认的）且时长短于 3 分钟。读不出时长 → ``False``。"""
    if name_has_number:
        return False
    info = read_media_info(path)
    return bool(info and info.duration_seconds is not None and info.duration_seconds < AD_MAX_SECONDS)


# ---------------------------------------------------------------------------------------------------------------- rc13


@dataclass
class _Facts:
    path: str
    name: str
    size: int
    duration: float | None
    width: int | None
    height: int | None
    bitrate: float
    part_index: int | None = None    # 分段序号（没有分段后缀 → None）
    named_part: bool = False         # 文件名（按整组判断）带分段后缀

    @property
    def pixels(self) -> int:
        return (self.width or 0) * (self.height or 0)

    @property
    def dur(self) -> float:
        return self.duration or 0.0

    @property
    def long(self) -> bool:
        return self.dur >= LONG_SECONDS

    @property
    def landscape(self) -> bool:
        return (self.width or 0) >= (self.height or 0)

    def text(self) -> str:
        length = f"{self.duration:,.0f} 秒" if self.duration else "时长读不出"
        size = f"{self.width}×{self.height}" if self.pixels else "分辨率读不出"
        return f"{self.name}（{length}，{size}，{self.size / 1e6:,.0f} MB）"


def _facts(paths: list[str], segment_infos) -> dict[str, _Facts]:
    from fc2_organizer_app.multipart import trailing_info
    infos = dict(zip(paths, segment_infos(paths)))
    bare = {p: trailing_info(os.path.basename(p), bare=True) for p in paths}
    bare_ok = (all(b is not None for b in bare.values())
               and sorted(b[1] for b in bare.values()) == list(range(1, len(paths) + 1)))
    out: dict[str, _Facts] = {}
    for p in paths:
        info = read_media_info(p)
        try:
            size = os.path.getsize(p)
        except OSError:
            size = 0
        keyword = trailing_info(os.path.basename(p))
        index = keyword[1] if keyword else (bare[p][1] if bare_ok else (infos[p][1] if infos[p] else None))
        out[p] = _Facts(p, os.path.basename(p), size, info.duration_seconds if info else None,
                        info.width if info else None, info.height if info else None, info.bitrate if info else 0.0,
                        index, infos[p] is not None)
    return out


def _quality(f: _Facts) -> tuple:
    return (f.pixels, f.bitrate, f.dur, f.size)


def _files_text(facts: list[_Facts]) -> str:
    return "；".join(f.text() for f in facts)


def _hold(rule: str, why: str, facts: list[_Facts], suggestion: str) -> str:
    return f"整组待确认（{rule}：{why}）。文件：{_files_text(facts)}。建议：{suggestion}"


class _Group:
    """同号文件之间的关系（缩略图比较只做一次）。逐字节相同的副本被去掉后，留下的那份继承副本的缩略图。"""

    def __init__(self, facts: dict[str, _Facts], twins: dict[str, list[str]]):
        self.facts = facts
        prints = {}
        for path in facts:
            fp = fingerprint_for(path)
            for twin in twins.get(path, []):
                if fp is not None:
                    break
                fp = fingerprint_for(twin)
            prints[path] = fp
        self._rel: dict[tuple[str, str], Relation] = {}
        paths = list(facts)
        for i, a in enumerate(paths):
            for b in paths[i + 1:]:
                if prints[a] is None or prints[b] is None:
                    continue
                relation = compare(prints[a], prints[b], duration_a=facts[a].duration, duration_b=facts[b].duration)
                if relation.kind is not None:
                    self._rel[(a, b)] = relation
                    self._rel[(b, a)] = _swap(relation)

    def rel(self, a: str, b: str) -> Relation | None:
        return self._rel.get((a, b))

    def contained_in(self, small: str, big: str) -> bool:
        relation = self.rel(small, big)
        return relation is not None and relation.kind == "contained" and relation.shorter == "a"

    def different(self, a: str, b: str) -> bool:
        """缩略图确认是不同的片段（不是“疑似”）。"""
        relation = self.rel(a, b)
        return relation is not None and relation.kind == "segment" and not relation.suspect

    def version(self, a: str, b: str) -> bool:
        relation = self.rel(a, b)
        return relation is not None and relation.kind == "version"


def _swap(relation: Relation) -> Relation:
    from dataclasses import replace
    return replace(relation, shorter="b" if relation.shorter == "a" else "a")


def resolve_group(paths: list[str], order_key, segment_infos) -> Resolution | None:
    """同一番号的 ≥ 2 个文件（已去掉疑似广告）：按 rc13 规则 R1–R12 决定去向。文件无法读取 → ``None``（整组照旧处理）。

    ``order_key``：文件名顺序键；``segment_infos(paths)``：每个文件的分段信息（``multipart._segment_infos``）。"""
    clusters = identical_clusters(paths)
    if clusters is None:
        return None
    sides: list[SideFile] = []
    twins: dict[str, list[str]] = {}
    removed: set[str] = set()
    for cluster in clusters:                                    # R2
        ranked = sorted(cluster, key=order_key)
        keep = max(ranked, key=lambda p: (quality_key(p), fingerprint_for(p) is not None))
        twins[keep] = [p for p in ranked if p != keep]
        for path in cluster:
            if path != keep:
                sides.append(SideFile(path, "duplicate", f"与 {os.path.basename(keep)} 逐字节相同（R2 重复下载）", keep))
                removed.add(path)
    names = sorted((p for p in paths if p not in removed), key=order_key)
    if len(names) < 2:
        return Resolution(names, sides, "", "", "R2" if sides else "R1")
    facts = _facts(names, segment_infos)
    group = _Group(facts, twins)
    measurable = [p for p in names if facts[p].duration]
    warnings: list[str] = []
    # ---- R3
    if not measurable:
        # 没有可比的对象（同号文件都读不出时长）：照旧按 rc12 编号整理并提醒（偏离说明见 RC13_REVIEW：只影响镜像中的 4531773）
        return Resolution(names, sides, f"同号 {len(names)} 个文件都读不出时长，无法比较是不是同一部片：已按分段整理，请确认", "", "R12")
    if len(measurable) < len(names):
        for p in [p for p in names if not facts[p].duration]:
            others = [q for q in names if q != p]
            judged = [group.rel(p, q) for q in others if group.rel(p, q) is not None]
            if judged and all(group.different(p, q) for q in others if group.rel(p, q) is not None) and facts[p].named_part:
                continue                                    # 缩略图确认是同一套里不同的一段：照旧作为分段
            sides.append(SideFile(p, "hold",
                                  f"读不出时长（R3）：{facts[p].text()} 读不出时长，无法判断它和同号其它文件的关系，单独移进待确认，请确认；"
                                  "同号其余文件照常整理。建议：用播放器确认它能否正常播放、是不是完整版", None))
            names.remove(p)
        if len(names) == 1:
            return Resolution(names, sides, "", "", "R3")
    F = facts
    # ---- R6 / R7：缩略图确认是同一部片的版本（长片之间）
    parent = {p: p for p in names}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if F[a].long and F[b].long and group.version(a, b):
                parent[find(a)] = find(b)
    classes: dict[str, list[str]] = {}
    for p in names:
        classes.setdefault(find(p), []).append(p)
    version_sides: list[SideFile] = []
    for members in classes.values():
        if len(members) < 2:
            continue
        best = max(sorted(members, key=order_key), key=lambda p: _quality(F[p]))
        longest = max(members, key=lambda p: F[p].dur)
        if F[best].dur < F[longest].dur - VERSION_LENGTH_SLACK:
            diff = F[longest].dur - F[best].dur
            return Resolution(names, sides, "", _hold(
                "R7", f"{F[best].name} 与 {F[longest].name} 是同一部片的不同版本，但分辨率 / 码率最好的那份比最长的那份短 {diff:,.0f} 秒",
                [F[p] for p in names],
                f"先确认缺的 {diff:,.0f} 秒是不是片头 / 片尾（下载站常加约 100 秒的片头），再决定保留 {F[best].name}（画质更好）"
                f"还是 {F[longest].name}（更长）"), "R7")
        relation_text = lambda p: (group.rel(p, best).describe() if group.rel(p, best) else "缩略图确认")
        for p in members:
            if p != best:
                version_sides.append(SideFile(p, "duplicate",
                                              f"与 {F[best].text()} 是同一部片的不同版本（R6，{relation_text(p)}），"
                                              "保留分辨率 / 码率更好的那份", best))
    if version_sides:
        names = [p for p in names if p not in {s.path for s in version_sides}]
        if len(names) == 1 and F[names[0]].named_part:
            return Resolution(names + [s.path for s in version_sides], sides, "", _hold(
                "R6", "同一部片的几个版本都带分段后缀，无法确定保留的那份是不是完整作品",
                [F[p] for p in names + [s.path for s in version_sides]], "确认是完整作品后去掉分段后缀再整理"), "R6")
        sides.extend(version_sides)
        if len(names) == 1:
            return Resolution(names, sides, "", "", "R6")

    # ---- 完整版
    def status(full: str) -> tuple[list[str], float]:
        marks = []
        for q in names:
            if q == full:
                continue
            marks.append("c" if group.contained_in(q, full) else "x" if group.different(q, full) else "u")
        total = sum(F[q].dur for q in names if q != full)
        return marks, (total / F[full].dur if F[full].dur else 0.0)

    def covers(full: str) -> bool:
        marks, ratio = status(full)
        return bool(marks) and (all(m == "c" for m in marks) or ("c" in marks and "x" not in marks and 0.90 <= ratio <= 1.05))

    fulls = []
    for p in names:
        if not F[p].long or any(group.contained_in(p, q) for q in names if q != p):
            continue
        marks, _ratio = status(p)
        if not F[p].named_part:
            if marks and all(m == "x" for m in marks) and any(F[q].named_part or F[q].long for q in names if q != p):
                continue                                # 缩略图确认和其余每个文件（分段 / 长片）都是不同的片段 → 是一套分段的第 1 段
            fulls.append(p)
        elif covers(p):
            fulls.append(p)                             # 旧版改名成 -1 / -0 的完整版
    if len(fulls) == 1:
        full = fulls[0]
        others = [q for q in names if q != full]
        marks, ratio = status(full)
        if covers(full):                                # ---- R4
            for q in others:
                how = (group.rel(q, full).describe() if group.contained_in(q, full)
                       else f"太短，缩略图无法判断；整套分段合计是完整版时长的 {ratio:.0%}")
                sides.append(SideFile(q, "duplicate", f"已有完整版（R4）：{F[full].text()}；本文件是它的一段（{how}），整套分段移进重复",
                                      full))
            return Resolution([full], sides, "", "", "R4", full if F[full].named_part else None)
        if "c" in marks or 0.90 <= ratio <= 1.05:        # ---- R5
            why = (f"{F[full].name} 是完整版，但只有部分分段被判为包含在它里面" if "c" in marks
                   else f"{F[full].name} 是完整版，其余文件时长合计是它的 {ratio:.0%}，像是另一份分段，缩略图无法确认")
            return Resolution(names, sides, "", _hold("R5", why, [F[p] for p in names],
                                                      f"保留完整版 {F[full].name}，确认分段是同一部片后删除分段"), "R5")
    for p in names:                                    # ---- R5：完整版混在分段里（没有缩略图）
        others = [q for q in names if q != p]
        marks, ratio = status(p)
        if F[p].long and F[p].named_part and len(others) >= 2 and "x" not in marks and 0.98 <= ratio <= 1.02:
            return Resolution(names, sides, "", _hold(
                "R5", f"{F[p].name} 带分段后缀，但时长等于其余 {len(others)} 个文件之和（{ratio:.0%}），像是完整版和另一套分段混在一起",
                [F[q] for q in names], f"保留 {F[p].name}（像是完整版），确认后把其余文件移走"), "R5")
    # ---- R8
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if not (F[a].long and F[b].long):
                continue
            lo, hi = sorted((F[a].dur, F[b].dur))
            relation = group.rel(a, b)
            if F[a].pixels == F[b].pixels and (F[a].width, F[a].height) == (F[b].width, F[b].height):
                if hi - lo <= 1.0 and not group.different(a, b):
                    best = max((a, b), key=lambda p: _quality(F[p]))
                    return Resolution(names, sides, "", _hold(
                        "R8", f"{F[a].name} 与 {F[b].name} 分辨率相同、时长完全一样，缩略图不能区分，像是同一部片的两份",
                        [F[p] for p in names], f"保留码率更高的 {F[best].name}，确认后删除另一份"), "R8")
                continue
            unconfirmed = (relation is None or relation.suspect or F[a].landscape != F[b].landscape)
            if lo / hi >= 0.95 and unconfirmed and not group.version(a, b):
                best = max(names, key=lambda p: _quality(F[p]))
                return Resolution(names, sides, "", _hold(
                    "R8", f"{F[a].name} 与 {F[b].name} 分辨率不同、时长几乎一样（比 {lo / hi:.2f}），缩略图无法确认是不是同一部片的两个版本",
                    [F[p] for p in names], f"保留分辨率最高的 {F[best].name}，确认是同一部片后删除其余"), "R8")
    # ---- R9 / R10：两套分段
    indices = [F[p].part_index for p in names if F[p].part_index is not None]
    by_res: dict[tuple, list[str]] = {}
    for p in names:
        by_res.setdefault((F[p].width, F[p].height), []).append(p)
    if (len(indices) != len(set(indices)) and len(by_res) >= 2
            and all(len({F[p].part_index for p in s}) == len(s) and None not in {F[p].part_index for p in s}
                    for s in by_res.values())):
        sets = sorted(by_res.values(), key=lambda s: -F[s[0]].pixels)
        totals = [sum(F[p].dur for p in s) for s in sets]
        cross = any(group.version(a, b) or group.contained_in(a, b) or group.contained_in(b, a)
                    for a in sets[0] for b in sets[1]) if len(sets) == 2 else False
        gap = abs(totals[0] - totals[1]) / max(totals) if len(sets) == 2 and max(totals) else 1.0
        sets_text = "；".join(f"{F[s[0]].width}×{F[s[0]].height} 一套 {len(s)} 段合计 {t:,.0f} 秒" for s, t in zip(sets, totals))
        if len(sets) == 2 and gap <= 0.02 and cross:
            keep, other = sets
            for p in other:
                sides.append(SideFile(p, "duplicate", f"另一套分段（R9：{sets_text}，相差 {gap:.1%}，缩略图确认是同一部片），"
                                      f"保留分辨率更高的一套", sorted(keep, key=lambda q: F[q].part_index)[0]))
            return Resolution(sorted(keep, key=lambda q: F[q].part_index), sides, "", "", "R9")
        why = f"有两套分段（{sets_text}）" + (f"，两套合计相差 {gap:.0%}" if gap > 0.02 else "，缩略图不能确认是同一部片")
        return Resolution(names, sides, "", _hold("R10", why, [F[p] for p in names], "保留分辨率高、完整的那一套，确认后删除另一套"),
                          "R10")
    # ---- R11：完整版 + 不被它包含的短片
    if len(fulls) == 1:
        full = fulls[0]
        others = [q for q in names if q != full]
        if all(not F[q].long and not group.contained_in(q, full) for q in others):
            for q in others:
                sides.append(SideFile(q, "hold",
                                      f"附加短片（R11）：{F[q].text()} 不到 10 分钟，不在完整版 {F[full].name} 之中，不参与分段编号。"
                                      "extras 子目录没有在 Jellyfin / Emby 上实测，本版本先移进待确认。"
                                      "建议：确认是花絮 / おまけ 后放进作品目录的 extras 子目录", None))
            return Resolution([full], sides, "", "", "R11", full if F[full].named_part else None)
    # ---- 原则 1：几个能单独成片的长片，缩略图不能确认是不同的片段
    long_files = [p for p in names if F[p].long]
    judged = any(group.rel(a, b) is not None for i, a in enumerate(long_files) for b in long_files[i + 1:])
    if judged and (len(fulls) >= 2 or (len(fulls) == 1 and len(long_files) >= 2)):
        longest = max(fulls, key=lambda p: F[p].dur)
        return Resolution(names, sides, "", _hold(
            "原则 1", f"有 {sum(1 for p in names if F[p].long)} 个长片，其中能单独成片的 "
                      f"{'、'.join(F[p].name for p in fulls)} 不能确认和其它文件是同一部片的不同片段",
            [F[p] for p in names], f"保留 {F[longest].name}（最长），确认其余文件是什么后再处理"), "原则 1")
    # ---- R12
    if not any(group.rel(a, b) is not None for i, a in enumerate(names) for b in names[i + 1:]):
        # 任务卡备注：没有缩略图、又不属于 R5 / R8 的组 → R12 编号（rc12 的提醒文字不变）
        warnings.append(f"同一番号有 {len(names)} 个内容不同的文件，没有可比对的缩略图，无法确认它们是不是同一部片的不同版本；"
                        "已按先后编号整理，请确认")
    suspects = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]
                if group.rel(a, b) is not None and group.rel(a, b).suspect]
    if suspects:
        warnings.append("疑似：" + "；".join(f"{F[a].name} 与 {F[b].name}：{group.rel(a, b).describe()}" for a, b in suspects[:3])
                        + "。画面一致的比例偏低，已按分段整理，请确认")
    if (len(names) == 2 and all(F[p].long for p in names) and (F[names[0]].width, F[names[0]].height)
            == (F[names[1]].width, F[names[1]].height) and min(F[p].dur for p in names) / max(F[p].dur for p in names) >= 0.95
            and not group.different(*names)):
        warnings.append(f"{F[names[0]].name} 与 {F[names[1]].name} 分辨率相同、时长几乎一样，缩略图不能确认是不同的两段："
                        "已按分段整理，请确认")
    return Resolution(names, sides, "；".join(warnings), "", "R12")
