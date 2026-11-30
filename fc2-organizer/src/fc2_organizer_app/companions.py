"""关联文件（字幕）：保守归属 + 复用 P4 执行器的同一个传输原语搬运（EL-007；Phase 7 设计见 docs/P7_ORGANIZE_DESIGN.md）。

归属规则（只在能唯一确定时归属，绝不猜测）：
* 只看视频源文件**所在目录**（不递归）中的、扩展名属于 ``SUBTITLE_EXTENSIONS`` 的常规文件（链接 / 特殊文件被 P4 ``snapshot`` 拒绝）；
* 字幕文件名必须是 ``<视频主名><后缀>``，后缀是 ``.<ext>`` 或 ``.<语言等标记>.<ext>``（大小写不敏感比较主名）；
* 同一字幕能匹配多个视频时取**主名最长**者；主名最长者不唯一（例如 ``a.mp4`` 与 ``a.mkv``）⇒ **不归属**，报告为歧义；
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
    "find_companions",
    "plan_companions",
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


def find_companions(video_paths: list[str]) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
    """返回 ``({视频路径: [(字幕路径, 后缀)]}, [歧义字幕路径])``。只读：只列目录、不打开文件。"""
    by_dir: dict[str, list[str]] = {}
    for video in video_paths:
        by_dir.setdefault(os.path.dirname(video), []).append(video)
    found: dict[str, list[tuple[str, str]]] = {v: [] for v in video_paths}
    ambiguous: list[str] = []
    for directory, videos in sorted(by_dir.items()):
        names = _fs.list_names(directory)
        if isinstance(names, OSError):
            continue
        stems = [(_split_name(os.path.basename(v))[0], v) for v in videos]
        for name in sorted(names):
            stem_ext = _split_name(name)
            if stem_ext[1].lower() not in SUBTITLE_EXTENSIONS:
                continue
            lowered = name.lower()
            matches = []
            for stem, video in stems:
                prefix = stem.lower()
                if not lowered.startswith(prefix + "."):
                    continue
                suffix = name[len(stem):]
                middle = suffix[: -len(stem_ext[1])]
                if len(middle) > MAX_MIDDLE_LENGTH or any(ch in middle for ch in "\\/"):
                    continue
                matches.append((len(stem), video, suffix))
            if not matches:
                continue
            longest = max(m[0] for m in matches)
            winners = [m for m in matches if m[0] == longest]
            path = os.path.join(directory, name)
            if len(winners) != 1:
                ambiguous.append(path)
                continue
            found[winners[0][1]].append((path, winners[0][2]))
    return found, ambiguous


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


def move_companion(plan: CompanionPlan) -> CompanionOutcome:
    """在影片执行成功之后搬运一个关联文件。永不覆盖；任何失败都保留源文件（除非已完成校验后的发布 + 删除）。"""
    target_dir = os.path.dirname(plan.target_path)
    current = _fs.snapshot(plan.source_path)
    if not isinstance(current, EntryIdentity) or not same_identity(current, plan.identity):
        return CompanionOutcome(plan, CompanionStatus.SKIPPED_CHANGED, "源字幕已变化或不存在")
    existing = _fs.snapshot(plan.target_path)
    if not (isinstance(existing, OSError) and not isinstance(existing, _fs.SnapshotRefused)
            and existing.errno == errno.ENOENT):
        # 只有“确认不存在”（ENOENT）才继续；已存在（任何类型）或无法确认 ⇒ 冲突，绝不覆盖
        return CompanionOutcome(plan, CompanionStatus.CONFLICT, "目标位置已存在条目或无法确认不存在")
    directory = _fs.snapshot(target_dir)
    if not isinstance(directory, EntryIdentity) or directory.entry_type is not EntryType.DIRECTORY:
        return CompanionOutcome(plan, CompanionStatus.FAILED, "目标目录不存在或不是目录")
    mode = TransferMode.SAME_VOLUME if current.device == directory.device else TransferMode.CROSS_VOLUME
    transfer_plan = _TransferPlan(plan.source_path, PlannedPath(target_dir), PlannedPath(plan.target_path))
    outcome = transfer_media(transfer_plan, current, directory, mode, resume_phase=ResumePhase.FULL)
    leftovers = tuple(os.path.join(target_dir, t.name) for t in outcome.leftover_temporaries)
    kinds = {effect.kind.value for effect in outcome.effects}
    if outcome.failure is None:
        return CompanionOutcome(plan, CompanionStatus.MOVED, None, leftovers)
    if "media_published" in kinds and "source_removed" not in kinds:
        return CompanionOutcome(plan, CompanionStatus.PUBLISHED_SOURCE_KEPT,
                                f"已写入目标但未删除源（{outcome.failure.kind.value}）", leftovers)
    return CompanionOutcome(plan, CompanionStatus.FAILED, outcome.failure.kind.value, leftovers)
