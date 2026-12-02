"""执行日志与中断后核验（Owner 合同 C3：“程序异常退出：保留可核验的实际执行状态”“中断后的安全恢复指引”）。

* 执行前写入 ``journal/run-<时间>-<id>.json``：每个将执行条目的 源路径 → 目标目录 / 目标媒体路径、源大小、计划生成的附属文件
  （NFO / 图片），以及字幕计划；``state = "started"``。执行结束后原子替换为 ``state = "finished"`` 并附结果摘要。
* 下次启动时 ``pending_runs()`` 找出仍为 ``started`` 的日志（说明进程在执行中退出）；``verify_run()`` **只读**地检查磁盘上的
  实际状态并给出逐条恢复指引——影片已入库但 NFO / 图片 / 字幕未完成时报告为“影片已入库，附属文件未完成”（G2-01），不报告为完成。
* 用户核验后 ``mark_reviewed()`` 把日志状态改为 ``reviewed``（同一文件，原子替换；G2-03）。
* 两个只在用户明确要求时执行的恢复动作（G2-06）：
  - ``finish_companions()``：影片已入库、字幕仍在源处 → 用与整理相同的不覆盖传输原语补完字幕；
  - ``clean_incomplete()``：只建立了目标目录、源文件完好 → 只删除该目录中**本软件自己的**临时文件（``.fc2tmp-*.part``），目录变空后
    删除目录，使该影片可以重新整理。其它任何文件都不删除。

rc3（EL-031..EL-035）：
* 文件身份不再只靠名称与大小：日志记录源 / 字幕的 (设备, 文件号, 大小, 修改时间)，执行结束后记录目标媒体的身份；核验与恢复动作
  比对这些身份，不一致即报告“目标已被替换 / 源与记录不一致”，不做任何自动处理。旧日志（无身份字段）按大小核对并注明。
* 清理拒绝重解析点（junction / 符号链接）与“实际位置与整理时不同”的目录。
* 本进程内仍可续传的记录登记在 ``_ACTIVE``；会话放弃结果后（重新扫描 / 预览）记录即可在本次运行中核验。
* 日志形状严格校验：非对象、条目缺字段等一律视为“无法读取”（``ValueError``），不让界面 / 命令行崩溃。
* ``mark_reviewed`` 不标记仍在本会话或其它运行中的窗口可续传的记录。
"""

from __future__ import annotations

import json
import os
import re
import secrets
import stat as _stat
import threading
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

__all__ = ["RunJournal", "EntryState", "VerifiedEntry", "pending_runs", "verify_run", "load_run", "mark_reviewed",
           "finish_companions", "clean_incomplete", "run_is_active", "file_identity", "release_active",
           "JournalFormatError", "BUSY_TEXT", "refused_busy"]

JOURNAL_DIR = "journal"
_TEMP_NAME = re.compile(r"\.fc2tmp-[0-9a-f]{32}\.part")
_RUN_NAME = re.compile(r"run-\d{8}-\d{6}-[0-9a-f]{8}\.json")
_REPARSE = getattr(_stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

_ACTIVE: set[str] = set()
_ACTIVE_LOCK = threading.Lock()


class JournalFormatError(ValueError):
    """执行记录不是本软件写出的形状（损坏 / 截断 / 被修改）。"""


class EntryState(Enum):
    NOT_STARTED = "not_started"                    # 源在、目标目录不存在
    COMPLETED = "completed"                        # 源不在、目标媒体在且身份 / 大小一致、计划的附属文件齐全、字幕已移动
    COMPLETED_WITH_GAPS = "completed_with_gaps"    # 影片已入库，但 NFO / 图片 / 字幕未完成
    PUBLISHED_SOURCE_KEPT = "published_source_kept"  # 源与目标媒体都在（发布后未删源）
    DIRECTORY_ONLY = "directory_only"              # 目标目录已建、目标媒体不在、源在
    TARGET_SIZE_MISMATCH = "target_size_mismatch"  # 源不在、目标媒体在但大小不一致
    TARGET_REPLACED = "target_replaced"            # rc3：源不在、目标媒体大小一致但身份与整理时记录的不同
    SOURCE_AND_TARGET_MISSING = "source_and_target_missing"
    UNKNOWN = "unknown"                            # 无法访问（权限 / 网络路径不可达）


GUIDANCE = {
    EntryState.NOT_STARTED: "未开始：重新扫描源目录即可再次整理。",
    EntryState.COMPLETED: "已完成：无需处理。",
    EntryState.COMPLETED_WITH_GAPS: "影片已入库，但附属文件未完成（见下方清单）。字幕可用“补完字幕”（命令行 ffcc verify "
                                    "--finish-companions）移动到影片旁；缺少的 NFO / 图片可用“批量重刮（仅补缺失）”补齐。",
    EntryState.PUBLISHED_SOURCE_KEPT: "目标媒体已写入但源未删除：请比对两者后手工删除源文件（软件不会自动删除）。",
    EntryState.DIRECTORY_ONLY: "只建立了目标目录、源文件完好：可用“清理未完成的目录”（命令行 ffcc verify --clean-incomplete）"
                               "删除本软件留下的临时文件与空目录，然后重新扫描源目录整理。",
    EntryState.TARGET_SIZE_MISMATCH: "目标媒体大小与源不一致且源已不在：请勿删除任何文件，先人工核对（可能是外部修改）。",
    EntryState.TARGET_REPLACED: "目标媒体与整理时记录的文件身份不同（可能被其它软件替换为同大小文件）：请人工核对，软件不做任何处理。",
    EntryState.SOURCE_AND_TARGET_MISSING: "源与目标都不存在：可能被外部移动或删除，请人工核对。",
    EntryState.UNKNOWN: "无法访问路径（权限或网络中断）：恢复访问后重新核验。",
}

SIZE_ONLY_NOTE = "（本条只能按大小核对：执行记录中没有可比对的文件身份——旧版本的记录，或跨盘整理在结束前中断）"


def _journal_dir(home: Path) -> Path:
    return home / JOURNAL_DIR


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _write_atomic(path: Path, data: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def file_identity(path: str) -> dict | None:
    """``{"dev", "ino", "size", "mtime_ns"}``（不跟随链接）；不存在 / 无法访问 / 不是常规文件时为 ``None``。"""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if not _stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE:
        return None
    return {"dev": st.st_dev, "ino": st.st_ino, "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _same(recorded: dict | None, current: dict | None, fields=("dev", "ino", "size", "mtime_ns")) -> bool | None:
    """``None`` = 没有记录（无法比对）；否则逐字段比较。"""
    if not isinstance(recorded, dict):
        return None
    if current is None:
        return False
    return all(recorded.get(f) == current.get(f) for f in fields)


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


_OWN = None


def _own_identity():
    global _OWN
    if _OWN is None or _OWN["owner_pid"] != os.getpid():
        _OWN = {"owner_pid": os.getpid(), "owner_created": _process_identity(os.getpid())[1]}
    return dict(_OWN)


def _is_own(data: dict) -> bool:
    own = _own_identity()
    return data.get("owner_pid") == own["owner_pid"] and data.get("owner_created") == own["owner_created"]


def _active(path) -> bool:
    with _ACTIVE_LOCK:
        return _key(path) in _ACTIVE


def release_active(path) -> None:
    """会话放弃了该记录对应的结果（不再续传）：记录从此可以在本次运行中核验与处理（rc3 EL-032）。"""
    if path is None:
        return
    with _ACTIVE_LOCK:
        _ACTIVE.discard(_key(path))


def _owner_state(data: dict, path=None) -> str:
    """日志所属整理的状态：``running`` / ``gone`` / ``unknown``。
    G2D2-01：PID 可能在崩溃（例如断电重启）后被无关进程复用，因此同时比对进程创建时间；无法确认时为 ``unknown``。
    rc3：本进程写出的记录只有仍登记为“可续传”时才算 ``running``；会话放弃后为 ``gone``。"""
    if _is_own(data):
        return "running" if path is not None and _active(path) else "gone"
    state, created = _process_identity(data.get("owner_pid"))
    if state != "alive":
        return state
    recorded = data.get("owner_created")
    if recorded is None or created is None:
        return "unknown"
    return "running" if recorded == created else "gone"


def _process_alive(pid) -> bool:   # 兼容旧调用：只用于“本进程”判断
    return _process_identity(pid)[0] == "alive"


class RunJournal:
    def __init__(self, home: Path, entries: list[dict], *, library_root: str, label: str) -> None:
        directory = _journal_dir(home)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.path = directory / f"run-{stamp}-{secrets.token_hex(4)}.json"
        # G2D-06：记录所属进程，区分“正在运行”与“已崩溃”
        self.data = {"schema_version": 5, "state": "started", "label": label, "library_root": library_root,
                     **_own_identity(), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "entries": entries}
        with _ACTIVE_LOCK:
            _ACTIVE.add(_key(self.path))
        _write_atomic(self.path, self.data)

    def finish(self, summary: dict, *, incomplete: bool = False, target_identities: dict | None = None) -> None:
        # G2-06：有未完成条目（部分完成 / 字幕未完成）的执行记为 finished_incomplete，跨会话仍可被核验看到
        self.data["state"] = "finished_incomplete" if incomplete else "finished"
        self.data["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.data["summary"] = summary
        for entry in self.data["entries"]:   # rc3：执行后的目标媒体身份（核验时识别同大小替换）
            identity = (target_identities or {}).get(entry.get("index"))
            if identity is not None:
                entry["target_identity"] = identity
        _write_atomic(self.path, self.data)
        if not incomplete:
            release_active(self.path)   # 没有可续传的内容


def _require(condition: bool) -> None:
    if not condition:
        raise JournalFormatError("执行记录格式非法")


def _validate(data: object) -> dict:
    _require(isinstance(data, dict))
    entries = data.get("entries", [])
    _require(isinstance(entries, list))
    for entry in entries:
        _require(isinstance(entry, dict))
        for name in ("source_path", "target_media_path", "target_directory"):
            _require(type(entry.get(name)) is str and bool(entry.get(name)))
        _require(entry.get("source_size") is None or type(entry.get("source_size")) is int)
        artifacts = entry.get("artifacts", [])
        _require(isinstance(artifacts, list) and all(type(a) is str for a in artifacts))
        companions = entry.get("companions", [])
        _require(isinstance(companions, list))
        for companion in companions:
            _require(isinstance(companion, dict) and type(companion.get("source")) is str
                     and type(companion.get("target")) is str)
    return data


def load_run(path: Path) -> dict:
    """读取并校验一个执行记录；损坏 / 截断 / 形状不符 → ``ValueError``（``JournalFormatError`` 或 JSON 错误）。"""
    return _validate(json.loads(Path(path).read_text(encoding="utf-8")))


def _in_this_session(data: dict, path) -> bool:
    return _is_own(data) and _active(path)


def run_is_active(path: Path) -> bool:
    """该日志的整理是否可能仍在进行（或仍属于本次会话，可在会话内续传）——此时拒绝恢复动作。"""
    try:
        data = load_run(path)
    except (OSError, ValueError):
        return False
    if _in_this_session(data, path):
        return True    # G2D2-02：本会话的记录交给会话内的重试 / 续传处理，恢复动作不得干扰（例如移入字幕阻断续传）
    state = data.get("state")
    owner = _owner_state(data, path)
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
    if _in_this_session(data, path):
        return "该记录属于当前会话：请在当前窗口中用“重试失败项”续传，未做任何操作"
    if _owner_state(data, path) == "running":
        return "该整理仍在另一个正在运行的窗口 / 命令中进行：请在那里完成或关闭它后再试，未做任何操作"
    return ("无法确认该整理所属的进程是否仍在运行（进程信息不可读），为安全起见未做任何操作。若确认它已不在运行"
            "（例如已重启电脑），请按上面列出的状态手工处理：移动字幕到影片旁、删除目录中的 .fc2tmp-*.part 临时文件")


def pending_runs(home: Path, *, include_active: bool = False) -> list[Path]:
    """需要用户核验的日志：异常结束（``started`` 且所属进程已不在）、结束但有未完成条目（``finished_incomplete``），
    以及无法读取的日志。默认不包含仍在运行 / 本会话仍可续传的整理（G2D-06）。只匹配本模块写出的文件名。"""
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
        if _in_this_session(data, path):
            if include_active:
                pending.append(path)   # 本会话的记录在会话内处理（G2D2-02 / G2D-06）
            continue
        if state == "finished_incomplete" or include_active or _owner_state(data, path) != "running":
            pending.append(path)       # 所属进程已不在或无法确认（PID 复用）都列出，不隐藏崩溃（G2D2-01）
    return pending


def mark_reviewed(path: Path) -> bool:
    """用户已核验：状态改为 ``reviewed``（原子替换同一文件）。无法读取的日志改名为 ``.unreadable``（保留，不删除）。
    返回是否已标记；仍可续传（本会话或另一个运行中的窗口）的记录不标记（rc3 EL-033）。"""
    try:
        data = load_run(path)
    except (OSError, ValueError):
        os.replace(path, path.with_name(path.name + ".unreadable"))
        return True
    if run_is_active(path):
        return False
    data["state"] = "reviewed"
    data["reviewed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _write_atomic(Path(path), data)
    return True


@dataclass(frozen=True)
class VerifiedEntry:
    source_path: str
    target_media_path: str
    state: EntryState
    guidance: str
    leftover_temporaries: tuple[str, ...]
    missing_artifacts: tuple[str, ...] = ()
    pending_companions: tuple[str, ...] = ()
    identity_checked: bool = True


def _lstat(path: str):
    try:
        return os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return False


def _is_plain_directory(st) -> bool:
    return bool(st) and _stat.S_ISDIR(st.st_mode) and not getattr(st, "st_file_attributes", 0) & _REPARSE


def _target_matches(entry: dict, target_stat) -> bool | None:
    """目标媒体是否就是整理时的那个文件：``True`` / ``False``（身份不同）/ ``None``（没有可比对的记录）。"""
    current = {"dev": target_stat.st_dev, "ino": target_stat.st_ino, "size": target_stat.st_size,
               "mtime_ns": target_stat.st_mtime_ns}
    verdict = _same(entry.get("target_identity"), current)
    if verdict is not None:
        return verdict
    source = entry.get("source_identity")
    if isinstance(source, dict) and source.get("dev") == target_stat.st_dev:
        return _same(source, current, ("ino", "size", "mtime_ns"))   # 同卷改名保留文件号与修改时间
    return None


def _verify_entry(entry: dict) -> VerifiedEntry:
    source, target, directory = entry["source_path"], entry["target_media_path"], entry["target_directory"]
    source_stat, target_stat, dir_stat = _lstat(source), _lstat(target), _lstat(directory)
    # rc5：多分段作品的目标是 <番号>-cd1；P4 先发布 <番号>.<ext>，随后改名。改名未完成时以 P4 发布的文件判断影片是否已入库
    published = entry.get("published_media_path")
    rename_pending = False
    if target_stat is None and type(published) is str and published:
        published_stat = _lstat(published)
        if published_stat:
            target_stat, rename_pending = published_stat, True
    leftovers: tuple[str, ...] = ()
    if _is_plain_directory(dir_stat):
        try:
            leftovers = tuple(os.path.join(directory, n) for n in sorted(os.listdir(directory)) if _TEMP_NAME.fullmatch(n))
        except OSError:
            leftovers = ()
    missing: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()
    checked = True
    if False in (source_stat, target_stat, dir_stat):
        state = EntryState.UNKNOWN
    elif source_stat and target_stat:
        state = EntryState.PUBLISHED_SOURCE_KEPT
    elif target_stat:
        matches = _target_matches(entry, target_stat)
        if target_stat.st_size != entry.get("source_size"):
            state = EntryState.TARGET_SIZE_MISMATCH
        elif matches is False:
            state = EntryState.TARGET_REPLACED
        else:
            checked = matches is True
            missing = tuple(p for p in entry.get("artifacts", []) if _lstat(p) is None)
            pending = tuple(c["source"] for c in entry.get("companions", [])
                            if _lstat(c["source"]) and _lstat(c["target"]) is None)
            # G2D-05：字幕源与目标同时存在（已复制但源未删，或目标处已有同名文件）也属于未完成
            both = tuple(f"{c['source']}（目标处已有同名字幕：{c['target']}）" for c in entry.get("companions", [])
                         if _lstat(c["source"]) and _lstat(c["target"]))
            missing = missing + both
            if rename_pending:
                missing = (f"多分段作品第 1 段尚未改名为 {os.path.basename(target)}（目前为 {os.path.basename(published)}）",) \
                    + missing
            state = EntryState.COMPLETED_WITH_GAPS if (missing or pending or leftovers) else EntryState.COMPLETED
    elif source_stat:
        state = EntryState.DIRECTORY_ONLY if dir_stat else EntryState.NOT_STARTED
    else:
        state = EntryState.SOURCE_AND_TARGET_MISSING
    guidance = GUIDANCE[state] + ("" if checked else SIZE_ONLY_NOTE)
    return VerifiedEntry(source, target, state, guidance, leftovers, missing, pending, checked)


def verify_run(path: Path) -> list[VerifiedEntry]:
    """只读核验一个执行日志中每个条目的磁盘实际状态。"""
    return [_verify_entry(entry) for entry in load_run(path).get("entries", [])]


def _source_unchanged(recorded: dict | None, path: str, size) -> bool:
    current = file_identity(path)
    verdict = _same(recorded, current)
    if verdict is not None:
        return verdict
    return current is not None and current["size"] == size


BUSY_TEXT = "另一个 FC2 Organizer 窗口或命令正在写入该媒体库，未做任何操作；请等它结束后再试"


def refused_busy(results) -> bool:
    """R3D-01：恢复动作是否因另一个写入者持锁而整体被拒绝（此时不得把记录标记为已核验）。"""
    return any(outcome == BUSY_TEXT for _source, outcome in results)


def _locked(path: Path, action):
    """R3-04：恢复动作与整理 / 重刮互斥（锁住记录中的媒体库）；另一个进程正在写入时不做任何操作。"""
    from fc2_organizer_app.locks import BusyError, directory_lock
    try:
        library = load_run(path).get("library_root") or ""
    except (OSError, ValueError):
        library = ""
    try:
        with directory_lock(library if isinstance(library, str) else "", purpose="写入"):
            return action(path)
    except BusyError:
        return [(str(path), BUSY_TEXT)]


def finish_companions(path: Path) -> list[tuple[str, str]]:
    """对“影片已入库、字幕仍在源处、目标不存在”的字幕，用整理时相同的不覆盖传输原语移动。返回 [(字幕源, 结果)]。"""
    return _locked(path, _finish_companions)


def _finish_companions(path: Path) -> list[tuple[str, str]]:
    from fc2_organizer_app.companions import move_companion, plan_companions, plan_transfer
    from fc2_organizer_app.workflow import rename_part_one

    results = []
    if run_is_active(path):
        return [(str(path), _refusal(path))]
    for index, entry in enumerate(load_run(path).get("entries", [])):
        verified = _verify_entry(entry)
        if verified.state not in (EntryState.COMPLETED_WITH_GAPS, EntryState.COMPLETED):
            continue
        published = entry.get("published_media_path")
        if type(published) is str and published:     # rc5：先补完多分段作品第 1 段的改名（不覆盖）
            error = rename_part_one(published, entry["target_media_path"])
            if error is not None:
                results.append((entry["target_media_path"], f"跳过：{error}"))
                continue
        part_failed = False
        for companion in entry.get("companions", []):
            if companion["source"] not in verified.pending_companions:
                if companion.get("kind") == "part" and _lstat(companion["target"]) is None:
                    part_failed = True                  # 前面某段既不在源处也不在目标处：后面的段不再补（R5-07）
                continue
            if "size" in companion and not _source_unchanged(companion.get("identity"), companion["source"],
                                                             companion["size"]):
                # G2D-05 / rc3：不是整理时记录的那个文件（身份或大小不同）——不移动
                results.append((companion["source"], "跳过：文件与整理时记录的不一致"))
                part_failed = part_failed or companion.get("kind") == "part"
                continue
            if (type(published) is str and published) or companion.get("kind") in ("image", "trickplay"):
                # rc7：图片的目标名是 <影片主名>-poster / -imageK 等，同样按记录的目标路径搬运。
                # rc5（R5-01）：多分段作品的每个关联文件都按**记录的目标路径**搬运——第 K 段的字幕目标是 -cdK，
                # 不能按第 1 段（-cd1）的主名重新推算；分段按序号依次补，前一段未入库则后面的段不补（R5-07）
                if companion.get("kind") == "part" and part_failed:
                    results.append((companion["source"], "跳过：前一段未入库，为保持分段连续未移动"))
                    continue
                plan = plan_transfer(index, companion["source"], companion["target"],
                                     kind=companion.get("kind", "subtitle"))
                if plan is None:
                    results.append((companion["source"], "跳过：无法重新建立计划"))
                    part_failed = part_failed or companion.get("kind") == "part"
                    continue
                status = move_companion(plan).status.value
                part_failed = part_failed or (companion.get("kind") == "part" and status != "moved")
                results.append((companion["source"], status))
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


def _directory_where_recorded(entry: dict) -> str | None:
    """目录仍是整理时那个位置的真实目录则返回 ``None``，否则返回拒绝原因（rc3 EL-034）。"""
    directory = entry["target_directory"]
    st = _lstat(directory)
    if not _is_plain_directory(st):
        return "跳过：目标目录是链接 / 重解析点或不是目录，未自动清理，请人工核对"
    recorded = entry.get("target_real")
    if type(recorded) is str and os.path.normcase(os.path.realpath(directory)) != os.path.normcase(recorded):
        return "跳过：目标目录的实际位置与整理时不同（路径经过的链接已改变），未自动清理，请人工核对"
    return None


def clean_incomplete(path: Path) -> list[tuple[str, str]]:
    """只处理 DIRECTORY_ONLY 条目：删除目录中本软件的临时文件；目录变空则删除。返回 [(目录, 结果)]。"""
    return _locked(path, _clean_incomplete)


def _clean_incomplete(path: Path) -> list[tuple[str, str]]:
    results = []
    if run_is_active(path):
        return [(str(path), _refusal(path))]
    for entry in load_run(path).get("entries", []):
        verified = _verify_entry(entry)
        if verified.state is not EntryState.DIRECTORY_ONLY:
            continue
        directory = entry["target_directory"]
        if not _source_unchanged(entry.get("source_identity"), entry["source_path"], entry.get("source_size")):
            results.append((directory, "跳过：源文件与记录不一致"))
            continue
        refusal = _directory_where_recorded(entry)
        if refusal is not None:
            results.append((directory, refusal))
            continue
        removed = 0
        try:
            # G2D-01：只删除本软件自己的临时文件（.fc2tmp-<32 位十六进制>.part）。在“只建立了目录”状态下本软件不可能写过
            # NFO / 图片，同名的这类文件只可能属于用户或其它刮削器——一律不删。
            for name in os.listdir(directory):
                full = os.path.join(directory, name)
                st = _lstat(full)
                if _TEMP_NAME.fullmatch(name) and st and _stat.S_ISREG(st.st_mode) \
                        and not getattr(st, "st_file_attributes", 0) & _REPARSE:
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
