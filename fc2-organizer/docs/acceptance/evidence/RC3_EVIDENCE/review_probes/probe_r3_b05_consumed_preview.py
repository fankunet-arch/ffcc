"""R3-01 探针：B05“预览阶段重试”在 preview_retry 失败 / 被停止后，界面仍保留已被 skip_execution 消费的旧预览。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -p no:cacheprovider

期望（正确实现）：重试失败 / 停止后，旧预览要么仍可执行，要么被丢弃（“整理”“重试”按钮不可用）。
实际（929a713）：按钮仍可用；点“整理”→ P4 OrchestrationConsumedError（界面显示“未预期错误”），并在 journal/ 留下
一个 state=started 的执行记录；再点“重试失败项”同样报 OrchestrationConsumedError。
"""

from __future__ import annotations

import json

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump


def _fail_then_ok(film):
    table = dict(film.scripts)
    return with_outcomes(film, {sid: (fail_outcome("NOT_FOUND"), *table[sid]) for sid in table})


def _films():
    return [success_film("ok", "FC2-PPV-1390001.mp4", "FC2-1390001"),
            _fail_then_ok(success_film("late", "FC2-PPV-1390002.mp4", "FC2-1390002"))]


def _journals(lab):
    d = lab.home / "journal"
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("run-*.json"))] if d.is_dir() else []


def test_retry_preview_failure_leaves_a_consumed_preview_executable(tmp_path, monkeypatch):
    lab = Lab(tmp_path, _films())
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    flags = install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert enabled(app, "organize") and enabled(app, "retry")
        flags["on"] = True                       # 重试轮的前置检查失败（例如 Amane 宿主暂时不可达）
        app.on_retry()
        pump(root, app)
        print("after failed retry: organize enabled =", enabled(app, "organize"), "retry enabled =", enabled(app, "retry"))
        print("dialogs:", dialogs.log[-1:])
        flags["on"] = False
        dialogs.log.clear()
        app.on_organize()                        # 用户看到“整理”可用，点击
        pump(root, app)
        print("organize dialogs:", dialogs.log)
        print("status:", app.status_var.get())
        print("journals:", [(j["state"], len(j["entries"])) for j in _journals(lab)])
        print("library files:", lab.tree(lab.library))
        # 断言“缺陷存在”的观测结果（开发者修复后本断言应失败 → 改为期望正确行为）
        assert any("OrchestrationConsumedError" in text for _k, text in dialogs.log)
        assert any(j["state"] == "started" for j in _journals(lab))
        dialogs.log.clear()
        app.on_retry()
        pump(root, app)
        print("retry again dialogs:", dialogs.log)
        assert any("OrchestrationConsumedError" in text for _k, text in dialogs.log)
    finally:
        close(root, app)


def test_stopping_the_retry_preview_leaves_a_consumed_preview_executable(tmp_path, monkeypatch):
    """同样的状态也可由用户点击“停止”（取消重试中的元数据获取）触发。"""
    import asyncio

    lab = Lab(tmp_path, _films())
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        session = app.session
        original = session.preview_retry

        async def slow_retry(*a, **k):
            await asyncio.sleep(5)               # 模拟较慢的来源：用户在此期间点“停止”
            return await original(*a, **k)

        session.preview_retry = slow_retry
        app.on_retry()
        import time
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        app.on_stop()                            # 元数据阶段：future.cancel()
        pump(root, app)
        print("after stop: organize enabled =", enabled(app, "organize"))
        assert enabled(app, "organize")
        dialogs.log.clear()
        app.on_organize()
        pump(root, app)
        print("organize dialogs:", dialogs.log)
        assert any("OrchestrationConsumedError" in text for _k, text in dialogs.log)
    finally:
        close(root, app)
