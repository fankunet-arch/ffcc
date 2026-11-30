"""rc3 交付：实际运行的图形界面截图（真实 OrganizerApp 窗口；合成媒体文件 + 脚本化来源，不联网、不碰真实媒体库）。

截图用 Win32 ``PrintWindow`` 抓取真实窗口，PNG 用标准库 zlib 编码（本机没有 Pillow）。每张截图同时记录其场景说明。

    python tools/rc3_gui_screenshots.py --out <目录>
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import struct
import sys
import tempfile
import time
import zlib
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]


def _png(width: int, height: int, bgra: bytes) -> bytes:
    rows = bytearray()
    stride = width * 4
    for y in range(height):
        line = bgra[y * stride:(y + 1) * stride]
        rows.append(0)
        for x in range(0, stride, 4):
            rows += bytes((line[x + 2], line[x + 1], line[x]))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def capture(hwnd: int, path: Path) -> tuple[int, int]:
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    rect = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    hdc = user32.GetWindowDC(wintypes.HWND(hwnd))
    memdc = gdi32.CreateCompatibleDC(hdc)
    bitmap = gdi32.CreateCompatibleBitmap(hdc, width, height)
    gdi32.SelectObject(memdc, bitmap)
    user32.PrintWindow(wintypes.HWND(hwnd), memdc, 2)   # PW_RENDERFULLCONTENT

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(memdc, bitmap, 0, height, buffer, ctypes.byref(header), 0)
    path.write_bytes(_png(width, height, buffer.raw))
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(wintypes.HWND(hwnd), hdc)
    return width, height


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # 不改变 DPI 感知：与安装后的 python.exe / pythonw.exe 相同（DPI unaware，由 Windows 缩放），截图即用户看到的布局
    import tkinter as tk

    import httpx

    from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
    from fc2_organizer.images.transport import HttpxImageClient
    from fc2_organizer_app import gui
    from fc2_organizer_app.engines import EngineBundle, ProgressEngine
    from fc2_organizer_app.settings import AppSettings
    from fc2_organizer_app.workflow import OrganizerSession
    from phase4_acceptance._corpus import image_url

    work = Path(tempfile.mkdtemp(prefix="ffcc-shots-"))
    films = [success_film("a", "[广告] FC2-PPV-3000001 [HD].mp4", "FC2-3000001", directory="下载/España"),
             success_film("b", "fc2ppv_3000002.mkv", "FC2-3000002", directory="下载/批次 2"),
             success_film("c", "FC2-PPV-3000003.mp4", "FC2-3000003", directory="下载",
                          images=dict(poster=(image_url("c", "poster", 0, "404"),), fanart=(), thumb=(), extra=())),
             with_outcomes(success_film("d", "FC2-PPV-3000004.mp4", "FC2-3000004", directory="下载"),
                           {s: (fail_outcome("NOT_FOUND"),) for s in ("fc2db_net", "javdb", "av123")}),
             success_film("e", "FC2-PPV-3000005 FC2-PPV-3000006.mp4", "FC2-3000005", directory="下载")]
    lab = Lab(work, films)
    lab.write("下载/España/[广告] FC2-PPV-3000001 [HD].zh.srt", b"sub")
    lab.write("下载/vacaciones 2024.mp4", b"v")

    class LabSession(OrganizerSession):
        def __init__(self, settings, library_root, *, home=None):
            bundle = EngineBundle(engine=ProgressEngine(lab.sources.engine()), mode="builtin", _closers=())
            client = HttpxImageClient(transport=httpx.MockTransport(lab.routes.handler))
            super().__init__(AppSettings(), library_root, home=home, engine_bundle=bundle, image_client=client)

    gui.OrganizerSession = LabSession
    gui.build_engine = lambda settings, home: EngineBundle(engine=ProgressEngine(lab.sources.engine()), mode="builtin",
                                                          _closers=())
    import fc2_organizer.images.transport as transport
    real_client = transport.HttpxImageClient
    transport.HttpxImageClient = lambda: real_client(transport=httpx.MockTransport(lab.routes.handler))
    gui.messagebox.askyesno = lambda *a, **k: True
    for name in ("showinfo", "showwarning", "showerror"):
        setattr(gui.messagebox, name, lambda *a, **k: None)
    gui.OrganizerApp._check_pending = lambda self: None

    root = tk.Tk()
    app = gui.OrganizerApp(root, lab.home)
    app.source_var.set(str(lab.src))
    app.library_var.set(str(lab.library))
    shots = []

    def settle(condition=lambda: True, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            root.update()
            if condition():
                break
            time.sleep(0.02)
        for _ in range(20):
            root.update()
            time.sleep(0.02)

    def shot(window, name, note):
        window.update()
        hwnd = int(window.wm_frame(), 16)
        size = capture(hwnd, out / name)
        shots.append({"file": name, "note": note, "size": size})

    root.deiconify()
    root.lift()
    settle()
    app.on_scan()
    settle(lambda: not app.busy and app.table.get_children())
    shot(root, "01-scan.png", "后台扫描完成：识别番号 / 未识别（合成文件，中文与西班牙文路径）")
    app.on_preview()
    settle(lambda: not app.busy and app.round is not None)
    first = app.table.get_children()[0]
    app.table.selection_set(first)
    settle()
    shot(root, "02-preview.png", "预览：可整理 / 阻塞（多番号）/ 未就绪（元数据失败）、资料缺口与字幕归属")
    app.on_organize()
    settle(lambda: not app.busy and app.run is not None)
    shot(root, "03-result.png", "整理结果：成功 / 部分成功（图片下载失败）/ 失败 / 阻塞，可重试")
    (lab.library / "FC2-3000001" / "fanart.jpg").unlink(missing_ok=True)
    window = gui.RescrapeWindow(app)
    window.dir_var.set(str(lab.library))
    window.on_scan()
    settle(lambda: window.future is None and window.scan is not None)
    shot(window.top, "04-rescrape-scan.png", "批量重刮：只读扫描媒体库，列出每部影片缺失的附属文件")
    window.on_run(False)
    settle(lambda: window.future is None and window.outcomes is not None)
    shot(window.top, "05-rescrape-result.png", "批量重刮：只补缺失文件的结果（不覆盖、不移动视频）")
    window.close()
    dialog = gui.SettingsDialog(app)
    settle()
    shot(dialog.top, "06-settings-sources.png", "设置：来源启用 / 地址 / 恢复默认 / 单来源与全部来源测试 / 每轮预览条目数")
    dialog.top.destroy()
    (out / "SCREENSHOTS.json").write_text(json.dumps({"captured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                                       "data": "合成媒体文件 + 脚本化来源（测试夹具），真实 OrganizerApp 窗口",
                                                       "shots": shots}, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    print(json.dumps(shots, ensure_ascii=False))
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
