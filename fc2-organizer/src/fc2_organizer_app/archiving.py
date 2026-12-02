"""rc11：整理成功之后把“同号的重复副本 / 待确认的文件 / 已处理残留”移进 ``_FFCC``（见 ``archive``）。

只移动，不删除；每一步写进 ``记录-<时间>.csv``。主影片没有整理成功时，它的重复副本留在原处（不会出现“两份都不见了”）。
"""

from __future__ import annotations

import os

from fc2_organizer_app.archive import ARCHIVE_DIR, ArchiveLog, ArchiveRecord, is_archive_path

__all__ = ["archive_after_run", "work_members", "RESIDUE_EXTENSIONS", "filter_discovery"]

VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".avi", ".wmv", ".mov", ".m4v", ".ts", ".flv", ".mpg", ".mpeg", ".webm", ".m2ts"})
# 整理之后留在源目录里、可以认定“已处理”的文件类型（旧 nfo / 说明 / 网页 / 快捷方式 / 种子 / 图片）；其它类型（字幕、压缩包、未知文件）不动
RESIDUE_EXTENSIONS = frozenset({".nfo", ".txt", ".html", ".htm", ".url", ".lnk", ".torrent", ".jpg", ".jpeg", ".png", ".gif", ".webp"})
_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})


def _is_residue(name: str, number: str) -> bool:
    """这个文件能不能认定是“这部作品整理之后留下的残留”：类型在 RESIDUE_EXTENSIONS 内，并且名字里**没有别的作品**的番号；
    图片还必须在名字里带着这部作品自己的番号（没有番号的图片不知道属于谁，保持 rc7 的规则：不动）。"""
    from fc2_organizer_app.multipart import _distinct_numbers
    ext = os.path.splitext(name)[1].lower()
    if ext not in RESIDUE_EXTENSIONS:
        return False
    digits = number.rsplit("-", 1)[-1]                              # "FC2-4300004" → "4300004"（_distinct_numbers 返回纯数字）
    numbers = _distinct_numbers(name)
    if numbers - {digits}:
        return False
    if ext in _IMAGE_EXTENSIONS and digits not in numbers:
        return False
    return True
_ROLES = ("poster", "fanart", "thumb", "landscape", "backdrop", "folder", "clearlogo", "banner", "disc", "logo")


def filter_discovery(discovery):
    """扫描结果去掉 ``<源根>\\_FFCC`` 之内的文件（归档目录不再被整理）；其余保持原顺序并重新编号。"""
    from dataclasses import replace
    from fc2_organizer.discovery import DiscoveryResult
    kept = [item for item in discovery.items if not is_archive_path(item.source_path, discovery.root)]
    if len(kept) == len(discovery.items):
        return discovery
    return DiscoveryResult(discovery.root, tuple(replace(item, index=i) for i, item in enumerate(kept)), discovery.issues)


def work_members(video: str) -> list[str]:
    """一个影片文件在源目录里“属于它”的东西：影片本身、``<主名>.trickplay`` 文件夹、``<主名>.<扩展名>`` 的伴随文件
    （字幕 / nfo / 图片）以及 ``<主名>-poster.jpg`` 这一类图片。别的影片文件不会被带上。"""
    directory, name = os.path.split(video)
    stem = os.path.splitext(name)[0]
    members = [video]
    try:
        entries = sorted(os.listdir(directory))
    except OSError:
        return members
    for entry in entries:
        path = os.path.join(directory, entry)
        if path == video:
            continue
        lowered, stem_lower = entry.casefold(), stem.casefold()
        ext = os.path.splitext(lowered)[1]
        if lowered == stem_lower + ".trickplay" and os.path.isdir(path):
            members.append(path)
        elif os.path.isfile(path) and ext not in VIDEO_EXTENSIONS:
            rest = lowered[len(stem_lower):] if lowered.startswith(stem_lower) else None
            if rest is None:
                continue
            if rest.startswith(".") or any(rest.startswith("-" + role) for role in _ROLES):
                members.append(path)
    return members


def _settle_directory(log: ArchiveLog, directory: str, number: str, reason: str) -> None:
    """一个已经处理完的源目录：空 → 删除这个空目录（向上到源根为止）；里面只剩“已处理残留”类型的文件、没有影片 → 整个目录
    移进 ``已处理残留``；还有别的东西（别的影片、字幕、未知文件）→ 不动。"""
    if os.path.normcase(os.path.abspath(directory)) == os.path.normcase(log.source_root):
        return
    if not os.path.isdir(directory) or is_archive_path(directory, log.source_root):
        return
    try:
        entries = os.listdir(directory)
    except OSError:
        return
    if not entries:
        log.remove_empty_directories(directory)
        return
    for entry in entries:
        path = os.path.join(directory, entry)
        if not os.path.isfile(path) or os.path.islink(path) or not _is_residue(entry, number):
            return
    log.move(directory, "residue", number, reason)
    log.remove_empty_directories(os.path.dirname(directory))


def archive_after_run(round_, result, outcomes_list, source_root: str | None, *, requested=None, stamp: str | None = None) -> list[ArchiveRecord]:
    """``round_``：``PreviewRound``；``result``：P4 的 ``BatchExecutionResult``；``requested``：用户选中的条目下标（``None`` = 全部）。"""
    from fc2_organizer.orchestration.models import ExecutionDisposition, ExecutionStatus
    if not source_root or not os.path.isdir(source_root):
        return []
    log = ArchiveLog(source_root, stamp=stamp)
    touched: dict[str, tuple[str, str]] = {}          # 要整理收尾的源目录 → (番号, 原因)
    outcomes: dict[int, list] = {}
    for outcome in outcomes_list or []:
        outcomes.setdefault(outcome.plan.item_index, []).append(outcome)
    for item in result.items:
        index = item.index
        number = item.canonical_number or ""
        in_request = requested is None or index in requested
        done = item.disposition is ExecutionDisposition.EXECUTED and item.execution_status is ExecutionStatus.SUCCESS
        if index in getattr(round_, "held", {}) and in_request:
            category, reason = round_.held[index]
            for member in work_members(item.source_path):
                log.move(member, category, number or os.path.basename(os.path.dirname(item.source_path)), reason)
            touched[os.path.dirname(item.source_path)] = (number or "_", "待确认文件的残留")
            continue
        if not done:
            continue
        for side in getattr(round_, "sides", {}).get(index, []):
            for member in work_members(side.path):
                log.move(member, side.category, number or "_", side.reason)
            touched[os.path.dirname(side.path)] = (number or "_", "副本已归档后的残留")
        part_set = getattr(round_, "part_sets", {}).get(index)
        part_sources = list(part_set.members) if part_set is not None else [item.source_path]
        clean = all(getattr(o.status, "value", "") in ("moved",) for o in outcomes.get(index, []))
        if clean:
            for source in part_sources:
                touched[os.path.dirname(source)] = (number or "_", "已整理入库后留在源目录里的旧文件")
    for directory, (number, reason) in touched.items():
        _settle_directory(log, directory, number, reason)
    return log.records
