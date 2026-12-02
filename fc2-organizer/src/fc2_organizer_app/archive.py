"""rc11（审核报告 B2 / B5 / C1 / C2）：源目录里的专用归档目录 ``_FFCC``。

整理之后，源目录里应只剩“还没处理的”。其余的一律**移动**（不删除、不覆盖）到源根目录下的 ``_FFCC``，并留下可追溯的记录：

    <源根>\\_FFCC\\
        重复\\<番号>\\          被去重的副本（影片 + 它的 .trickplay + 源目录里属于它的其它文件）
        待确认\\<番号>\\        疑似重复、疑似广告 / 样片、单独的分段、番号不一致、不完整的分段组
        失败\\<番号>\\          取不到元数据等
        未识别\\<原目录名>\\    不是 FC2 的文件
        未下完\\                .bc! 等未完成的下载
        已处理残留\\<番号>\\    整理后留在源目录里的旧 nfo、txt / html / lnk / torrent、没用的图片
        记录-<时间>.csv         每个文件：时间 / 类别 / 原路径 / 新路径 / 原因 / 结果

* 只做同一个源根下的改名（同卷，几乎不耗时）；目标已存在时在文件名后加 `` (2)``，绝不覆盖；链接 / 特殊文件不动。
* 每个归档子目录里有一份 ``原因.txt``，写明原路径和为什么在这里；确认后可以直接拖回源目录重新预览。
* ``undo`` 按记录倒序还原；原位置已被占用的步骤跳过并说明。
* ``_FFCC`` 本身在扫描时被跳过（见 ``is_archive_path`` / ``in_archive_dir``），不会被再次整理。
  rc12（rc11 审计 P1-2，F3）：路径中**任意一级**名为 ``_FFCC``（不分大小写）都跳过——扫描上一级目录时也不会把归档的文件扫回来。
* rc12（rc11 审计 P2-4，F7）：**先写记录、后移动**。每一步先写一行“pending”（含计划的新路径），改名之后再写结果行；
  记录写不进去（只读、磁盘满……）就抛出 ``ArchiveLogError``，这一步和之后的所有步骤都不移动。中途被终止时，
  ``undo`` 对只有“pending”行的步骤按磁盘实际情况还原（新路径存在、原路径空着 → 移回）。
"""

from __future__ import annotations

import csv
import os
import stat
import time
from dataclasses import dataclass
from pathlib import Path

__all__ = ["ARCHIVE_DIR", "CATEGORIES", "ArchiveRecord", "ArchiveLog", "ArchiveLogError", "is_archive_path", "in_archive_dir",
           "undo_archive", "safe_part"]

ARCHIVE_DIR = "_FFCC"
CATEGORIES = {"duplicate": "重复", "hold": "待确认", "failed": "失败", "unrecognized": "未识别",
              "incomplete": "未下完", "residue": "已处理残留"}
_NO_KEY = frozenset({"incomplete"})
_INVALID = '<>:"/\\|?*'


@dataclass(frozen=True, slots=True)
class ArchiveRecord:
    category: str          # CATEGORIES 的键
    original: str
    archived: str          # 移动后的路径；未移动时为空
    reason: str
    status: str            # moved / skipped / failed
    detail: str = ""


def safe_part(text: str) -> str:
    """目录名里不能出现的字符换成 ``_``；去掉首尾空白和点；空则 ``_``。"""
    cleaned = "".join("_" if ch in _INVALID or ord(ch) < 32 else ch for ch in text).strip().strip(".")
    return (cleaned or "_")[:80]


def in_archive_dir(path: str) -> bool:
    """rc12（F3）：路径中是否有任意一级名为 ``_FFCC``（不分大小写）。"""
    drive, rest = os.path.splitdrive(os.path.abspath(path))
    return any(part.casefold() == ARCHIVE_DIR.casefold() for part in rest.replace("/", "\\").split("\\"))


def is_archive_path(path: str, source_root: str) -> bool:
    """``path`` 是否在归档目录之内（含）：``<source_root>\\_FFCC``，或路径中任意一级名为 ``_FFCC``（rc12）。"""
    root = os.path.normcase(os.path.abspath(os.path.join(source_root, ARCHIVE_DIR)))
    target = os.path.normcase(os.path.abspath(path))
    return target == root or target.startswith(root + os.sep) or in_archive_dir(path)


class ArchiveLogError(OSError):
    """``记录-<时间>.csv`` 写不进去：为了保证每一步都能撤销，归档停止（rc12 F7）。"""


def _is_plain(path: str) -> bool:
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return False
    if stat.S_ISLNK(mode) or (getattr(os.lstat(path), "st_file_attributes", 0) & 0x400):   # 链接 / reparse point
        return False
    return stat.S_ISREG(mode) or stat.S_ISDIR(mode)


def _inside(path: str, root: str) -> bool:
    root = os.path.normcase(os.path.abspath(root))
    return os.path.normcase(os.path.abspath(path)).startswith(root + os.sep)


class ArchiveLog:
    """一次整理里所有归档动作的记录（``记录-<时间>.csv``，边做边写）。"""

    def __init__(self, source_root: str, *, stamp: str | None = None) -> None:
        self.source_root = os.path.abspath(source_root)
        self.base = os.path.join(self.source_root, ARCHIVE_DIR)
        self.stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
        self.csv_path = os.path.join(self.base, f"记录-{self.stamp}.csv")
        self.records: list[ArchiveRecord] = []
        self._header_written = False
        self.error = ""                       # 记录写不进去时的说明（之后不再移动任何文件）
        self._noted: dict[tuple[str, str], str] = {}   # rc13：(文件夹, 原因) → 第一次写这个原因时的文件名（整组原因只写一遍）

    # ---- 内部
    def _append_csv(self, record: ArchiveRecord) -> None:
        """写一行记录；写不进去抛出 ``ArchiveLogError``（rc11 静默忽略，rc12 F7 改为停止归档）。"""
        try:
            os.makedirs(self.base, exist_ok=True)
            with open(self.csv_path, "a", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                if not self._header_written and handle.tell() == 0:
                    writer.writerow(["时间", "类别", "原路径", "新路径", "原因", "结果", "说明"])
                self._header_written = True
                writer.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), CATEGORIES.get(record.category, record.category),
                                 record.original, record.archived, record.reason, record.status, record.detail])
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            self.error = (f"归档记录 {self.csv_path} 写不进去（{exc.strerror or type(exc).__name__}）："
                          "为保证能撤销，归档已停止，其余文件留在原处")
            raise ArchiveLogError(self.error) from None

    def _note(self, folder: str, original: str, archived: str, reason: str) -> None:
        key = (os.path.normcase(folder), reason)
        if key in self._noted:      # rc13：整组待确认时同一段原因（含每个文件的时长 / 分辨率 / 大小）只写一遍
            reason = f"同 {self._noted[key]}（同一组，原因见上）"
        else:
            self._noted[key] = os.path.basename(original)
        try:
            with open(os.path.join(folder, "原因.txt"), "a", encoding="utf-8") as handle:
                handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n原路径：{original}\n现路径：{archived}\n原因：{reason}\n\n")
        except OSError:
            pass

    def _destination(self, category: str, key: str, name: str) -> str:
        parts = [self.base, CATEGORIES[category]]
        if category not in _NO_KEY and key:
            parts.append(safe_part(key))
        folder = os.path.join(*parts)
        target = os.path.join(folder, name)
        if os.path.lexists(target):
            stem, ext = os.path.splitext(name)
            n = 2
            while os.path.lexists(os.path.join(folder, f"{stem} ({n}){ext}")):
                n += 1
            target = os.path.join(folder, f"{stem} ({n}){ext}")
        return target

    # ---- 对外
    def planned_target(self, category: str, key: str, name: str) -> str:
        """预览用：这个文件会被放到哪里（不创建任何东西；重名时的 ``(2)`` 以实际移动时为准）。"""
        parts = [self.base, CATEGORIES[category]] + ([safe_part(key)] if category not in _NO_KEY and key else [])
        return os.path.join(*parts, name)

    def move(self, path: str, category: str, key: str, reason: str) -> ArchiveRecord:
        """把一个文件或目录移到 ``_FFCC`` 下。永不覆盖、永不删除；任何失败都返回 ``failed`` / ``skipped`` 记录，源保持原样。

        先写“pending”记录、再改名、再写结果；记录写不进去时抛出 ``ArchiveLogError``（之后的调用都直接抛出，不再移动）。"""
        if category not in CATEGORIES:
            raise ValueError(category)
        if self.error:
            raise ArchiveLogError(self.error)
        path = os.path.abspath(path)
        if not _inside(path, self.source_root) or is_archive_path(path, self.source_root):
            return self._record(ArchiveRecord(category, path, "", reason, "skipped", "不在源目录内或已经在归档目录里"))
        if not os.path.lexists(path):
            return self._record(ArchiveRecord(category, path, "", reason, "skipped", "源已不存在"))
        if not _is_plain(path):
            return self._record(ArchiveRecord(category, path, "", reason, "skipped", "是链接或特殊文件，不移动"))
        target = self._destination(category, key, os.path.basename(path))
        self._append_csv(ArchiveRecord(category, path, target, reason, "pending", "准备移动"))   # 写不进去 → 抛出，不移动
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.rename(path, target)                 # Windows：目标存在会失败，不会覆盖；跨卷也会失败（不退化成复制）
        except OSError as exc:
            return self._record(ArchiveRecord(category, path, "", reason, "failed", exc.strerror or type(exc).__name__))
        record = ArchiveRecord(category, path, target, reason, "moved")
        self.records.append(record)                 # 已经移动：先记在内存里，结果行写不进去时 pending 行仍可用于撤销
        self._append_csv(record)
        self._note(os.path.dirname(target), path, target, reason)
        return record

    def _record(self, record: ArchiveRecord) -> ArchiveRecord:
        self.records.append(record)
        self._append_csv(record)
        return record

    def remove_empty_directories(self, start: str) -> list[str]:
        """从 ``start`` 往上删**空**目录，直到源根（不含）；遇到非空 / 删不掉就停。返回删掉的目录。"""
        removed: list[str] = []
        current = os.path.abspath(start)
        while _inside(current, self.source_root) and not is_archive_path(current, self.source_root):
            try:
                os.rmdir(current)
            except OSError:
                break
            removed.append(current)
            current = os.path.dirname(current)
        return removed


def undo_archive(csv_path: str) -> list[tuple[str, str]]:
    """按记录倒序把已移动的条目还原到原位置；返回 ``[(原路径, 结果)]``。原位置已被占用 / 现路径不见了 → 跳过并说明。

    rc12（F7）：只有“pending”行、没有结果行的步骤（移动途中被终止）按磁盘实际情况处理：新路径存在而原路径空着 → 移回。"""
    results: list[tuple[str, str]] = []
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.reader(handle)][1:]
    steps: list[list] = []                          # [原路径, 新路径, 状态]，按第一次出现的顺序
    open_steps: dict[str, list] = {}                # 原路径 → 还没有结果行的 pending 步骤
    for row in rows:
        if len(row) < 6:
            continue
        original, archived, status = row[2], row[3], row[5]
        key = os.path.normcase(original)
        if status == "pending":
            step = [original, archived, "pending"]
            steps.append(step)
            open_steps[key] = step
        elif key in open_steps:
            step = open_steps.pop(key)
            step[2] = status
            if status == "moved" and archived:
                step[1] = archived
        else:
            steps.append([original, archived, status])          # rc11 的记录（没有 pending 行）
    for original, archived, status in reversed(steps):
        if status not in ("moved", "pending") or not archived:
            continue
        if not os.path.lexists(archived):
            results.append((original, "跳过：归档位置的文件已不在" if status == "moved" else "跳过：记录为“准备移动”，实际没有移动"))
            continue
        if os.path.lexists(original):
            results.append((original, "跳过：原位置已被占用，未覆盖"))
            continue
        try:
            os.makedirs(os.path.dirname(original), exist_ok=True)
            os.rename(archived, original)
        except OSError as exc:
            results.append((original, f"失败：{exc.strerror or type(exc).__name__}"))
            continue
        results.append((original, "已还原"))
        folder = os.path.dirname(archived)
        try:
            leftovers = [n for n in os.listdir(folder) if n != "原因.txt"]
            if not leftovers:
                if os.path.exists(os.path.join(folder, "原因.txt")):
                    os.remove(os.path.join(folder, "原因.txt"))
                os.rmdir(folder)
        except OSError:
            pass
    return results
