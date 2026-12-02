"""rc3 图形界面测试夹具：真实 Tk 窗口（隐藏）+ 真实 ``OrganizerApp`` + 合成现场（``app_v1._support.Lab``）。

``OrganizerSession`` 被替换为同一个类的子类：只把元数据引擎 / 图片客户端换成 ``Lab`` 的脚本化来源与 MockTransport，
其余（P4 预览、执行器、日志、字幕）全部是生产代码。对话框被替换为记录器（默认“是”）。
"""

from __future__ import annotations

import gc
import time
from dataclasses import replace

import httpx
import pytest

from fc2_organizer.images.transport import HttpxImageClient
from fc2_organizer_app.engines import EngineBundle, EngineError, ProgressEngine
from fc2_organizer_app.settings import AppSettings
from fc2_organizer_app.workflow import OrganizerSession


class Dialogs:
    def __init__(self) -> None:
        self.log: list[tuple[str, str]] = []
        self.answer = True

    def install(self, monkeypatch, gui) -> None:
        for name in ("showinfo", "showwarning", "showerror"):
            monkeypatch.setattr(gui.messagebox, name, lambda *a, _n=name, **k: self.log.append((_n, " ".join(map(str, a)))))
        monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: self.log.append(("askyesno", " ".join(map(str, a)))) or self.answer)


def install_lab_session(monkeypatch, gui, lab, *, fail_preflight: dict | None = None):
    """``gui.OrganizerSession`` → 使用 ``lab`` 的脚本化来源；``fail_preflight["on"] = True`` 时下一次预览在前置检查失败。"""
    flags = fail_preflight if fail_preflight is not None else {"on": False}

    class LabSession(OrganizerSession):
        def __init__(self, settings, library_root, *, home=None):
            async def preflight():
                if flags["on"]:
                    raise EngineError("测试：来源前置检查失败")
            bundle = EngineBundle(engine=ProgressEngine(lab.sources.engine()), mode="builtin", _closers=(),
                                  preflight=preflight)
            client = HttpxImageClient(transport=httpx.MockTransport(lab.routes.handler))
            super().__init__(AppSettings(name_with_title=False), library_root, home=home, engine_bundle=bundle, image_client=client)

    monkeypatch.setattr(gui, "OrganizerSession", LabSession)
    return flags


def make_app(monkeypatch, lab):
    # R3D2-01：先在主线程回收上一个用例留下的 Tk 对象（失败用例的回溯会保留它们），
    # 否则它们可能在下一个用例的工作线程中被回收、调用已销毁的解释器而卡住该线程
    gc.collect()
    tkinter = pytest.importorskip("tkinter")
    from fc2_organizer_app import gui
    try:
        root = tkinter.Tk()
    except tkinter.TclError:  # pragma: no cover - 无桌面
        pytest.skip("no display")
    root.withdraw()
    dialogs = Dialogs()
    dialogs.install(monkeypatch, gui)
    monkeypatch.setattr(gui.OrganizerApp, "_check_pending", lambda self: None)
    app = gui.OrganizerApp(root, lab.home)
    app.settings = replace(app.settings, name_with_title=False)   # rc6：这些用例验证旧的 <番号> 布局（带标题布局见 tests/app_rc6）
    app.source_var.set(str(lab.src))
    app.library_var.set(str(lab.library))
    return gui, root, app, dialogs


def pump(root, app, *, timeout: float = 30.0) -> None:
    """处理 Tk 事件直到后台任务结束（``busy`` 为假且没有待处理结果）。"""
    deadline = time.monotonic() + timeout
    root.update()
    while time.monotonic() < deadline:
        root.update()
        if not app.busy and app.events.empty():
            root.update()
            return
        time.sleep(0.01)
    raise AssertionError("GUI task did not finish in time")


def enabled(app, key: str) -> bool:
    return not app.buttons[key].instate(["disabled"])


def close(root, app) -> None:
    try:
        app._finish_close()
    except Exception:  # pragma: no cover
        root.destroy()
