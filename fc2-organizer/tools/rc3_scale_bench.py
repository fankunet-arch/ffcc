"""rc3 工作包 G02 / G03：批量规模与性能记录（合成媒体 + 受控来源；不联网、不下载真实视频）。

每个规模在独立子进程中运行（峰值内存互不影响），驱动真实的 ``OrganizerSession``（真实 P4 预览 / 执行器 / 日志 / 字幕），
来源为脚本化来源（与验收测试同一套），图片经 MockTransport。可对任意代码树运行（``--tree``），用于 rc2 / rc3 对比。

    python tools/rc3_scale_bench.py --tree <fc2-organizer 目录> --scales 10,50,500,5000 --out <JSONL>
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def _peak_working_set() -> int:
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    if not kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return -1
    return counters.PeakWorkingSetSize


def child(tree: Path, n: int, work: Path) -> dict:
    sys.path[:0] = [str(tree / "src"), str(tree / "tests")]
    import asyncio

    from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
    from phase4_acceptance._corpus import image_url
    from fc2_organizer_app import workflow

    films, extras = [], []
    for i in range(n):
        key = f"b{i}"
        folder = f"下载/批次{i % 7}/España ñ{i % 3}"
        number = f"FC2-{2000000 + i}"
        if i % 20 == 19:                                        # 5%：不是 FC2 的视频
            extras.append(f"{folder}/vacaciones-{i}.mp4")
            continue
        images = dict(poster=(), fanart=(), extra=(),
                      thumb=(image_url(key, "thumb", 0, "404" if i % 100 == 7 else "ok"),))
        film = success_film(key, f"[广告] FC2-PPV-{2000000 + i} 1080p.mp4", number, directory=folder, size=8,
                            images=images)
        if i % 50 == 3:                                          # 2%：所有来源都没有元数据
            film = with_outcomes(film, {s: (fail_outcome("NOT_FOUND"),) for s in ("fc2db_net", "javdb", "av123")})
        films.append(film)
    lab = Lab(work, films)
    for rel in extras:
        lab.write(rel, b"v")
    for i, film in enumerate(films):
        if i % 10 == 0:                                          # 10%：带字幕
            lab.write(f"{film.directory}/[广告] FC2-PPV-{film.number[4:]} 1080p.zh.srt", b"sub")
    record = {"n": n, "fc2_files": len(films), "other_files": len(extras)}
    windowed = hasattr(workflow, "next_window")

    async def scenario():
        async with lab.session() as session:
            t0, c0 = time.perf_counter(), time.process_time()
            discovery = session.scan(str(lab.src))
            record["scan_s"] = round(time.perf_counter() - t0, 3)
            record["discovered"] = len(discovery.items)
            preview_s = execute_s = 0.0
            codes: dict[str, int] = {}
            previewed: set[str] = set()
            windows = 0
            while True:
                if windowed:
                    window, remaining = workflow.next_window(discovery.items, previewed, 1000)
                else:
                    window, remaining = discovery.items, 0
                if not window:
                    break
                windows += 1
                previewed |= {os.path.normcase(i.source_path) for i in window}
                t = time.perf_counter()
                try:
                    round_ = await session.preview(window, discovery=discovery)
                except Exception as exc:   # noqa: BLE001 - 记录（rc2 在 2000 以上会整批失败）
                    record["preview_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
                    break
                preview_s += time.perf_counter() - t
                t = time.perf_counter()
                run = await session.execute(round_)
                execute_s += time.perf_counter() - t
                from fc2_organizer_app.report import result_rows
                for row in result_rows(run):
                    key = getattr(row, "status_code", "") or row.status[:2]
                    codes[key] = codes.get(key, 0) + 1
                if not remaining:
                    break
                discovery = session.scan(str(lab.src))
            record.update(preview_s=round(preview_s, 3), execute_s=round(execute_s, 3), windows=windows,
                          cpu_s=round(time.process_time() - c0, 3), outcomes=codes)

    t_all = time.perf_counter()
    asyncio.run(scenario())
    record["total_s"] = round(time.perf_counter() - t_all, 3)
    record["organized_media"] = sum(1 for f in lab.tree(lab.library) if f.endswith(".mp4"))
    record["left_in_source"] = sum(1 for f in lab.tree(lab.src) if f.endswith(".mp4"))
    record["peak_working_set_mb"] = round(_peak_working_set() / 1024 / 1024, 1)
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tree", required=True)
    parser.add_argument("--scales", default="10,50,500,5000")
    parser.add_argument("--out")
    parser.add_argument("--label", default="")
    parser.add_argument("--child", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--work", help=argparse.SUPPRESS)
    args = parser.parse_args()
    tree = Path(args.tree).resolve()
    if args.child is not None:
        print(json.dumps(child(tree, args.child, Path(args.work)), ensure_ascii=False))
        return 0
    if not args.out:
        parser.error("--out is required")
    rows = []
    for n in (int(x) for x in args.scales.split(",")):
        with tempfile.TemporaryDirectory(prefix=f"ffcc-bench-{n}-") as work:
            env = {**os.environ, "PYTHONUTF8": "1"}
            completed = subprocess.run([sys.executable, __file__, "--tree", str(tree), "--child", str(n), "--work", work],
                                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            line = completed.stdout.strip().splitlines()[-1] if completed.stdout.strip() else ""
            try:
                row = json.loads(line)
            except ValueError:
                row = {"n": n, "error": (completed.stderr or completed.stdout)[-800:]}
        row.update(label=args.label, tree=str(tree), python=sys.version.split()[0],
                   at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
