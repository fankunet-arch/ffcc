"""rc11：整理成功之后把“同号的重复副本 / 待确认的文件 / 已处理残留”移进 ``_FFCC``（见 ``archive``）。

只移动，不删除；每一步写进 ``记录-<时间>.csv``。主影片没有整理成功时，它的重复副本留在原处（不会出现“两份都不见了”）。

rc12：
* F3：扫描结果里路径中任意一级名为 ``_FFCC`` 的文件都去掉（rc11 只去掉 ``<扫描根>\\_FFCC``）。
* F4：“已处理残留”的判定——执行前有影片、执行后**目录里已经没有影片**，且只剩这部作品的 nfo / 图片 / 说明文件，
  允许有 ``extrafanart`` 子目录（里面只有图片），播放器的标准文件名（``folder.jpg``、``movie.nfo`` …）不带番号也算残留；
  不再要求这部作品的每一个产出都是 moved。字幕、压缩包、未知文件、别的番号的文件、其它子目录 → 整个目录不动。
* F7：记录写不进去时停止归档，错误写进 ``ArchiveOutcome.error``（界面 / 命令行显示）。
"""

from __future__ import annotations

import os

from dataclasses import dataclass, field

from fc2_organizer_app.archive import ARCHIVE_DIR, ArchiveLog, ArchiveLogError, ArchiveRecord, in_archive_dir, is_archive_path

__all__ = ["archive_after_run", "work_members", "RESIDUE_EXTENSIONS", "STANDARD_NAMES", "filter_discovery", "ArchiveOutcome"]

VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".avi", ".wmv", ".mov", ".m4v", ".ts", ".flv", ".mpg", ".mpeg", ".webm", ".m2ts"})
# 整理之后留在源目录里、可以认定“已处理”的文件类型（旧 nfo / 说明 / 网页 / 快捷方式 / 种子 / 图片）；其它类型（字幕、压缩包、未知文件）不动
RESIDUE_EXTENSIONS = frozenset({".nfo", ".txt", ".html", ".htm", ".url", ".lnk", ".torrent", ".jpg", ".jpeg", ".png", ".gif", ".webp"})
_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})


# 播放器（Kodi / Jellyfin / Emby）的标准文件名：不带番号，但只可能是这个目录里那部作品的（rc12 F4）
STANDARD_NAMES = frozenset(f"{stem}{ext}" for stem in ("folder", "backdrop", "landscape", "poster", "fanart", "thumb", "banner",
                                                       "clearlogo", "disc", "logo")
                           for ext in (".jpg", ".jpeg", ".png")) | {"movie.nfo"}
EXTRAFANART_DIR = "extrafanart"


def _is_residue(name: str, numbers: set[str]) -> bool:
    """这个文件能不能认定是“这个目录里已整理作品留下的残留”：类型在 RESIDUE_EXTENSIONS 内，并且名字里**没有别的作品**的番号；
    图片还必须在名字里带着这里的番号，或是播放器的标准文件名（rc12）。``numbers``：这个目录里已整理的番号（纯数字）。"""
    from fc2_organizer_app.multipart import _distinct_numbers
    ext = os.path.splitext(name)[1].lower()
    if ext not in RESIDUE_EXTENSIONS:
        return False
    found = _distinct_numbers(name)
    if found - numbers:
        return False
    if name.casefold() in STANDARD_NAMES:
        return True
    if ext in _IMAGE_EXTENSIONS and not (found & numbers):
        return False
    return True


def _extrafanart_only_images(path: str) -> bool:
    """``extrafanart`` 子目录里只有图片文件（没有子目录、链接或别的文件）。"""
    try:
        entries = os.listdir(path)
    except OSError:
        return False
    for entry in entries:
        full = os.path.join(path, entry)
        if not os.path.isfile(full) or os.path.islink(full) or os.path.splitext(entry)[1].lower() not in _IMAGE_EXTENSIONS:
            return False
    return True


_ROLES = ("poster", "fanart", "thumb", "landscape", "backdrop", "folder", "clearlogo", "banner", "disc", "logo")


def filter_discovery(discovery):
    """扫描结果去掉归档目录里的文件（路径中任意一级名为 ``_FFCC``，rc12 F3），其余保持原顺序并重新编号。"""
    from dataclasses import replace
    from fc2_organizer.discovery import DiscoveryResult
    kept = [item for item in discovery.items
            if not is_archive_path(item.source_path, discovery.root) and not in_archive_dir(item.source_path)]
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


def _settle_directory(log: ArchiveLog, directory: str, numbers: list[str], reason: str) -> None:
    """一个已经处理完的源目录：空 → 删除这个空目录（向上到源根为止）；里面已经没有影片、只剩“已处理残留”（见 ``_is_residue``，
    可以有只含图片的 ``extrafanart`` 子目录）→ 整个目录移进 ``已处理残留``；还有别的东西（影片、字幕、未知文件、其它子目录）→ 不动。"""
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
    digits = {n.rsplit("-", 1)[-1] for n in numbers if n and n != "_"}          # "FC2-4300004" → "4300004"
    for entry in entries:
        path = os.path.join(directory, entry)
        if os.path.islink(path):
            return
        if os.path.isdir(path):
            if entry.casefold() == EXTRAFANART_DIR and _extrafanart_only_images(path):
                continue
            return
        if not os.path.isfile(path) or not _is_residue(entry, digits):
            return
    log.move(directory, "residue", numbers[0], reason)
    log.remove_empty_directories(os.path.dirname(directory))


@dataclass
class ArchiveOutcome:
    records: list[ArchiveRecord] = field(default_factory=list)
    error: str = ""                    # 记录写不进去等：归档已停止（rc12 F7）
    csv_path: str | None = None


def archive_after_run(round_, result, outcomes_list, source_root: str | None, *, requested=None,
                      stamp: str | None = None) -> ArchiveOutcome:
    """``round_``：``PreviewRound``；``result``：P4 的 ``BatchExecutionResult``；``requested``：用户选中的条目下标（``None`` = 全部）。

    ``outcomes_list`` 只为兼容保留（rc12 F4 不再要求每个产出都是 moved：目录里还有没移走的东西时自然不算残留）。"""
    from fc2_organizer.orchestration.models import ExecutionDisposition, ExecutionStatus
    if not source_root or not os.path.isdir(source_root):
        return ArchiveOutcome()
    log = ArchiveLog(source_root, stamp=stamp)
    touched: dict[str, tuple[list[str], str]] = {}       # 要整理收尾的源目录 → ([番号…], 原因)

    def touch(directory: str, number: str, reason: str) -> None:
        numbers, first_reason = touched.get(directory, ([], reason))
        if number not in numbers:
            numbers.append(number)
        touched[directory] = (numbers, first_reason)
    try:
        for item in result.items:
            index = item.index
            number = item.canonical_number or ""
            in_request = requested is None or index in requested
            done = item.disposition is ExecutionDisposition.EXECUTED and item.execution_status is ExecutionStatus.SUCCESS
            if index in getattr(round_, "held", {}) and in_request:
                category, reason = round_.held[index]
                key = number or os.path.basename(os.path.dirname(item.source_path))
                for member in work_members(item.source_path):
                    log.move(member, category, key, reason)
                for side in getattr(round_, "sides", {}).get(index, []):     # rc12：一起被拦下的其它广告 / 样片
                    for member in work_members(side.path):
                        log.move(member, side.category, key, side.reason)
                    touch(os.path.dirname(side.path), number or "_", "待确认文件的残留")
                touch(os.path.dirname(item.source_path), number or "_", "待确认文件的残留")
                continue
            if not done:
                continue
            for side in getattr(round_, "sides", {}).get(index, []):
                for member in work_members(side.path):
                    log.move(member, side.category, number or "_", side.reason)
                touch(os.path.dirname(side.path), number or "_", "副本已归档后的残留")
            part_set = getattr(round_, "part_sets", {}).get(index)
            part_sources = list(part_set.members) if part_set is not None else [item.source_path]
            for source in part_sources:
                touch(os.path.dirname(source), number or "_", "已整理入库后留在源目录里的旧文件")
        for directory, (numbers, reason) in touched.items():
            _settle_directory(log, directory, numbers, reason)
    except ArchiveLogError as exc:
        return ArchiveOutcome(log.records, str(exc), log.csv_path)
    return ArchiveOutcome(log.records, "", log.csv_path if log.records else None)
