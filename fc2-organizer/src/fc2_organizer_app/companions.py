"""关联文件（字幕）：保守归属 + 复用 P4 执行器的同一个传输原语搬运（EL-007；Phase 7 设计见 docs/P7_ORGANIZE_DESIGN.md）。

归属规则（只在能唯一确定时归属，绝不猜测）：
* 只看视频源文件**所在目录**（不递归）中的、扩展名属于 ``SUBTITLE_EXTENSIONS`` 的常规文件（链接 / 特殊文件被 P4 ``snapshot`` 拒绝）；
* 字幕文件名必须是 ``<视频主名><后缀>``，后缀是 ``.<ext>`` 或 ``.<语言等标记>.<ext>``（大小写不敏感比较主名）；
  rc3：标记必须由白名单内的记号组成（语言代码 ``zh`` / ``chs`` / ``zh-CN``、``forced`` / ``sdh`` 等、两位以内的数字、
  “简体 / 繁体 / 中字 / 双语”等中文标记，最多 4 段）；不符合者不归属，报告“标记无法识别”；
* 同一字幕能匹配多个视频时取**主名最长**者；主名最长者不唯一（例如 ``a.mp4`` 与 ``a.mkv``）⇒ **不归属**，报告为歧义；
  rc3：竞争者是目录中**全部**常见视频文件（不只是本批条目）；最长者是不在本批的视频 ⇒ 不归属并报告原因；
* 目标名 = 目标媒体文件的主名 + 原后缀（保留 ``.zh.srt`` 这类语言标记）。

执行（只在该影片 P4 执行结果为 SUCCESS 之后）：
* 重新 ``snapshot`` 源字幕，与预览时记录的身份（设备 / inode / 大小 / mtime）比较，不同 ⇒ ``SKIPPED_CHANGED``；
* 目标已存在（任何类型）⇒ ``CONFLICT``，绝不覆盖；
* 否则调用 ``fc2_organizer.execution.transfer.transfer_media``（与视频完全相同的 U2 代码路径：O_EXCL 临时文件、fsync、
  不覆盖发布、发布后校验、校验通过才删除源；跨卷 EXDEV 自动回退为复制）。

本模块不新建执行系统；它只为传输原语提供它读取的三个计划属性（``source_path`` / ``target_directory`` /
``target_media_path``），见 ``transfer._Context``。
"""

from __future__ import annotations

import errno
import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePath

from fc2_organizer.execution import EntryIdentity, EntryType, TransferMode
from fc2_organizer.execution import _fs
from fc2_organizer.execution.models import same_identity
from fc2_organizer.execution.transfer import ResumePhase, transfer_media
from fc2_organizer.planning import PlannedPath

__all__ = [
    "SUBTITLE_EXTENSIONS",
    "CompanionStatus",
    "CompanionPlan",
    "CompanionOutcome",
    "CompanionScan",
    "scan_companions",
    "find_companions",
    "plan_companions",
    "plan_transfer",
    "move_companion",
]

SUBTITLE_EXTENSIONS = frozenset({".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".sup", ".smi"})
MAX_MIDDLE_LENGTH = 32  # ".zh", ".chs", ".en.forced" ...：语言等标记的长度上限，防止误把别的作品名当作后缀


class CompanionStatus(Enum):
    PLANNED = "planned"
    MOVED = "moved"
    CONFLICT = "conflict"
    SKIPPED_CHANGED = "skipped_changed"
    SKIPPED_FILM_NOT_DONE = "skipped_film_not_done"
    PUBLISHED_SOURCE_KEPT = "published_source_kept"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class CompanionPlan:
    item_index: int
    source_path: str
    target_path: str
    identity: EntryIdentity
    suffix: str                 # ".srt" / ".zh.srt" ...（源字幕名去掉视频主名后的部分）
    target_media_path: str      # 所属影片的目标媒体路径（重试时据此重建计划）
    kind: str = "subtitle"      # rc5："subtitle" 字幕；"part" 多分段作品的第 2..N 段（目标名固定为 <番号>-cdK.<ext>）


@dataclass(frozen=True, slots=True)
class CompanionOutcome:
    plan: CompanionPlan
    status: CompanionStatus
    detail: str | None = None
    leftover_temporaries: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _TransferPlan:
    """``transfer_media`` 只读取这三个属性（``transfer._Context``）。"""

    source_path: str
    target_directory: PlannedPath
    target_media_path: PlannedPath


def _split_name(name: str) -> tuple[str, str]:
    stem, ext = os.path.splitext(name)
    return stem, ext


# rc3（EL-029）：归属竞争者 = 目录中所有常见视频文件（不只是本批条目），这样失败子集重试、未被扫描的同名视频都不会让
# 原本有歧义的字幕变成“唯一归属”。范围宽于扫描默认扩展名：宁可多一个竞争者而不归属，也不错判。
COMPETING_VIDEO_EXTENSIONS = frozenset({
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".m4v", ".ts", ".rmvb", ".rm", ".flv", ".webm", ".mpg", ".mpeg",
    ".m2ts", ".mts", ".3gp", ".f4v", ".vob", ".divx", ".asf", ".ogv", ".m2v", ".mpe", ".iso"})
MAX_TAG_TOKENS = 4
# rc3（EL-030）：字幕名中视频主名与扩展名之间的部分只接受这些简单、可验证的标记；其它一律不归属并报告原因。
_LANGUAGE_TOKEN = re.compile(r"([a-z]{2,3})(?:[-_][a-z0-9]{2,8}){0,2}", re.IGNORECASE)
# R3-10：主语言部分必须是 ISO 639-1 两字母代码或常见的三字母字幕语言代码（不是“任意 2–3 个字母”）
_ISO_639_1 = frozenset("""aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz
ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv
ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn
no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg
th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu""".split())
_ISO_639_3 = frozenset({"chs", "cht", "chi", "zho", "cmn", "yue", "eng", "jpn", "kor", "spa", "fre", "fra", "ger", "deu",
                        "ita", "por", "rus", "tha", "vie", "ind", "may", "msa", "ara", "hin", "tur", "pol", "dut", "nld",
                        "swe", "nor", "dan", "fin", "gre", "ell", "heb", "hun", "cze", "ces", "ukr", "rum", "ron", "sc",
                        "tc", "gb", "big5"})
_FLAG_TOKENS = frozenset({"forced", "sdh", "cc", "hi", "default", "full", "signs", "songs", "commentary"})
_CJK_TOKENS = frozenset({
    "简体", "繁体", "简中", "繁中", "简繁", "中文", "中字", "中英", "中日", "双语", "简日", "繁日", "简英", "繁英", "日文", "日语",
    "英文", "英语", "简体中文", "繁体中文", "中日双语", "中英双语", "简日双语", "繁日双语", "简繁双语"})

UNATTRIBUTED_TAG = "字幕名中的标记无法识别为语言 / 字幕标记，未自动移动"
UNATTRIBUTED_OUTSIDE = "目录中还有同名的其它视频（未参与本批整理），无法确定归属，未自动移动"


def _tag_ok(middle: str) -> bool:
    """``middle`` 是字幕名去掉视频主名与扩展名后剩下的部分（空，或以 ``.`` 开头）。"""
    if middle == "":
        return True
    if len(middle) > MAX_MIDDLE_LENGTH or not middle.startswith(".") or any(ch in middle for ch in "\\/"):
        return False
    tokens = middle[1:].split(".")
    if not 1 <= len(tokens) <= MAX_TAG_TOKENS:
        return False
    for token in tokens:
        if token.lower() in _FLAG_TOKENS or token in _CJK_TOKENS or (token.isdigit() and len(token) <= 2):
            continue
        match = _LANGUAGE_TOKEN.fullmatch(token)
        primary = match.group(1).lower() if match else ""
        if not match or (primary not in _ISO_639_1 and primary not in _ISO_639_3):
            return False
    return True


@dataclass(frozen=True, slots=True)
class CompanionScan:
    found: dict[str, list[tuple[str, str]]]
    ambiguous: list[str]
    unattributed: list[tuple[str, str]]      # (字幕路径, 原因)：以某个本批视频主名开头但不能归属


def scan_companions(video_paths: list[str]) -> CompanionScan:
    """只读：只列目录、不打开文件。归属规则见模块说明；rc3 起竞争者包含目录中的全部视频文件，标记须通过白名单。"""
    by_dir: dict[str, list[str]] = {}
    for video in video_paths:
        by_dir.setdefault(os.path.dirname(video), []).append(video)
    found: dict[str, list[tuple[str, str]]] = {v: [] for v in video_paths}
    ambiguous: list[str] = []
    unattributed: list[tuple[str, str]] = []
    for directory, videos in sorted(by_dir.items()):
        names = _fs.list_names(directory)
        if isinstance(names, OSError):
            continue
        batch = {os.path.normcase(os.path.join(directory, os.path.basename(v))): v for v in videos}
        # 主名（小写）→ 目录中该主名的全部视频（含不在本批的）
        stems: dict[str, list[tuple[str, str]]] = {}
        for name in names:
            stem, ext = _split_name(name)
            if ext.lower() in COMPETING_VIDEO_EXTENSIONS:
                stems.setdefault(stem.lower(), []).append((stem, os.path.join(directory, name)))
        for video in videos:   # 本批视频总在竞争者中（即使目录列表与扫描时不同）
            stem = _split_name(os.path.basename(video))[0]
            entries = stems.setdefault(stem.lower(), [])
            if not any(os.path.normcase(p) == os.path.normcase(video) for _s, p in entries):
                entries.append((stem, video))
        batch_stems = {_split_name(os.path.basename(v))[0].lower() for v in videos}
        for name in sorted(names):
            stem_ext = _split_name(name)
            if stem_ext[1].lower() not in SUBTITLE_EXTENSIONS:
                continue
            matches = []
            prefixed_by_batch = False
            for prefix, entries in stems.items():
                original = entries[0][0]
                size = len(original)
                # 按原始主名长度切分（lower() 可能改变个别非 ASCII 字符的长度）
                if len(name) <= size or name[size] != "." or name[:size].lower() != prefix:
                    continue
                prefixed_by_batch = prefixed_by_batch or prefix in batch_stems
                suffix = name[size:]
                if not _tag_ok(suffix[: -len(stem_ext[1])]):
                    continue
                matches.append((len(prefix), entries, suffix))
            path = os.path.join(directory, name)
            if not matches:
                if prefixed_by_batch:
                    unattributed.append((path, UNATTRIBUTED_TAG))
                continue
            longest = max(m[0] for m in matches)
            winners = [m for m in matches if m[0] == longest]
            owners = [p for m in winners for _s, p in m[1]]
            if len(owners) != 1:
                if any(os.path.normcase(p) in batch for p in owners):
                    ambiguous.append(path)
                continue
            owner = batch.get(os.path.normcase(owners[0]))
            if owner is None:
                if prefixed_by_batch:
                    unattributed.append((path, UNATTRIBUTED_OUTSIDE))
                continue
            found[owner].append((path, winners[0][2]))
    return CompanionScan(found, ambiguous, unattributed)


def find_companions(video_paths: list[str]) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
    """兼容接口：返回 ``({视频路径: [(字幕路径, 后缀)]}, [歧义字幕路径])``。"""
    scan = scan_companions(video_paths)
    return scan.found, scan.ambiguous


def plan_companions(item_index: int, target_media_path: str, companions: list[tuple[str, str]]) -> tuple[list[CompanionPlan], list[str]]:
    """为一个影片建立关联文件计划；返回 ``(计划, 无法建立计划的源路径)``（源不是常规文件 / 是链接 / 目标名冲突）。"""
    target_dir = os.path.dirname(target_media_path)
    target_stem = PurePath(target_media_path).stem
    plans: list[CompanionPlan] = []
    refused: list[str] = []
    seen_targets: set[str] = set()
    for source, suffix in companions:
        identity = _fs.snapshot(source)
        if not isinstance(identity, EntryIdentity) or identity.entry_type is not EntryType.FILE:
            refused.append(source)
            continue
        target = os.path.join(target_dir, target_stem + suffix)
        key = os.path.normcase(target)
        if key in seen_targets or key == os.path.normcase(target_media_path):
            refused.append(source)
            continue
        seen_targets.add(key)
        plans.append(CompanionPlan(item_index, source, target, identity, suffix, target_media_path))
    return plans, refused


def plan_transfer(item_index: int, source: str, target: str, *, kind: str = "part") -> CompanionPlan | None:
    """rc5：为一个“目标路径已确定”的文件建立搬运计划（多分段作品的第 2..N 段）。源不是常规文件 / 是链接 → ``None``。"""
    identity = _fs.snapshot(source)
    if not isinstance(identity, EntryIdentity) or identity.entry_type is not EntryType.FILE:
        return None
    return CompanionPlan(item_index, source, target, identity, "", target, kind)


def _ensure_trickplay_dirs(target_dir: str) -> None:
    """rc10：为 ``kind == "trickplay"`` 的计划逐层新建 ``<作品目录>\\<新影片主名>.trickplay\\…``。作品目录本身必须已经是真实目录；
    任何一步失败就停下（随后对目标目录的检查会如实报告“目标目录不存在”，源文件保留）。"""
    from fc2_organizer_app.sidecar_trickplay import trickplay_root
    root = trickplay_root(target_dir)
    if root is None:
        return
    work = os.path.dirname(root)
    work_identity = _fs.snapshot(work)
    if not isinstance(work_identity, EntryIdentity) or work_identity.entry_type is not EntryType.DIRECTORY:
        return
    missing: list[str] = []
    current = target_dir
    while os.path.normcase(current) != os.path.normcase(work):
        missing.append(current)
        parent = os.path.dirname(current)
        if parent == current:
            return
        current = parent
    for directory in reversed(missing):
        try:
            os.mkdir(directory)
        except FileExistsError:
            continue
        except OSError:
            return


def _prune_trickplay_source(source_path: str) -> None:
    """rc10：从刚搬走的文件所在目录开始往上删**空**目录，直到（含）``….trickplay`` 文件夹本身；遇到非空 / 删不掉就停。"""
    from fc2_organizer_app.sidecar_trickplay import trickplay_root
    current = os.path.dirname(source_path)
    root = trickplay_root(current)
    if root is None:
        return
    while True:
        try:
            os.rmdir(current)
        except OSError:
            return
        if os.path.normcase(current) == os.path.normcase(root):
            return
        parent = os.path.dirname(current)
        if parent == current:
            return
        current = parent


def move_companion(plan: CompanionPlan) -> CompanionOutcome:
    """在影片执行成功之后搬运一个关联文件。永不覆盖；任何失败都保留源文件（除非已完成校验后的发布 + 删除）。"""
    target_dir = os.path.dirname(plan.target_path)
    current = _fs.snapshot(plan.source_path)
    if not isinstance(current, EntryIdentity) or not same_identity(current, plan.identity):
        what = {"part": "源分段文件", "image": "源图片", "trickplay": "源缩略图文件"}.get(plan.kind, "源字幕")
        return CompanionOutcome(plan, CompanionStatus.SKIPPED_CHANGED, f"{what}已变化或不存在")
    existing = _fs.snapshot(plan.target_path)
    if not (isinstance(existing, OSError) and not isinstance(existing, _fs.SnapshotRefused)
            and existing.errno == errno.ENOENT):
        # 只有“确认不存在”（ENOENT）才继续；已存在（任何类型）或无法确认 ⇒ 冲突，绝不覆盖
        return CompanionOutcome(plan, CompanionStatus.CONFLICT, "目标位置已存在条目或无法确认不存在")
    if plan.kind == "trickplay":
        _ensure_trickplay_dirs(target_dir)       # rc10：<新影片主名>.trickplay\<宽> - <列>x<行> 逐层新建（已存在则沿用）
    directory = _fs.snapshot(target_dir)
    if not isinstance(directory, EntryIdentity) or directory.entry_type is not EntryType.DIRECTORY:
        return CompanionOutcome(plan, CompanionStatus.FAILED, "目标目录不存在或不是目录")
    mode = TransferMode.SAME_VOLUME if current.device == directory.device else TransferMode.CROSS_VOLUME
    transfer_plan = _TransferPlan(plan.source_path, PlannedPath(target_dir), PlannedPath(plan.target_path))
    outcome = transfer_media(transfer_plan, current, directory, mode, resume_phase=ResumePhase.FULL)
    leftovers = tuple(os.path.join(target_dir, t.name) for t in outcome.leftover_temporaries)
    kinds = {effect.kind.value for effect in outcome.effects}
    if outcome.failure is None:
        if plan.kind == "trickplay":
            _prune_trickplay_source(plan.source_path)    # rc10：源文件夹搬空后只删空目录
        return CompanionOutcome(plan, CompanionStatus.MOVED, None, leftovers)
    if "media_published" in kinds and "source_removed" not in kinds:
        return CompanionOutcome(plan, CompanionStatus.PUBLISHED_SOURCE_KEPT,
                                f"已写入目标但未删除源（{outcome.failure.kind.value}）", leftovers)
    return CompanionOutcome(plan, CompanionStatus.FAILED, outcome.failure.kind.value, leftovers)
