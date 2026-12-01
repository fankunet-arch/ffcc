"""rc3 增量复核（b3671d0）探针。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider

断言“残余缺陷存在时的观测结果”（passed = 复现成功）；修复后应改为期望的正确行为。

D1（R3D-01）R3-04 × R3-05：另一进程持有媒体库锁时，图形界面的补完字幕被拒绝（返回说明文字，不是异常），
     随后“标记已核验”仍把该记录标记为 reviewed——字幕没有移动，记录却不再提示。
D2（R3D-02）R3-03 残余：重刮扫描“媒体库的上级目录”（或界面中的媒体库与整理所用的不同）时，锁的是那个目录本身，
     与持有媒体库锁的整理进程不互斥。
D3（R3D-03）R3-06 残余：测试进行中关闭“设置”并重新打开，再点“测试”，同一来源再次发请求（进行中集合是对话框实例级的）。
P1（确认）R3-01：预览阶段重试失败 → 回到结果 → 恢复后再次重试 → 整理成功，且没有 started 记录残留。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time

import pytest

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump

REPO_SRC = os.path.abspath("src")
HOLDER = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
from fc2_organizer_app.locks import directory_lock
with directory_lock(sys.argv[2], purpose="整理"):
    print("LOCKED", flush=True)
    time.sleep(60)
"""


def _holder(directory):
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, REPO_SRC, str(directory)], stdout=subprocess.PIPE,
                            text=True, env=dict(os.environ))
    assert proc.stdout.readline().strip() == "LOCKED"
    return proc


@pytest.fixture(autouse=True)
def _lockdir(tmp_path, monkeypatch):
    monkeypatch.setenv("FFCC_LOCK_DIR", str(tmp_path / "locks"))
    # 在主线程回收上一个用例遗留的 Tk 对象（失败用例的回溯会保留其局部变量）。否则它们可能在本用例的工作线程中被
    # 回收：Variable.__del__ 调用已销毁的解释器 → 工作线程阻塞 → “GUI task did not finish in time”（纯测试夹具问题）
    import gc
    gc.collect()


def _fail_then_ok(film):
    table = dict(film.scripts)
    return with_outcomes(film, {sid: (fail_outcome("NOT_FOUND"), *table[sid]) for sid in table})


# ---------------------------------------------------------------- D1

def test_d1_busy_refusal_is_still_marked_reviewed(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [])
    jdir = lab.home / "journal"
    jdir.mkdir(parents=True)
    target_dir = lab.library / "FC2-11"
    target_dir.mkdir(parents=True)
    (target_dir / "FC2-11.mp4").write_bytes(b"v" * 10)
    sub = lab.src / "FC2-PPV-11.srt"
    sub.write_bytes(b"subtitle")
    entry = {"index": 0, "source_path": str(lab.src / "FC2-PPV-11.mp4"), "source_size": 10,
             "target_directory": str(target_dir), "target_media_path": str(target_dir / "FC2-11.mp4"),
             "artifacts": [], "companions": [{"source": str(sub), "target": str(target_dir / "FC2-11.srt"),
                                              "size": 8}]}
    good = jdir / "run-20260102-000000-00000002.json"
    good.write_text(json.dumps({"schema_version": 4, "state": "started", "label": "x", "library_root": str(lab.library),
                                "owner_pid": 999999, "owner_created": 1, "entries": [entry]}), encoding="utf-8")
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    proc = _holder(lab.library)          # 另一个窗口 / 命令正在整理同一媒体库
    try:
        app.on_verify()                  # 所有询问回答“是”
        detail = app.detail.get("1.0", "end")
        state = json.loads(good.read_text(encoding="utf-8"))["state"]
        print("detail tail:", detail.strip().splitlines()[-1])
        print("dialogs:", [d[0] for d in dialogs.log], "journal state:", state, "subtitle moved:",
              (target_dir / "FC2-11.srt").exists())
        assert "另一个 FC2 Organizer" in detail
        assert sub.exists() and not (target_dir / "FC2-11.srt").exists()
        assert state == "reviewed"
    finally:
        proc.kill()
        proc.wait()
        close(root, app)


# ---------------------------------------------------------------- D2

def test_d2_rescrape_of_a_parent_directory_is_not_excluded(tmp_path):
    from fc2_organizer_app.locks import directory_lock
    parent = tmp_path / "media"
    library = parent / "library"
    library.mkdir(parents=True)
    proc = _holder(library)              # 整理进程持有媒体库锁
    try:
        # GUI / CLI：扫描目录（media）不在媒体库之内 → 不提升为媒体库 → 锁 media 本身；
        # 没有 BusyError（若抛出，本用例失败 = 残余已修复）
        from fc2_organizer_app.gui import _inside
        assert not _inside(str(parent), str(library))
        with directory_lock(str(parent), purpose="写入"):
            print("rescrape lock on the parent acquired while the library is being organised")
    finally:
        proc.kill()
        proc.wait()


# ---------------------------------------------------------------- D3

def test_d3_reopened_settings_dialog_starts_a_second_test(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    calls = []

    async def slow_test(settings, source_id, **kw):
        from fc2_organizer_app.engines import SourceTestResult
        calls.append(source_id)
        await asyncio.sleep(1.0)
        return SourceTestResult(source_id, "ok", "success", time.time(), 1000.0)

    monkeypatch.setattr(gui, "run_source_test", slow_test)
    second = None
    try:
        first = gui.SettingsDialog(app)
        first.test(["fc2db_net"])
        root.update()
        first.top.destroy()               # 测试进行中关闭对话框
        second = gui.SettingsDialog(app)
        second.test(["fc2db_net"])        # 重新打开后再点“测试”
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        print("requests:", len(calls))
        assert len(calls) == 2
    finally:
        if second is not None:            # 失败路径也销毁对话框（否则其 Tk 变量会在后续用例的工作线程中被回收，
            second.top.destroy()          # 而所属解释器已销毁 → 测试进程挂起；纯测试夹具问题）
        close(root, app)


# ---------------------------------------------------------------- P1（确认 R3-01 修复的完整流程）

def test_p1_r3_01_recovery_path_end_to_end(tmp_path, monkeypatch):
    films = [success_film("ok", "FC2-PPV-1390001.mp4", "FC2-1390001"),
             _fail_then_ok(success_film("late", "FC2-PPV-1390002.mp4", "FC2-1390002"))]
    lab = Lab(tmp_path, films)
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    flags = install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        flags["on"] = True
        app.on_retry()
        pump(root, app)
        print("after failed retry: run set =", app.run is not None, "organize =", enabled(app, "organize"),
              "retry =", enabled(app, "retry"), "status =", app.status_var.get())
        assert app.run is not None and not enabled(app, "organize") and enabled(app, "retry")
        flags["on"] = False
        app.on_retry()
        pump(root, app)
        assert enabled(app, "organize")
        app.on_organize()
        pump(root, app)
        codes = sorted(r.status_code for r in app.rows)
        journals = [json.loads(p.read_text(encoding="utf-8"))["state"]
                    for p in sorted((lab.home / "journal").glob("run-*.json"))]
        print("final codes:", codes, "journals:", journals)
        assert codes == ["SUCCESS", "SUCCESS"] and "started" not in journals
    finally:
        close(root, app)
