"""rc3 增量复核（RC3_INDEPENDENT_REVIEW_DELTA.md）发现的回归测试：R3D-01 / R3D-03 / R3D-04 / R3D-05。"""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import replace
from pathlib import Path

import pytest

from fc2_organizer.orchestration.errors import OrchestrationInputError

from fc2_organizer_app import cli
from fc2_organizer_app.locks import directory_lock
from fc2_organizer_app.workflow import CONSUMED_TEXT, WorkflowError

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_v1.test_app_interruption import _journal
from app_rc3._gui_support import close, install_lab_session, make_app, pump


def _pending_subtitle_journal(tmp_path, home: Path):
    """一个已崩溃的执行记录：影片已入库、字幕仍在源处；放进 ``home`` 的 journal 目录。"""
    path, entry = _journal(tmp_path, media=True, nfo=True, sub_moved=False)
    (home / "journal").mkdir(parents=True, exist_ok=True)
    moved = home / "journal" / path.name
    os.replace(path, moved)
    return moved, entry


# ---------------------------------------------------------------- R3D-01

def test_r3d_01_gui_does_not_mark_a_journal_whose_recovery_was_refused_by_the_lock(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "lab", [success_film("a", "FC2-PPV-2300001.mp4", "FC2-2300001")])
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    try:
        path, entry = _pending_subtitle_journal(tmp_path, lab.home)
        with directory_lock(str(tmp_path / "lib")):              # 另一个窗口 / 命令正在写入该媒体库
            app.on_verify()                                      # 对所有询问都回答“是”
        assert not Path(entry["companions"][0]["target"]).exists()           # 字幕没有移动
        assert json.loads(path.read_text(encoding="utf-8"))["state"] != "reviewed"
        assert any(kind == "showinfo" and path.name in text for kind, text in dialogs.log)
    finally:
        close(root, app)


def test_r3d_01_cli_does_not_mark_a_journal_whose_recovery_was_refused_by_the_lock(tmp_path, capsys):
    home = tmp_path / "home2"
    path, entry = _pending_subtitle_journal(tmp_path, home)
    with directory_lock(str(tmp_path / "lib")):
        assert cli.main(["--home", str(home), "verify", "--finish-companions", "--mark-reviewed"]) == 0
    assert "未标记" in capsys.readouterr().out
    assert json.loads(path.read_text(encoding="utf-8"))["state"] != "reviewed"
    # 锁释放后再做一次：字幕补完，记录标记为已核验
    assert cli.main(["--home", str(home), "verify", "--finish-companions", "--mark-reviewed"]) == 0
    assert Path(entry["companions"][0]["target"]).exists()
    assert json.loads(path.read_text(encoding="utf-8"))["state"] == "reviewed"


# ---------------------------------------------------------------- R3D-03

def test_r3d_03_reopening_settings_during_a_test_does_not_send_a_second_request(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2300011.mp4", "FC2-2300011")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    calls = []

    async def slow(settings, source_id, **kw):
        from fc2_organizer_app.engines import SourceTestResult
        calls.append(source_id)
        await asyncio.sleep(0.5)
        return SourceTestResult(source_id, "ok", "success", time.time(), 500.0)

    monkeypatch.setattr(gui, "run_source_test", slow)
    try:
        first = gui.SettingsDialog(app)
        first.test(["av123"])
        first.top.destroy()                                     # 测试进行中关闭“设置”
        second = gui.SettingsDialog(app)                        # 再次打开并重复点“测试”
        second.test(["av123"])
        from fc2_organizer_app.engines import load_source_tests
        deadline = time.monotonic() + 5
        while (app.source_testing or "av123" not in load_source_tests(lab.home)) and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        second.top.destroy()
        assert calls == ["av123"]
    finally:
        close(root, app)


# ---------------------------------------------------------------- R3D-04

def test_r3d_04_subtitle_retry_is_offered_even_after_a_settings_change(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2300021.mp4", "FC2-2300021")])
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    retried = []
    try:
        app.on_preview()
        pump(root, app)
        app.on_organize()
        pump(root, app)
        assert app.run is not None
        monkeypatch.setattr(gui, "retryable_companions", lambda run: 1)
        monkeypatch.setattr(app.session, "retry_companions", lambda run: retried.append(run) or [])
        app.settings = replace(app.settings, sources=tuple(replace(s, enabled=(not s.enabled) if s.source_id == "javdb" else s.enabled)
                                                           for s in app.settings.sources))
        app.on_retry()
        pump(root, app)
        assert retried == [app.run]                              # 字幕重试照常进行（不联网，与来源设置无关）
        assert not any("设置已改变" in t for k, t in dialogs.log if k == "showwarning")
    finally:
        close(root, app)


# ---------------------------------------------------------------- R3D-05

def test_r3d_05_an_input_refusal_is_not_reported_as_an_already_executed_round(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2300031.mp4", "FC2-2300031")])

    def refuse(*args, **kwargs):
        raise OrchestrationInputError("preview does not match this orchestrator's configuration")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            class Refusing:                                     # P4 执行器在开始文件操作之前拒绝这一轮预览
                execute = staticmethod(refuse)
            session._orchestrator = Refusing()
            with pytest.raises(WorkflowError) as caught:
                await session.execute(round_)
            return str(caught.value)

    message = lab.run(scenario())
    assert message != CONSUMED_TEXT and "拒绝" in message and "没有改动任何文件" in message
    assert (lab.src / "FC2-PPV-2300031.mp4").exists()


# ---------------------------------------------------------------- R3D2-02（确认复核）

def test_r3d2_02_a_reopened_settings_dialog_shows_the_running_test_and_its_result(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2300041.mp4", "FC2-2300041")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)

    async def slow(settings, source_id, **kw):
        from fc2_organizer_app.engines import SourceTestResult
        await asyncio.sleep(0.5)
        return SourceTestResult(source_id, "ok", "success", time.time(), 500.0)

    monkeypatch.setattr(gui, "run_source_test", slow)
    second = None
    try:
        first = gui.SettingsDialog(app)
        first.test(["av123"])
        first.top.destroy()
        second = gui.SettingsDialog(app)
        label = second.source_rows["av123"][2]
        assert label.get() == "测试中……"
        deadline = time.monotonic() + 5
        while app.source_testing and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        assert label.get() == second._result_text(gui.load_source_tests(lab.home)["av123"])
        assert label.get() != second._result_text(None)
    finally:
        if second is not None:
            second.top.destroy()
        close(root, app)
