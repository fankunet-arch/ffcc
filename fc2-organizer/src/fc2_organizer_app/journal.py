"""执行日志与中断后核验（Owner 合同 C3：“程序异常退出：保留可核验的实际执行状态”“中断后的安全恢复指引”）。

* 执行前写入 ``journal/run-<时间>-<id>.json``：每个将执行条目的 源路径 → 目标目录 / 目标媒体路径、源大小，以及关联文件计划；
  ``state = "started"``。执行结束后原子替换为 ``state = "finished"`` 并附结果摘要。
* 下次启动时 ``pending_runs()`` 找出仍为 ``started`` 的日志（说明进程在执行中退出）；``verify_run()`` **只读**地检查磁盘上的
  实际状态并给出逐条恢复指引。不自动修复、不删除任何文件、不声称自动回滚。
* 这不是持久化恢复平台：P4 的断点续传（``RetryKind.RESUME``）只在同一进程内的 ``BatchExecutionResult`` 上可用；进程退出后
  的恢复方式是“核验 → 按指引处理 → 重新扫描源目录”，已完成的条目因源已移走 / 目标目录已存在而不会被重复整理。
"""

from __future__ import annotations

import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

__all__ = ["RunJournal", "EntryState", "VerifiedEntry", "pending_runs", "verify_run", "load_run"]

JOURNAL_DIR = "journal"
_TEMP_NAME = re.compile(r"\.fc2tmp-[0-9a-f]{32}\.part")


class EntryState(Enum):
    NOT_STARTED = "not_started"                    # 源在、目标目录不存在
    COMPLETED = "completed"                        # 源不在、目标媒体在且大小一致
    PUBLISHED_SOURCE_KEPT = "published_source_kept"  # 源与目标媒体都在（发布后未删源）
    DIRECTORY_ONLY = "directory_only"              # 目标目录已建、目标媒体不在、源在
    TARGET_SIZE_MISMATCH = "target_size_mismatch"  # 源不在、目标媒体在但大小不一致
    SOURCE_AND_TARGET_MISSING = "source_and_target_missing"
    UNKNOWN = "unknown"                            # 无法访问（权限 / 网络路径不可达）


GUIDANCE = {
    EntryState.NOT_STARTED: "未开始：重新扫描源目录即可再次整理。",
    EntryState.COMPLETED: "已完成：无需处理。",
    EntryState.PUBLISHED_SOURCE_KEPT: "目标媒体已写入但源未删除：请比对两者后手工删除源文件（软件不会自动删除）。",
    EntryState.DIRECTORY_ONLY: "只建立了目标目录：确认目录内无媒体文件后可删除该目录，再重新扫描源目录整理。",
    EntryState.TARGET_SIZE_MISMATCH: "目标媒体大小与源不一致且源已不在：请勿删除任何文件，先人工核对（可能是外部修改）。",
    EntryState.SOURCE_AND_TARGET_MISSING: "源与目标都不存在：可能被外部移动或删除，请人工核对。",
    EntryState.UNKNOWN: "无法访问路径（权限或网络中断）：恢复访问后重新核验。",
}


def _journal_dir(home: Path) -> Path:
    return home / JOURNAL_DIR


def _write_atomic(path: Path, data: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


class RunJournal:
    def __init__(self, home: Path, entries: list[dict], *, library_root: str, label: str) -> None:
        directory = _journal_dir(home)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.path = directory / f"run-{stamp}-{secrets.token_hex(4)}.json"
        self.data = {"schema_version": 1, "state": "started", "label": label, "library_root": library_root,
                     "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "entries": entries}
        _write_atomic(self.path, self.data)

    def finish(self, summary: dict) -> None:
        self.data["state"] = "finished"
        self.data["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.data["summary"] = summary
        _write_atomic(self.path, self.data)


def load_run(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def pending_runs(home: Path) -> list[Path]:
    directory = _journal_dir(home)
    if not directory.is_dir():
        return []
    pending = []
    for path in sorted(directory.glob("run-*.json")):
        try:
            if load_run(path).get("state") == "started":
                pending.append(path)
        except (OSError, ValueError):
            pending.append(path)
    return pending


@dataclass(frozen=True)
class VerifiedEntry:
    source_path: str
    target_media_path: str
    state: EntryState
    guidance: str
    leftover_temporaries: tuple[str, ...]


def _lstat(path: str):
    try:
        return os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return False


def verify_run(path: Path) -> list[VerifiedEntry]:
    """只读核验一个执行日志中每个条目的磁盘实际状态。"""
    data = load_run(path)
    results = []
    for entry in data.get("entries", []):
        source, target, directory = entry["source_path"], entry["target_media_path"], entry["target_directory"]
        source_stat, target_stat, dir_stat = _lstat(source), _lstat(target), _lstat(directory)
        leftovers: tuple[str, ...] = ()
        if dir_stat:
            try:
                leftovers = tuple(os.path.join(directory, n) for n in sorted(os.listdir(directory)) if _TEMP_NAME.fullmatch(n))
            except OSError:
                leftovers = ()
        if False in (source_stat, target_stat, dir_stat):
            state = EntryState.UNKNOWN
        elif source_stat and target_stat:
            state = EntryState.PUBLISHED_SOURCE_KEPT
        elif target_stat:
            state = EntryState.COMPLETED if target_stat.st_size == entry.get("source_size") else EntryState.TARGET_SIZE_MISMATCH
        elif source_stat:
            state = EntryState.DIRECTORY_ONLY if dir_stat else EntryState.NOT_STARTED
        else:
            state = EntryState.SOURCE_AND_TARGET_MISSING
        results.append(VerifiedEntry(source, target, state, GUIDANCE[state], leftovers))
    return results
