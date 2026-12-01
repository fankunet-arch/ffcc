"""rc3 图形界面业务流程（真实 Tk + 真实 OrganizerApp + 真实 P4 链路 + 合成文件）。"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import replace
from pathlib import Path

import pytest

from fc2_organizer_app.settings import SourceSetting

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump


def _fail_then_ok(film):
    """第一次获取：所有来源 NOT_FOUND；之后：正常。"""
    table = dict(film.scripts)
    return with_outcomes(film, {sid: (fail_outcome("NOT_FOUND"), *table[sid]) for sid in table})


def test_b05_retry_from_a_preview_without_ready_items_then_organize(tmp_path, monkeypatch):
    films = [_fail_then_ok(success_film("a", "FC2-PPV-1300001.mp4", "FC2-1300001")),
             _fail_then_ok(success_film("b", "FC2-PPV-1300002.mp4", "FC2-1300002"))]
    lab = Lab(tmp_path, films)
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert not enabled(app, "organize") and enabled(app, "retry")
        app.on_retry()
        pump(root, app)
        assert app.base_run is not None and enabled(app, "organize")
        assert lab.tree(lab.library) == []                 # 重试预览本身不改动文件
        app.on_organize()
        pump(root, app)
        assert app.run is not None
        assert {r.status_code for r in app.rows} == {"SUCCESS"}
        assert len([f for f in lab.tree(lab.library) if f.endswith(".mp4")]) == 2
        assert "成功 2" in app.status_var.get()
    finally:
        close(root, app)


def test_b05_mixed_preview_retry_keeps_ready_items_and_merges(tmp_path, monkeypatch):
    films = [success_film("ok", "FC2-PPV-1300011.mp4", "FC2-1300011"),
             _fail_then_ok(success_film("late", "FC2-PPV-1300012.mp4", "FC2-1300012"))]
    lab = Lab(tmp_path, films)
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert enabled(app, "organize") and enabled(app, "retry")
        app.on_retry()
        pump(root, app)
        assert sum(1 for r in app.rows if r.status_code == "READY") == 2
        app.on_organize()
        pump(root, app)
        assert len(app.rows) == 2 and {r.status_code for r in app.rows} == {"SUCCESS"}
    finally:
        close(root, app)


def test_b01_settings_change_invalidates_the_preview(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300021.mp4", "FC2-1300021")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert enabled(app, "organize")
        sources = tuple(replace(s, enabled=(not s.enabled) if s.source_id == "javdb" else s.enabled) for s in app.settings.sources)
        app.settings = replace(app.settings, sources=sources)
        app._on_paths_changed()
        assert not enabled(app, "organize")
        app.on_organize()                                  # 直接调用也被拒绝
        assert lab.tree(lab.library) == []
    finally:
        close(root, app)


def test_b01_paths_are_locked_while_a_task_runs(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300031.mp4", "FC2-1300031")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.busy, app.phase = True, "organize"
        app._update_buttons()
        assert all(w.instate(["disabled"]) for w in app.path_widgets)
        app.busy, app.phase = False, ""
        app._update_buttons()
        assert not any(w.instate(["disabled"]) for w in app.path_widgets)
    finally:
        close(root, app)


def test_b01_old_preview_rows_remain_but_cannot_be_organized_after_path_change_and_back(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300041.mp4", "FC2-1300041")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        original = app.source_var.get()
        app.source_var.set(original + "x")
        app.source_var.set(original)                       # 改回原值：预览已被丢弃，仍须重新预览
        assert app.round is None and not enabled(app, "organize")
    finally:
        close(root, app)


def test_e01_scan_runs_in_the_background_and_reports_counts(tmp_path, monkeypatch):
    films = [success_film(f"s{i}", f"FC2-PPV-{1300100 + i}.mp4", f"FC2-{1300100 + i}") for i in range(5)]
    lab = Lab(tmp_path, films)
    lab.write("other/holiday.mp4", b"v")
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_scan()
        assert app.busy and app.phase == "scan"            # 立即返回，扫描在后台
        pump(root, app)
        assert len(app.table.get_children()) == 6
        assert "识别番号 5 个" in app.status_var.get() and "未识别 1 个" in app.status_var.get()
    finally:
        close(root, app)


def test_e03_stop_during_metadata_changes_nothing(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300051.mp4", "FC2-1300051")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)

    async def slow_preview(self, items, **kw):
        await asyncio.sleep(30)

    monkeypatch.setattr(gui.OrganizerSession, "preview", slow_preview)
    try:
        app.on_preview()
        deadline = time.monotonic() + 5
        while not enabled(app, "stop") and time.monotonic() < deadline:
            root.update()
        app.on_stop()
        pump(root, app)
        assert "已停止" in app.status_var.get() and app.round is None
        assert lab.tree(lab.library) == [] and len(lab.tree(lab.src)) == 1
    finally:
        close(root, app)


def test_e04_report_save_failure_is_shown(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300061.mp4", "FC2-1300061")])
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)

    def broken(*a, **k):
        raise PermissionError(13, "denied")

    try:
        app.on_preview()
        pump(root, app)
        monkeypatch.setattr(gui, "export_report", broken)
        app.on_organize()
        pump(root, app)
        assert "保存失败" in app.status_var.get()
        assert any(kind == "showwarning" and "报告保存失败" in text for kind, text in dialogs.log)
        assert app.rows and app.rows[0].status_code == "SUCCESS"      # 结果仍然显示
    finally:
        close(root, app)


def test_c_rescrape_window_scan_and_fill(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300071.mp4", "FC2-1300071")])
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        app.on_organize()
        pump(root, app)
        poster = lab.library / "FC2-1300071" / "poster.jpg"
        poster.unlink()
        from fc2_organizer_app.engines import EngineBundle, ProgressEngine
        monkeypatch.setattr(gui, "build_engine", lambda settings, home: EngineBundle(
            engine=ProgressEngine(lab.sources.engine()), mode="builtin", _closers=()))
        import fc2_organizer.images.transport as transport
        import httpx
        real = transport.HttpxImageClient
        monkeypatch.setattr(transport, "HttpxImageClient",
                            lambda: real(transport=httpx.MockTransport(lab.routes.handler)))
        window = gui.RescrapeWindow(app)
        window.dir_var.set(str(lab.library))
        window.on_scan()
        _wait(root, window)
        assert "缺附属文件 1" in window.status_var.get()
        window.on_run(False)
        _wait(root, window)
        assert poster.exists()
        assert "成功 1" in window.status_var.get()
        window.close()
    finally:
        close(root, app)


def _wait(root, window, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if window.future is None:
            root.update()
            return
        time.sleep(0.01)
    raise AssertionError("rescrape window task did not finish")


def test_d01_source_test_respects_min_interval_and_records_result(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300081.mp4", "FC2-1300081")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    calls = []

    async def fake_test(settings, source_id, **kw):
        from fc2_organizer_app.engines import SourceTestResult
        calls.append(source_id)
        return SourceTestResult(source_id, "not_found", "not_found", time.time(), 12.0)

    monkeypatch.setattr(gui, "run_source_test", fake_test)
    try:
        dialog = gui.SettingsDialog(app)
        dialog.test(["fc2db_net"])
        deadline = time.monotonic() + 5
        while "可访问" not in dialog.source_rows["fc2db_net"][2].get() and time.monotonic() < deadline:
            root.update()
        assert "没有该测试作品" in dialog.source_rows["fc2db_net"][2].get()
        dialog.test(["fc2db_net"])                          # 60 秒内再次测试：不发请求
        assert calls == ["fc2db_net"] and "不足" in dialog.source_rows["fc2db_net"][2].get()
        # 地址经原有安全校验：非法地址不会被测试或保存
        dialog.source_rows["javdb"][1].set("file:///etc/passwd")
        dialog.save()
        assert app.settings.sources[1].base_url is None
        dialog.top.destroy()
    finally:
        close(root, app)


def test_f04_gui_can_clear_the_saved_token_like_the_cli(tmp_path, monkeypatch):
    from fc2_organizer_app.settings import read_token, write_token
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1300091.mp4", "FC2-1300091")])
    write_token("gui-token-1", lab.home)
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    try:
        dialog = gui.SettingsDialog(app)
        dialog.clear_token()
        assert read_token(lab.home) is None
        dialog.top.destroy()
    finally:
        close(root, app)
