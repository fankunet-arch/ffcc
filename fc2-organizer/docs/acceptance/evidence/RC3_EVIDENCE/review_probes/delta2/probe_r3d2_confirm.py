"""rc3 确认复核（539db18）探针：R3D-04 分支重排后，影片重试是否绕过设置检查。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider

断言的是“正确行为”（passed = 修复成立）。

C1 设置已改变、有未完成字幕与可重试影片：对“重试字幕吗？”回答“否” → 必须出现“设置已改变”警告，且不调用 preview_retry。
C2 同一情形回答“是” → 只重试字幕，不调用 preview_retry（影片不被顺带重试）；之后再点“重试” → 回答“否” → 仍被设置检查拦下。
C3 预览阶段（run 为 None）设置已改变 → 预览失效，“重试”不可用，也不会进入 preview_retry。
"""

from __future__ import annotations

from dataclasses import replace

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump


def _films():
    bad = with_outcomes(success_film("a", "FC2-PPV-2400001.mp4", "FC2-2400001"),
                        {s: (fail_outcome("NOT_FOUND"),) for s in ("fc2db_net", "javdb", "av123")})
    return [bad, success_film("b", "FC2-PPV-2400002.mp4", "FC2-2400002")]


def _setup(tmp_path, monkeypatch):
    lab = Lab(tmp_path, _films())
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    app.on_preview()
    pump(root, app)
    app.on_organize()
    pump(root, app)
    assert app.run is not None and app.run.result.summary.retryable > 0
    calls = {"subs": 0, "films": 0}
    monkeypatch.setattr(gui, "retryable_companions", lambda run: 1)
    monkeypatch.setattr(app.session, "retry_companions", lambda run: calls.__setitem__("subs", calls["subs"] + 1) or [])
    original = app.session.preview_retry

    async def counting(*a, **k):
        calls["films"] += 1
        return await original(*a, **k)

    monkeypatch.setattr(app.session, "preview_retry", counting)
    app.settings = replace(app.settings, sources=tuple(replace(s, enabled=s.source_id != "javdb")
                                                       for s in app.settings.sources))
    return gui, root, app, dialogs, calls


def test_c1_declining_subtitles_still_hits_the_settings_check(tmp_path, monkeypatch):
    gui, root, app, dialogs, calls = _setup(tmp_path, monkeypatch)
    try:
        dialogs.answer = False
        dialogs.log.clear()
        app.on_retry()
        pump(root, app)
        print("dialogs:", [(k, t[:30]) for k, t in dialogs.log], "calls:", calls)
        assert any(k == "showwarning" and "设置已改变" in t for k, t in dialogs.log)
        assert calls == {"subs": 0, "films": 0}
    finally:
        close(root, app)


def test_c2_accepting_subtitles_retries_only_subtitles(tmp_path, monkeypatch):
    gui, root, app, dialogs, calls = _setup(tmp_path, monkeypatch)
    try:
        dialogs.answer = True
        app.on_retry()
        pump(root, app)
        assert calls == {"subs": 1, "films": 0}
        dialogs.answer = False
        dialogs.log.clear()
        app.on_retry()
        pump(root, app)
        print("second click dialogs:", [(k, t[:30]) for k, t in dialogs.log], "calls:", calls)
        assert any(k == "showwarning" and "设置已改变" in t for k, t in dialogs.log)
        assert calls == {"subs": 1, "films": 0}
    finally:
        close(root, app)


def test_c3_preview_stage_settings_change_blocks_retry(tmp_path, monkeypatch):
    lab = Lab(tmp_path, _films())
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert enabled(app, "retry")
        app.settings = replace(app.settings, sources=tuple(replace(s, enabled=s.source_id != "javdb")
                                                           for s in app.settings.sources))
        app._on_paths_changed()
        assert not enabled(app, "retry") and app.round is None
        app.on_retry()                       # 即使绕过按钮直接调用
        pump(root, app)
        assert app.round is None and app.run is None and app.base_run is None
    finally:
        close(root, app)
