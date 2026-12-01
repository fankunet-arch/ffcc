"""多实例互斥（rc3 EL-035）：同一时刻只允许一个 FFCC 进程改动同一个媒体库 / 源目录。

实现：每个目录（规范化后的绝对路径，Windows 不区分大小写）对应 ``<临时目录>/ffcc-locks/<sha256 前 32 位>.lock``，用操作系统的
字节锁（Windows ``msvcrt.locking``，POSIX ``fcntl.flock``）非阻塞加锁。进程退出（包括崩溃）时锁由操作系统自动释放，不会留下
需要人工清理的“死锁文件”。锁目录按用户的临时目录区分，因此不同 ``FFCC_HOME`` 的实例也互斥。

只读操作（扫描、预览、核验）不加锁；会改动文件的操作（整理、字幕重试、恢复动作、批量重刮写入）加锁。
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

__all__ = ["BusyError", "directory_lock", "lock_directory"]


class BusyError(RuntimeError):
    """另一个 FFCC 进程正在改动同一目录。消息为中文、固定文本。"""


def lock_directory() -> Path:
    """锁目录：每个 Windows 用户固定一个位置（%LOCALAPPDATA%\\FFCC-locks），不随 TEMP / FFCC_HOME 变化（R3-03）。"""
    override = os.environ.get("FFCC_LOCK_DIR")   # 仅测试用
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "FFCC-locks" if local else Path(tempfile.gettempdir()) / "ffcc-locks"


def _lock_path(directory: str) -> Path:
    # R3-03：按真实路径（解析 junction / 符号链接 / subst 之前的别名）计算，同一目录的不同写法得到同一把锁
    key = os.path.normcase(os.path.realpath(os.path.abspath(directory)))
    return lock_directory() / (hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()[:32] + ".lock")


def _try_lock(handle) -> bool:
    if os.name == "nt":
        import msvcrt
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(handle) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextmanager
def directory_lock(*directories: str, purpose: str = "整理"):
    """对每个目录加独占锁；任何一个已被其它进程持有 ⇒ ``BusyError``（已取得的锁全部释放）。同一进程内不可重入。"""
    lock_directory().mkdir(parents=True, exist_ok=True)
    held = []
    try:
        seen = set()
        for directory in directories:
            if not directory:
                continue
            path = _lock_path(directory)
            if path in seen:
                continue
            seen.add(path)
            handle = open(path, "a+b")
            if not _try_lock(handle):
                handle.close()
                raise BusyError(f"另一个 FC2 Organizer 窗口或命令正在{purpose}同一目录：{directory}。"
                                "请等它完成后再试（为避免两个程序同时改动同一批文件）。")
            held.append(handle)
        yield
    finally:
        for handle in reversed(held):
            _unlock(handle)
            handle.close()
