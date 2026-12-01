"""R3D2-02 探针：测试进行中关闭并重新打开“设置”，再点“测试”——新对话框没有任何反馈（标签不显示“测试中”，结果出来后也不更新）。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider
断言的是现象存在（passed = 复现）。
"""

from __future__ import annotations

import asyncio
import gc
import time

from app_v1._support import Lab
from app_rc3._gui_support import close, make_app


def test_reopened_dialog_gives_no_feedback(tmp_path, monkeypatch):
    gc.collect()
    lab = Lab(tmp_path, [])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)

    async def slow_test(settings, source_id, **kw):
        from fc2_organizer_app.engines import SourceTestResult
        await asyncio.sleep(1.0)
        return SourceTestResult(source_id, "ok", "success", time.time(), 1000.0)

    monkeypatch.setattr(gui, "run_source_test", slow_test)
    second = None
    try:
        first = gui.SettingsDialog(app)
        first.test(["fc2db_net"])
        root.update()
        first.top.destroy()
        second = gui.SettingsDialog(app)
        label = second.source_rows["fc2db_net"][2]
        before = label.get()
        second.test(["fc2db_net"])
        during = label.get()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        after = label.get()
        print("label before / after click / after completion:", repr(before), repr(during), repr(after))
        assert before == during == after == "尚未测试"
    finally:
        if second is not None:
            second.top.destroy()
        close(root, app)
