"""R3 锁语义探针（locks.py / EL-035）。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider

覆盖：
  L1 同进程两个句柄互斥（期望 BusyError）——确认有效
  L2 持锁进程被强制结束后锁被释放——确认有效
  L3 同一目录经 junction 别名 / 子目录加锁不互斥（R3-03）
  L4 不同 TEMP（不同 Windows 用户 / 便携启动器改了 TEMP）不互斥（R3-03）
  L5 恢复动作（clean_incomplete / finish_companions）不取锁：另一进程持有媒体库锁时仍删除临时文件与目录（R3-04）
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fc2_organizer_app.locks import BusyError, directory_lock

SRC = str(Path(__file__).resolve().parents[0])
REPO_SRC = os.path.abspath("src")

HOLDER = r"""
import sys, time, os
sys.path.insert(0, sys.argv[1])
from fc2_organizer_app.locks import directory_lock
with directory_lock(sys.argv[2], purpose="整理"):
    print("LOCKED", flush=True)
    time.sleep(60)
"""


def _holder(directory: str, env=None):
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, REPO_SRC, directory], stdout=subprocess.PIPE,
                            env=env, text=True)
    line = proc.stdout.readline().strip()
    assert line == "LOCKED", line
    return proc


@pytest.fixture
def lockdir(tmp_path, monkeypatch):
    d = tmp_path / "locks"
    monkeypatch.setenv("FFCC_LOCK_DIR", str(d))
    return d


def test_l1_same_process_second_handle_is_refused(tmp_path, lockdir):
    with directory_lock(str(tmp_path)):
        with pytest.raises(BusyError):
            with directory_lock(str(tmp_path)):
                pass


def test_l2_killed_holder_releases_the_lock(tmp_path, lockdir):
    proc = _holder(str(tmp_path), env=dict(os.environ))
    with pytest.raises(BusyError):
        with directory_lock(str(tmp_path)):
            pass
    proc.kill()
    proc.wait()
    deadline = time.monotonic() + 5
    while True:
        try:
            with directory_lock(str(tmp_path)):
                break
        except BusyError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def test_l3_alias_and_subdirectory_are_not_mutually_exclusive(tmp_path, lockdir):
    lib = tmp_path / "library"
    (lib / "FC2-1").mkdir(parents=True)
    alias = tmp_path / "library-alias"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(lib)], check=True, capture_output=True)
    proc = _holder(str(lib), env=dict(os.environ))
    try:
        acquired = []
        for other in (str(alias), str(lib / "FC2-1")):
            try:
                with directory_lock(other):
                    acquired.append(other)
            except BusyError:
                pass
        print("acquired while another process holds the library lock:", acquired)
        assert acquired == [str(alias), str(lib / "FC2-1")]
    finally:
        proc.kill()
        proc.wait()


def test_l4_different_temp_directory_is_not_mutually_exclusive(tmp_path, monkeypatch):
    monkeypatch.delenv("FFCC_LOCK_DIR", raising=False)
    lib = tmp_path / "library"
    lib.mkdir()
    env = dict(os.environ)
    env.pop("FFCC_LOCK_DIR", None)
    other_temp = tmp_path / "other-temp"
    other_temp.mkdir()
    env["TEMP"] = env["TMP"] = str(other_temp)
    proc = _holder(str(lib), env=env)
    try:
        with directory_lock(str(lib)):
            print("acquired although another process (different TEMP) holds the same library")
    finally:
        proc.kill()
        proc.wait()


def test_l5_recovery_actions_do_not_take_the_lock(tmp_path, lockdir):
    from fc2_organizer_app import journal

    home = tmp_path / "home"
    (home / "journal").mkdir(parents=True)
    lib = tmp_path / "library"
    target_dir = lib / "FC2-7"
    target_dir.mkdir(parents=True)
    temp_file = target_dir / (".fc2tmp-" + "a" * 32 + ".part")
    temp_file.write_bytes(b"x")
    src = tmp_path / "src"
    src.mkdir()
    media = src / "FC2-PPV-7.mp4"
    media.write_bytes(b"v" * 10)
    data = {"schema_version": 5, "state": "started", "label": "x", "library_root": str(lib),
            "owner_pid": 999999, "owner_created": 1, "entries": [{
                "index": 0, "source_path": str(media), "source_size": 10,
                "source_identity": journal.file_identity(str(media)),
                "target_real": os.path.realpath(str(target_dir)),
                "target_directory": str(target_dir), "target_media_path": str(target_dir / "FC2-7.mp4"),
                "artifacts": [], "companions": []}]}
    path = home / "journal" / "run-20261201-000000-abcdef12.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    proc = _holder(str(lib), env=dict(os.environ))      # 另一个进程正在整理同一媒体库
    try:
        results = journal.clean_incomplete(path)
        print("clean_incomplete while library locked by another process:", results)
        assert not target_dir.exists()                   # 已删除——没有任何互斥
    finally:
        proc.kill()
        proc.wait()
