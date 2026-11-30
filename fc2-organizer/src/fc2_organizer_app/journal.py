"""执行日志与中断后核验（Owner 合同 C3：“程序异常退出：保留可核验的实际执行状态”“中断后的安全恢复指引”）。

* 执行前写入 ``journal/run-<时间>-<id>.json``：每个将执行条目的 源路径 → 目标目录 / 目标媒体路径、源大小、计划生成的附属文件
  （NFO / 图片），以及字幕计划；``state = "started"``。执行结束后原子替换为 ``state = "finished"`` 并附结果摘要。
* 下次启动时 ``pending_runs()`` 找出仍为 ``started`` 的日志（说明进程在执行中退出）；``verify_run()`` **只读**地检查磁盘上的
  实际状态并给出逐条恢复指引——影片已入库但 NFO / 图片 / 字幕未完成时报告为“影片已入库，附属文件未完成”（G2-01），不报告为完成。
* 用户核验后 ``mark_reviewed()`` 把日志状态改为 ``reviewed``（同一文件，原子替换；G2-03）。
* 两个只在用户明确要求时执行的恢复动作（G2-06）：
  - ``finish_companions()``：影片已入库、字幕仍在源处 → 用与整理相同的不覆盖传输原语补完字幕；
  - ``clean_incomplete()``：只建立了目标目录、源文件完好 → 只删除该目录中**本软件自己的**临时文件（``.fc2tmp-*.part``）与日志中
    记录的计划附属文件，目录变空后删除目录，使该影片可以重新整理。其它任何文件都不删除。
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

__all__ = ["RunJournal", "EntryState", "VerifiedEntry", "pending_runs", "verify_run", "load_run", "mark_reviewed",
           "finish_companions", "clean_incomplete", "run_is_active"]

JOURNAL_DIR = "journal"
_TEMP_NAME = re.compile(r"\.fc2tmp-[0-9a-f]{32}\.part")
_RUN_NAME = re.compile(r"run-\d{8}-\d{6}-[0-9a-f]{8}\.json")


class EntryState(Enum):
    NOT_STARTED = "not_started"                    # 源在、目标目录不存在
    COMPLETED = "completed"                        # 源不在、目标媒体在且大小一致、计划的附属文件齐全、字幕已移动
    COMPLETED_WITH_GAPS = "completed_with_gaps"    # 影片已入库，但 NFO / 图片 / 字幕未完成
    PUBLISHED_SOURCE_KEPT = "published_source_kept"  # 源与目标媒体都在（发布后未删源）
    DIRECTORY_ONLY = "directory_only"              # 目标目录已建、目标媒体不在、源在
    TARGET_SIZE_MISMATCH = "target_size_mismatch"  # 源不在、目标媒体在但大小不一致
    SOURCE_AND_TARGET_MISSING = "source_and_target_missing"
    UNKNOWN = "unknown"                            # 无法访问（权限 / 网络路径不可达）


GUIDANCE = {
    EntryState.NOT_STARTED: "未开始：重新扫描源目录即可再次整理。",
    EntryState.COMPLETED: "已完成：无需处理。",
    EntryState.COMPLETED_WITH_GAPS: "影片已入库，但附属文件未完成（见下方清单）。字幕可用“补完字幕”（命令行 ffcc verify "
                                    "--finish-companions）移动到影片旁；缺少的 NFO / 图片可手工补齐。",
    EntryState.PUBLISHED_SOURCE_KEPT: "目标媒体已写入但源未删除：请比对两者后手工删除源文件（软件不会自动删除）。",
    EntryState.DIRECTORY_ONLY: "只建立了目标目录、源文件完好：可用“清理未完成的目录”（命令行 ffcc verify --clean-incomplete）"
                               "删除本软件留下的临时文件与空目录，然后重新扫描源目录整理。",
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


def _process_identity(pid):
    """只读查询进程：返回 ``("gone", None)`` / ``("alive", 创建时间)`` / ``("unknown", None)``。绝不发送信号。
    Windows：OpenProcess(QUERY_LIMITED_INFORMATION) + GetExitCodeProcess + GetProcessTimes（创建时间，100ns 单位）。"""
    if type(pid) is not int or pid <= 0:
        return "gone", None
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return "gone", None
        except PermissionError:
            return "unknown", None
        return "alive", None
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        error = ctypes.get_last_error()
        return ("unknown", None) if error == 5 else ("gone", None)   # 5 = 拒绝访问：存在但无法核对身份
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return "unknown", None
        if code.value != 259:                           # STILL_ACTIVE
            return "gone", None
        created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if not kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel),
                                        ctypes.byref(user)):
            return "unknown", None
        return "alive", (created.dwHighDateTime << 32) | created.dwLowDateTime
    finally:
        kernel32.CloseHandle(handle)


def _owner_state(data: dict) -> str:
    """日志所属整理的状态：``running`` / ``gone`` / ``unknown``。
    G2D2-01：PID 可能在崩溃（例如断电重启）后被无关进程复用，因此同时比对进程创建时间；无法确认时为 ``unknown``——
    记录仍会列出（不隐藏崩溃），但恢复动作被拒绝（不对可能仍在运行的整理执行它们）。"""
    state, created = _process_identity(data.get("owner_pid"))
    if state != "alive":
        return state
    recorded = data.get("owner_created")
    if recorded is None or created is None:
        return "unknown"
    return "running" if recorded == created else "gone"


def _own_identity():
    return {"owner_pid": os.getpid(), "owner_created": _process_identity(os.getpid())[1]}


def _process_alive(pid) -> bool:   # 兼容旧调用：只用于“本进程”判断
    return _process_identity(pid)[0] == "alive"


class RunJournal:
    def __init__(self, home: Path, entries: list[dict], *, library_root: str, label: str) -> None:
        directory = _journal_dir(home)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.path = directory / f"run-{stamp}-{secrets.token_hex(4)}.json"
        # G2D-06：记录所属进程，区分“正在运行”与“已崩溃”
        self.data = {"schema_version": 4, "state": "started", "label": label, "library_root": library_root,
                     **_own_identity(), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "entries": entries}
        _write_atomic(self.path, self.data)

    def finish(self, summary: dict, *, incomplete: bool = False) -> None:
        # G2-06：有未完成条目（部分完成 / 字幕未完成）的执行记为 finished_incomplete，跨会话仍可被核验看到
        self.data["state"] = "finished_incomplete" if incomplete else "finished"
        self.data["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.data["summary"] = summary
        _write_atomic(self.path, self.data)


def load_run(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _in_this_session(data: dict) -> bool:
    return data.get("owner_pid") == os.getpid() and data.get("owner_created") == _process_identity(os.getpid())[1]


def run_is_active(path: Path) -> bool:
    """该日志的整理是否可能仍在进行（或仍属于本次会话，可在会话内续传）——此时拒绝恢复动作。"""
    try:
        data = load_run(path)
    except (OSError, ValueError):
        return False
    if _in_this_session(data):
        return True    # G2D2-02：本会话的记录交给会话内的重试 / 续传处理，恢复动作不得干扰（例如移入字幕阻断续传）
    state = data.get("state")
    owner = _owner_state(data)
    if state == "started":
        return owner != "gone"
    # G2D3-01：另一个仍在运行的会话留下的 finished_incomplete 记录，由那个会话续传；其它进程不得干扰
    return state == "finished_incomplete" and owner == "running"


def _refusal(path: Path) -> str:
    """G2D3-02：拒绝恢复动作时给出准确原因与手工处理指引。"""
    try:
        data = load_run(path)
    except (OSError, ValueError):
        return "无法读取该记录，未做任何操作"
    if _in_this_session(data):
        return "该记录属于当前会话：请在当前窗口中用“重试失败项”续传，未做任何操作"
    if _owner_state(data) == "running":
        return "该整理仍在另一个正在运行的窗口 / 命令中进行：请在那里完成或关闭它后再试，未做任何操作"
    return ("无法确认该整理所属的进程是否仍在运行（进程信息不可读），为安全起见未做任何操作。若确认它已不在运行"
            "（例如已重启电脑），请按上面列出的状态手工处理：移动字幕到影片旁、删除目录中的 .fc2tmp-*.part 临时文件")


def pending_runs(home: Path, *, include_active: bool = False) -> list[Path]:
    """需要用户核验的日志：异常结束（``started`` 且所属进程已不在）、结束但有未完成条目（``finished_incomplete``），
    以及无法读取的日志。默认不包含仍在运行的整理（G2D-06）。只匹配本模块写出的文件名。"""
    directory = _journal_dir(home)
    if not directory.is_dir():
        return []
    pending = []
    for path in sorted(directory.iterdir()):
        if not _RUN_NAME.fullmatch(path.name):
            continue
        try:
            data = load_run(path)
        except (OSError, ValueError):
            pending.append(path)
            continue
        state = data.get("state")
        if state not in ("started", "finished_incomplete"):
            continue
        if _in_this_session(data):
            if include_active:
                pending.append(path)   # 本会话的记录在会话内处理（G2D2-02 / G2D-06）
            continue
        if state == "finished_incomplete" or include_active or _owner_state(data) != "running":
            pending.append(path)       # 所属进程已不在或无法确认（PID 复用）都列出，不隐藏崩溃（G2D2-01）
    return pending


def mark_reviewed(path: Path) -> None:
    """用户已核验：状态改为 ``reviewed``（原子替换同一文件）。无法读取的日志改名为 ``.unreadable``（保留，不删除）。"""
    try:
        data = load_run(path)
    except (OSError, ValueError):
        os.replace(path, path.with_name(path.name + ".unreadable"))
        return
    if _in_this_session(data) or (data.get("state") == "started" and _owner_state(data) == "running"):
        return   # 仍在运行 / 本会话的整理不能被标记（G2D-06）
    data["state"] = "reviewed"
    data["reviewed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _write_atomic(Path(path), data)


@dataclass(frozen=True)
class VerifiedEntry:
    source_path: str
    target_media_path: str
    state: EntryState
    guidance: str
    leftover_temporaries: tuple[str, ...]
    missing_artifacts: tuple[str, ...] = ()
    pending_companions: tuple[str, ...] = ()


def _lstat(path: str):
    try:
        return os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return False


def _verify_entry(entry: dict) -> VerifiedEntry:
    source, target, directory = entry["source_path"], entry["target_media_path"], entry["target_directory"]
    source_stat, target_stat, dir_stat = _lstat(source), _lstat(target), _lstat(directory)
    leftovers: tuple[str, ...] = ()
    if dir_stat:
        try:
            leftovers = tuple(os.path.join(directory, n) for n in sorted(os.listdir(directory)) if _TEMP_NAME.fullmatch(n))
        except OSError:
            leftovers = ()
    missing: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()
    if False in (source_stat, target_stat, dir_stat):
        state = EntryState.UNKNOWN
    elif source_stat and target_stat:
        state = EntryState.PUBLISHED_SOURCE_KEPT
    elif target_stat:
        if target_stat.st_size != entry.get("source_size"):
            state = EntryState.TARGET_SIZE_MISMATCH
        else:
            missing = tuple(p for p in entry.get("artifacts", []) if _lstat(p) is None)
            pending = tuple(c["source"] for c in entry.get("companions", [])
                            if _lstat(c["source"]) and _lstat(c["target"]) is None)
            # G2D-05：字幕源与目标同时存在（已复制但源未删，或目标处已有同名文件）也属于未完成
            both = tuple(f"{c['source']}（目标处已有同名字幕：{c['target']}）" for c in entry.get("companions", [])
                         if _lstat(c["source"]) and _lstat(c["target"]))
            missing = missing + both
            state = EntryState.COMPLETED_WITH_GAPS if (missing or pending or leftovers) else EntryState.COMPLETED
    elif source_stat:
        state = EntryState.DIRECTORY_ONLY if dir_stat else EntryState.NOT_STARTED
    else:
        state = EntryState.SOURCE_AND_TARGET_MISSING
    return VerifiedEntry(source, target, state, GUIDANCE[state], leftovers, missing, pending)


def verify_run(path: Path) -> list[VerifiedEntry]:
    """只读核验一个执行日志中每个条目的磁盘实际状态。"""
    return [_verify_entry(entry) for entry in load_run(path).get("entries", [])]


def finish_companions(path: Path) -> list[tuple[str, str]]:
    """对“影片已入库、字幕仍在源处、目标不存在”的字幕，用整理时相同的不覆盖传输原语移动。返回 [(字幕源, 结果)]。"""
    from fc2_organizer_app.companions import move_companion, plan_companions

    results = []
    if run_is_active(path):
        return [(str(path), _refusal(path))]
    for index, entry in enumerate(load_run(path).get("entries", [])):
        verified = _verify_entry(entry)
        if verified.state not in (EntryState.COMPLETED_WITH_GAPS, EntryState.COMPLETED):
            continue
        for companion in entry.get("companions", []):
            if companion["source"] not in verified.pending_companions:
                continue
            current = _lstat(companion["source"])
            if "size" in companion and (not current or current.st_size != companion["size"]):
                # G2D-05：不是整理时记录的那个文件（大小不同）——不移动
                results.append((companion["source"], "跳过：文件与整理时记录的不一致"))
                continue
            stem = Path(entry["target_media_path"]).stem
            suffix = Path(companion["target"]).name[len(stem):]
            plans, rejected = plan_companions(index, entry["target_media_path"], [(companion["source"], suffix)])
            if not plans or rejected:
                results.append((companion["source"], "跳过：无法重新建立计划"))
                continue
            outcome = move_companion(plans[0])
            results.append((companion["source"], outcome.status.value))
    return results


def clean_incomplete(path: Path) -> list[tuple[str, str]]:
    """只处理 DIRECTORY_ONLY 条目：删除目录中本软件的临时文件与日志记录的计划附属文件；目录变空则删除。返回 [(目录, 结果)]。"""
    results = []
    if run_is_active(path):
        return [(str(path), _refusal(path))]
    for entry in load_run(path).get("entries", []):
        verified = _verify_entry(entry)
        if verified.state is not EntryState.DIRECTORY_ONLY:
            continue
        source = _lstat(entry["source_path"])
        if not source or source.st_size != entry.get("source_size"):
            results.append((entry["target_directory"], "跳过：源文件与记录不一致"))
            continue
        directory = entry["target_directory"]
        removed = 0
        try:
            # G2D-01：只删除本软件自己的临时文件（.fc2tmp-<32 位十六进制>.part）。在“只建立了目录”状态下本软件不可能写过
            # NFO / 图片，同名的这类文件只可能属于用户或其它刮削器——一律不删。
            for name in os.listdir(directory):
                full = os.path.join(directory, name)
                if _TEMP_NAME.fullmatch(name) and os.path.isfile(full) and not os.path.islink(full):
                    os.unlink(full)
                    removed += 1
            remaining = os.listdir(directory)
            if not remaining:
                os.rmdir(directory)
                results.append((directory, f"已删除本软件的 {removed} 个临时文件与空目录，可重新整理"))
            else:
                listed = "、".join(sorted(remaining)[:5]) + ("……" if len(remaining) > 5 else "")
                results.append((directory, f"已删除本软件的 {removed} 个临时文件；目录中还有 {len(remaining)} 个不是本软件"
                                           f"临时文件的项目（{listed}），未删除，请人工核对"))
        except OSError as exc:
            results.append((directory, f"无法清理（{exc.strerror or type(exc).__name__}）"))
    return results
