"""rc3 E01 / G02：图形界面在大目录下的响应（真实 Tk 窗口 + 真实 OrganizerApp + 合成文件 + 脚本化来源）。

测量 Tk 事件循环的最大停顿（每 10 ms 一个计时回调，记录相邻两次回调的最大间隔）：扫描 N 个文件、预览 M 个文件、填充表格。
可对 rc2 / rc3 代码树运行（``--tree``）。

    python tools/rc3_gui_bench.py --tree <fc2-organizer> --files 5000 --preview 1000 --out <JSONL>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path


def run(tree: Path, files: int, preview: int, work: Path) -> dict:
    sys.path[:0] = [str(tree / "src"), str(tree / "tests")]
    import tkinter as tk

    import httpx

    from app_v1._support import Lab, success_film
    from fc2_organizer.images.transport import HttpxImageClient
    from fc2_organizer_app import gui
    from fc2_organizer_app.engines import EngineBundle, ProgressEngine
    from fc2_organizer_app.settings import AppSettings
    from fc2_organizer_app.workflow import OrganizerSession

    films = [success_film(f"g{i}", f"FC2-PPV-{2100000 + i}.mp4", f"FC2-{2100000 + i}", size=8,
                          directory=f"层{i % 10}/子{i % 7}", images={}) for i in range(files)]
    lab = Lab(work / "scan", films)
    small = Lab(work / "preview", films[:preview])

    def session_class(target):
        class LabSession(OrganizerSession):
            def __init__(self, settings, library_root, *, home=None):
                bundle = EngineBundle(engine=ProgressEngine(target.sources.engine()), mode="builtin", _closers=())
                client = HttpxImageClient(transport=httpx.MockTransport(target.routes.handler))
                super().__init__(AppSettings(), library_root, home=home, engine_bundle=bundle, image_client=client)
        return LabSession

    for name in ("showinfo", "showwarning", "showerror"):
        setattr(gui.messagebox, name, lambda *a, **k: None)
    gui.messagebox.askyesno = lambda *a, **k: False
    gui.OrganizerApp._check_pending = lambda self: None
    root = tk.Tk()
    root.withdraw()
    app = gui.OrganizerApp(root, lab.home)
    result = {"files": files, "preview_items": preview, "tree": str(tree)}
    gaps = {"max": 0.0}
    last = [time.perf_counter()]

    def tick():
        now = time.perf_counter()
        gaps["max"] = max(gaps["max"], now - last[0])
        last[0] = now
        root.after(10, tick)

    def measure(label, action, done):
        gaps["max"] = 0.0
        root.update()
        last[0] = time.perf_counter()
        started = time.perf_counter()
        action()
        while not done():
            root.update()
            time.sleep(0.002)
        root.update()
        result[f"{label}_s"] = round(time.perf_counter() - started, 3)
        result[f"{label}_max_ui_stall_ms"] = round(gaps["max"] * 1000, 1)

    root.after(10, tick)
    gui.OrganizerSession = session_class(lab)
    app.source_var.set(str(lab.src))
    app.library_var.set(str(lab.library))
    measure("scan", app.on_scan, lambda: not app.busy and len(app.table.get_children()) >= files)
    gui.OrganizerSession = session_class(small)
    app.source_var.set(str(small.src))
    app.library_var.set(str(small.library))
    measure("preview", app.on_preview, lambda: not app.busy and app.round is not None)
    result["preview_rows"] = len(app.table.get_children())
    try:
        app._finish_close()
    except Exception:  # noqa: BLE001
        pass
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tree", required=True)
    parser.add_argument("--files", type=int, default=5000)
    parser.add_argument("--preview", type=int, default=1000)
    parser.add_argument("--out", required=True)
    parser.add_argument("--label", default="")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ffcc-guibench-") as work:
        row = run(Path(args.tree).resolve(), args.files, args.preview, Path(work))
    row.update(label=args.label, at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    print(json.dumps(row, ensure_ascii=False))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    os._exit(0)   # 后台事件循环线程为守护线程；立即退出，避免等待


if __name__ == "__main__":
    sys.exit(main())
