# -*- coding: utf-8 -*-
"""FFCC 脏数据修复工具（rc10 工具修正；独立、只用标准库 + 可选 Pillow）。修复媒体库里 rc7 / rc8 / rc9 留下的几类问题：

  播放器（Jellyfin）给**每部影片**生成一个缩略图文件夹：``<影片主名>.trickplay\\320 - 10x10\\0.jpg``、``1.jpg`` …（每张 10 × 10 个小截图拼成）。
  它们不是封面 / 截图；正确位置就是上面这个，影片改名时文件夹也要跟着改名。

  ① 形态 A：被旧配对工具当成普通图片，改名成 ``<作品名>-image<K>.jpg`` 放进了作品目录。本工具按图片**内容**识别（尺寸能整除 10、
     小图之间有拼接缝、每部影片最后一张之前格子都是满的），有多部影片（-cd1 / -cd2 …）时先按“最后一张有空格”和影片时长把拼图分给各部影片
     （旧工具把各部的拼图首尾相接编号），再还原到 ``<影片主名>.trickplay\\320 - 10x10\\``；超过 10 张时旧工具按字符串顺序编号
     （0,1,10,11,…,2），本工具按同样的顺序还原原来的编号。没有 Pillow 就不识别图片。
  ② 形态 B：rc9 的修复 / 配对工具把拼图放在 ``<作品目录>\\320 - 10x10\\``（位置不对）。整个文件夹搬到 ``<影片主名>.trickplay\\320 - 10x10``；
     作品目录里有多部影片时，按拼图张数和影片时长判断属于哪一部，判断不了就不动。
  ③ 目录名里重复了番号：``FC2-2213597 Fc2-Ppv 2213597 Weekend Limited …`` → ``FC2-2213597 Weekend Limited …``。
     作品目录里以旧目录名开头的文件（影片、NFO、-poster / -fanart / -thumb / -image<K>、-cd<N>、字幕）和 ``….trickplay`` 文件夹一起改名；NFO 里的标题文字不动。

安全：先预览、逐项勾选、确认后才改；全部是“改名 / 同盘移动”，不覆盖任何已存在的文件；每一步写入日志 CSV，可用“撤销”按日志还原。

用法：双击 ``start_dirty_repair.cmd``；或  python ffcc_dirty_repair.py <媒体库目录>  （只预览）  [--apply 执行]  [--undo <日志.csv>]
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ffcc_sheet_detect import (TRICKPLAY_SUFFIX, PillowMissing, SheetInfo, VideoInfo, analyze_sheet, assign_groups,  # noqa: E402
                               have_pillow, is_sheet_file_name, is_trickplay_dir_name, list_videos, split_sheets,
                               string_order, strip_leading_number, video_order_problem)

OK = "可修复"
_WORK_RE = re.compile(r"^FC2-([0-9]{5,8})(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)
_SHEET_NAME_RE = re.compile(r"^(?P<stem>.+)-image(?P<k>[0-9]+)(?P<ext>\.(?:jpg|jpeg|png|webp))$", re.IGNORECASE)
MAX_SHEETS = 200
IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})


@dataclass
class Row:
    kind: str                       # "sheet" 缩略图拼图 / "trickdir" 缩略图文件夹整体搬位置 / "rename" 目录名重复番号
    work_dir: str                   # 扫描时的作品目录
    old: str                        # 源路径（拼图文件 / 作品目录）
    new: str                        # 目标路径
    status: str = OK
    note: str = ""
    selected: bool = field(default=False)
    detail: str = ""                # 预览里显示的“旧 → 新”

    @property
    def movable(self) -> bool:
        return self.status == OK


def _work_dirs(library: str, max_depth: int = 3) -> list[str]:
    found: list[str] = []

    def walk(directory: str, depth: int) -> None:
        try:
            names = sorted(os.listdir(directory), key=str.casefold)
        except OSError:
            return
        for name in names:
            path = os.path.join(directory, name)
            if not os.path.isdir(path) or os.path.islink(path):
                continue
            if _WORK_RE.match(name):
                found.append(path)
            elif depth < max_depth:
                walk(path, depth + 1)

    walk(library, 1)
    return found


def _image_names(directory: str) -> list[str]:
    try:
        return sorted(n for n in os.listdir(directory)
                      if os.path.splitext(n)[1].lower() in IMAGE_EXTENSIONS and os.path.isfile(os.path.join(directory, n)))
    except OSError:
        return []


def _target_for(work_dir: str, video: VideoInfo, folder: str) -> str:
    """Jellyfin 的位置：``<作品目录>\\<影片主名>.trickplay\\<宽> - 10x10``（每部影片各有一个）。"""
    return os.path.join(work_dir, video.stem + TRICKPLAY_SUFFIX, folder)


def _image_k_rows(work_dir: str, names: list[str], warnings: list[str]) -> list[Row]:
    """形态 A：被旧配对工具当成普通图片的拼图 ``<作品名>-image<K>.jpg``。多部影片（-cd1 / -cd2 …）时，各部的拼图是首尾相接编号的，
    要先按“最后一张有空格”和影片时长把它们分给各部影片，再各自还原到 ``<影片主名>.trickplay\\320 - 10x10\\``。"""
    candidates = []
    for name in names:
        match = _SHEET_NAME_RE.match(name)
        if match and os.path.isfile(os.path.join(work_dir, name)):
            candidates.append((int(match.group("k")), name, match.group("ext").lower()))
    if not candidates:
        return []
    if not have_pillow():
        warnings.append("没有 Pillow：无法识别快速缩略图，只处理目录名重复番号。请用 FFCC 安装目录自带的 Python 运行。")
        return []
    sheets: list[tuple[int, str, str, SheetInfo]] = []
    for k, name, ext in sorted(candidates):
        try:
            info, _why = analyze_sheet(os.path.join(work_dir, name))
        except PillowMissing:
            return []
        if info is not None:
            sheets.append((k, name, ext, info))
    if not sheets or len(sheets) > MAX_SHEETS:
        return []
    videos = list_videos(work_dir, names)
    extensions = {ext for _k, _n, ext, _i in sheets}
    sizes = {(i.width, i.height) for _k, _n, _e, i in sheets}
    problem, caution = "", ""
    segments: list[int] = []
    if len(extensions) > 1 or len(sizes) > 1:
        problem = "这些拼图的扩展名或尺寸不一致，不自动恢复"
    elif not videos:
        problem = "作品目录里没有影片，不知道这些拼图属于哪一部"
    else:
        problem = video_order_problem(videos)
    if not problem:
        partial = [info.trailing_empty > 2 or info.empty_tiles > 10 for _k, _n, _e, info in sheets]
        found, note = split_sheets(partial, [v.expected for v in videos])
        if found is None:
            problem = note
        else:
            segments, caution = found, note
    folder = sheets[0][3].folder_name
    ext = sorted(extensions)[0]
    rows: list[Row] = []
    start = 0
    for index, video in enumerate(videos if not problem else []):
        size = segments[index]
        target_dir = _target_for(work_dir, video, folder)
        originals = string_order(size)                  # 这一段里第 p 张原来的编号 = originals[p]
        blocked = f"“{video.stem}{TRICKPLAY_SUFFIX}\\{folder}”已经存在，不覆盖、不混合" if os.path.lexists(target_dir) else ""
        for position in range(size):
            _k, name, _e, info = sheets[start + position]
            row = Row("sheet", work_dir, os.path.join(work_dir, name), os.path.join(target_dir, f"{originals[position]}{ext}"),
                      detail=f"{name}  →  {video.stem}{TRICKPLAY_SUFFIX}\\{folder}\\{originals[position]}{ext}")
            if blocked:
                row.status, row.note = "不处理", blocked
            else:
                row.note = f"属于 {video.name}；拼图 {info.width}×{info.height}" + (f"；{caution}" if caution else "")
            rows.append(row)
        start += size
    if problem:
        for _k, name, _e, _info in sheets:
            rows.append(Row("sheet", work_dir, os.path.join(work_dir, name), "", status="不处理", note=problem,
                            detail=f"{name}  →  （{folder} 里的拼图）"))
    return rows


def _folder_rows(work_dir: str, names: list[str], warnings: list[str], blocked_by_images: bool) -> list[Row]:
    """形态 B：``<作品目录>\\320 - 10x10\\0.jpg …`` 直接放在作品目录里（rc9 的修复 / 配对工具这样放的）。
    正确位置是 ``<影片主名>.trickplay\\320 - 10x10``；整个文件夹搬过去（一次改名，里面的拼图原样不动）。"""
    rows: list[Row] = []
    for name in names:
        folder_path = os.path.join(work_dir, name)
        if not is_trickplay_dir_name(name) or not os.path.isdir(folder_path) or os.path.islink(folder_path):
            continue
        try:
            inside = sorted(os.listdir(folder_path))
        except OSError:
            continue
        sheet_files = [n for n in inside if is_sheet_file_name(n) and os.path.splitext(n)[1].lower() in IMAGE_EXTENSIONS]
        row = Row("trickdir", work_dir, folder_path, "", detail=f"{name}\\  →  （<影片主名>{TRICKPLAY_SUFFIX}\\{name}\\）")
        problem = ""
        if not sheet_files:
            continue
        if len(sheet_files) != len(inside) or any(os.path.isdir(os.path.join(folder_path, n)) for n in inside):
            problem = "文件夹里还有别的文件，不整体搬动"
        elif blocked_by_images:
            problem = "作品目录里还有 -image<K> 拼图，先处理那些再扫描"
        elif not have_pillow():
            warnings.append("没有 Pillow：无法核对“320 - 10x10”文件夹里的图片内容，这个文件夹不处理。请用 FFCC 安装目录自带的 Python 运行。")
            continue
        else:
            numbers = sorted(int(os.path.splitext(n)[0]) for n in sheet_files)
            if numbers != list(range(len(numbers))) or len({os.path.splitext(n)[1].lower() for n in sheet_files}) != 1:
                problem = "拼图编号不连续或扩展名不一致，不自动搬动"
            else:
                for n in sheet_files:
                    try:
                        info, _why = analyze_sheet(os.path.join(folder_path, n))
                    except PillowMissing:
                        info = None
                    if info is None:
                        problem = f"{n} 不像快速缩略图的拼图，不整体搬动"
                        break
        if not problem:
            videos = list_videos(work_dir, names)
            problem = "作品目录里没有影片，不知道这个文件夹属于哪一部" if not videos else video_order_problem(videos)
            if not problem:
                chosen, why = assign_groups([len(sheet_files)], videos)
                if chosen is None:
                    problem = why
                else:
                    target = _target_for(work_dir, videos[chosen[0]], name)
                    row.new = target
                    row.detail = f"{name}\\  →  {videos[chosen[0]].stem}{TRICKPLAY_SUFFIX}\\{name}\\"
                    if os.path.lexists(target):
                        problem = f"“{videos[chosen[0]].stem}{TRICKPLAY_SUFFIX}\\{name}”已经存在，不覆盖、不混合"
                    else:
                        row.note = f"{len(sheet_files)} 张拼图，属于 {videos[chosen[0]].name}"
        if problem:
            row.status, row.note = "不处理", problem
        rows.append(row)
    return rows


def _sheet_rows(work_dir: str, names: list[str], warnings: list[str]) -> list[Row]:
    image_rows = _image_k_rows(work_dir, names, warnings)
    return image_rows + _folder_rows(work_dir, names, warnings, blocked_by_images=bool(image_rows))


def _companion_names(work_dir: str, old_name: str, names: list[str]) -> list[str]:
    """作品目录里以旧目录名开头的文件，和同样以它开头的 ``….trickplay`` 文件夹（影片改名，缩略图文件夹要跟着改名）。"""
    result = []
    for name in names:
        if not name.startswith(old_name) or not (len(name) == len(old_name) or name[len(old_name)] in ".-"):
            continue
        path = os.path.join(work_dir, name)
        if os.path.isfile(path) or (os.path.isdir(path) and not os.path.islink(path) and name.lower().endswith(TRICKPLAY_SUFFIX)):
            result.append(name)
    return result


def _rename_row(work_dir: str, names: list[str]) -> Row | None:
    old_name = os.path.basename(work_dir)
    match = _WORK_RE.match(old_name)
    if not match:
        return None
    number = f"FC2-{match.group(1)}"
    title = (match.group(2) or "").strip()
    new_title = strip_leading_number(title, number).strip(" .")
    if new_title == title:
        return None
    new_name = f"{number} {new_title}" if new_title else number
    parent = os.path.dirname(work_dir)
    new_path = os.path.join(parent, new_name)
    files = _companion_names(work_dir, old_name, names)
    row = Row("rename", work_dir, work_dir, new_path, detail=f"{old_name}  →  {new_name}")
    if os.path.lexists(new_path):
        row.status, row.note = "不处理", "改名后的目录已经存在，不合并、不覆盖"
    else:
        row.note = f"同时改名 {len(files)} 个文件 / 缩略图文件夹"
    return row


def scan(library: str, progress=None) -> tuple[list[Row], list[str]]:
    library = os.path.abspath(library)
    if not os.path.isdir(library):
        raise ValueError("媒体库目录不存在")
    rows: list[Row] = []
    warnings: list[str] = []
    for index, work_dir in enumerate(_work_dirs(library), 1):
        if progress and index % 50 == 0:
            progress(index)
        try:
            names = sorted(os.listdir(work_dir), key=str.casefold)
        except OSError:
            continue
        rows.extend(_sheet_rows(work_dir, names, warnings))
        rename = _rename_row(work_dir, names)
        if rename:
            rows.append(rename)
    for row in rows:
        row.selected = row.movable
    return rows, sorted(set(warnings))


# ---- 执行 / 撤销 ------------------------------------------------------------------------------------------------------------------

def _rename_no_overwrite(old: str, new: str) -> tuple[bool, str]:
    if not os.path.lexists(old):
        return False, "源已不存在"
    if os.path.lexists(new):
        return False, "目标已存在，未覆盖"
    try:
        os.rename(old, new)                # 同一个盘：原子；目标已存在时 Windows 会拒绝
    except OSError as error:
        return False, f"改名失败：{error}"
    return True, "已完成"


def _ensure_dirs(work_dir: str, target_dir: str, record) -> bool:
    """逐层建好 ``<影片主名>.trickplay`` / ``320 - 10x10``（每建一层记一条日志，撤销时按相反顺序删空目录）。"""
    chain: list[str] = []
    current = target_dir
    while os.path.normcase(current) != os.path.normcase(work_dir) and not os.path.lexists(current):
        chain.append(current)
        current = os.path.dirname(current)
    for directory in reversed(chain):
        try:
            os.mkdir(directory)
            record("mkdir", True, "创建缩略图文件夹", "", directory)
        except OSError as error:
            record("mkdir", False, str(error), "", directory)
            return False
    return os.path.isdir(target_dir)


def execute(rows: list[Row], log_dir: str) -> dict:
    """先处理拼图（目录还是旧名），再处理目录改名（先改里面的文件和 .trickplay 文件夹，最后改目录；中途失败就不改目录）。"""
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, time.strftime("dirty_repair_%Y%m%d_%H%M%S.csv"))
    done = failed = 0
    results: list[tuple[Row, bool, str]] = []
    with open(log_path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "op", "result", "note", "old", "new"])

        def record(op: str, ok: bool, note: str, old: str, new: str) -> None:
            writer.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), op, "ok" if ok else "failed", note, old, new])
            handle.flush()

        for row in (r for r in rows if r.kind == "sheet" and r.new):
            target_dir = os.path.dirname(row.new)
            ready = _ensure_dirs(row.work_dir, target_dir, record)
            ok, note = _rename_no_overwrite(row.old, row.new) if ready else (False, "缩略图文件夹无法创建")
            record("move", ok, note, row.old, row.new)
            results.append((row, ok, note))
        for row in (r for r in rows if r.kind == "trickdir" and r.new):
            ready = _ensure_dirs(row.work_dir, os.path.dirname(row.new), record)
            ok, note = _rename_no_overwrite(row.old, row.new) if ready else (False, "影片的缩略图文件夹无法创建")
            record("move_dir", ok, note, row.old, row.new)
            results.append((row, ok, note))
        for row in (r for r in rows if r.kind == "rename"):
            old_name, new_name = os.path.basename(row.old), os.path.basename(row.new)
            ok, note = True, "已完成"
            try:
                names = sorted(os.listdir(row.old))
            except OSError as error:
                names, ok, note = [], False, f"无法读取目录：{error}"
            for name in _companion_names(row.old, old_name, names) if ok else []:
                new_file = new_name + name[len(old_name):]
                file_ok, file_note = _rename_no_overwrite(os.path.join(row.old, name), os.path.join(row.old, new_file))
                record("rename_file", file_ok, file_note, os.path.join(row.old, name), os.path.join(row.old, new_file))
                if not file_ok:
                    ok, note = False, f"文件 {name}：{file_note}；目录名未改"
                    break
            if ok:
                ok, note = _rename_no_overwrite(row.old, row.new)
                record("rename_dir", ok, note, row.old, row.new)
            results.append((row, ok, note))
    for _row, ok, _note in results:
        done += ok
        failed += not ok
    return {"done": done, "failed": failed, "log": log_path, "results": results}


def undo(log_path: str) -> dict:
    """按日志倒序还原（只还原 ``ok`` 的步骤；原位置已被占用或新位置不在了就跳过并说明）。"""
    with open(log_path, newline="", encoding="utf-8-sig") as handle:
        steps = [r for r in csv.DictReader(handle) if r["result"] == "ok"]
    restored, skipped = 0, []
    for step in reversed(steps):
        op, old, new = step["op"], step["old"], step["new"]
        if op == "mkdir":
            try:
                os.rmdir(new)                           # 只删空目录
            except OSError:
                pass
            continue
        ok, note = _rename_no_overwrite(new, old)
        if ok:
            restored += 1
        else:
            skipped.append((new, note))
    return {"restored": restored, "skipped": skipped}


# ---- 图形界面 ---------------------------------------------------------------------------------------------------------------------

SETTINGS = Path(__file__).with_name("dirty_repair_settings.json")
LOG_DIR = Path(__file__).with_name("logs")
KIND_LABEL = {"sheet": "缩略图拼图", "trickdir": "缩略图文件夹", "rename": "目录重名"}


def run_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    try:
        settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    root = tk.Tk()
    root.title("FFCC 脏数据修复工具")
    root.geometry("1180x640")
    root.minsize(760, 380)
    library_var = tk.StringVar(value=settings.get("library", ""))
    status_var = tk.StringVar(value="选好媒体库目录，点“扫描”。")
    rows: list[Row] = []
    by_item: dict[str, Row] = {}

    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    top.columnconfigure(1, weight=1)
    ttk.Label(top, text="媒体库目录：").grid(row=0, column=0, sticky="w")
    ttk.Entry(top, textvariable=library_var).grid(row=0, column=1, sticky="ew", padx=4, pady=2)

    def browse() -> None:
        chosen = filedialog.askdirectory(initialdir=library_var.get() or None, mustexist=True)
        if chosen:
            library_var.set(os.path.normpath(chosen))

    ttk.Button(top, text="浏览…", command=browse).grid(row=0, column=2)
    bar = ttk.Frame(root, padding=(8, 0))
    bar.pack(fill="x")
    scan_button = ttk.Button(bar, text="① 扫描")
    scan_button.pack(side="left")
    ttk.Button(bar, text="全选可修复", command=lambda: set_all(True)).pack(side="left", padx=(12, 0))
    ttk.Button(bar, text="全不选", command=lambda: set_all(False)).pack(side="left", padx=4)
    fix_button = ttk.Button(bar, text="② 修复选中的")
    fix_button.pack(side="left", padx=(12, 0))
    undo_button = ttk.Button(bar, text="撤销一次修复…")
    undo_button.pack(side="left", padx=(24, 0))

    holder = ttk.Frame(root, padding=8)
    holder.pack(fill="both", expand=True)
    holder.columnconfigure(0, weight=1)
    holder.rowconfigure(0, weight=1)
    columns = ("sel", "kind", "status", "work", "change", "note")
    table = ttk.Treeview(holder, columns=columns, show="headings", selectmode="browse")
    for key, title, width in (("sel", "选", 40), ("kind", "类型", 90), ("status", "状态", 80), ("work", "作品目录", 260),
                              ("change", "修改（旧 → 新）", 420), ("note", "说明", 260)):
        table.heading(key, text=title)
        table.column(key, width=width, minwidth=40, stretch=key in ("work", "change", "note"),
                     anchor="center" if key in ("sel", "kind", "status") else "w")
    yscroll = ttk.Scrollbar(holder, orient="vertical", command=table.yview)
    xscroll = ttk.Scrollbar(holder, orient="horizontal", command=table.xview)
    table.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
    table.grid(row=0, column=0, sticky="nsew")
    yscroll.grid(row=0, column=1, sticky="ns")
    xscroll.grid(row=1, column=0, sticky="ew")
    table.tag_configure("bad", foreground="#8a8a8a")
    table.tag_configure("done", foreground="#2e7d32")
    table.tag_configure("failed", foreground="#c62828")
    ttk.Label(root, textvariable=status_var, anchor="w", padding=(8, 2)).pack(fill="x")

    def refresh_row(item: str) -> None:
        row = by_item[item]
        table.item(item, values=("☑" if row.selected else ("☐" if row.movable else "—"), KIND_LABEL[row.kind], row.status,
                                 os.path.basename(row.work_dir), row.detail, row.note))

    def update_status(extra: str = "") -> None:
        movable = [r for r in rows if r.movable]
        chosen = [r for r in movable if r.selected]
        status_var.set(f"共 {len(rows)} 项：可修复 {len(movable)}，已勾选 {len(chosen)}。{extra}")

    def set_all(value: bool) -> None:
        for item, row in by_item.items():
            if row.movable:
                row.selected = value
                refresh_row(item)
        update_status()

    def toggle(_event=None, item=None) -> None:
        item = item or table.focus()
        row = by_item.get(item)
        if row and row.movable:
            row.selected = not row.selected
            refresh_row(item)
            update_status()

    def on_click(event) -> None:
        if table.identify_region(event.x, event.y) == "cell" and table.identify_column(event.x) == "#1":
            toggle(item=table.identify_row(event.y))

    table.bind("<Button-1>", on_click)
    table.bind("<space>", toggle)

    def fill(new_rows: list[Row]) -> None:
        nonlocal rows
        rows = new_rows
        table.delete(*table.get_children())
        by_item.clear()
        for row in rows:
            item = table.insert("", "end", tags=() if row.movable else ("bad",))
            by_item[item] = row
            refresh_row(item)

    def do_scan() -> None:
        try:
            SETTINGS.write_text(json.dumps({"library": library_var.get()}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        status_var.set("扫描中…（识别图片内容需要一点时间）")
        root.update_idletasks()
        try:
            found, warnings = scan(library_var.get().strip(),
                                   progress=lambda n: (status_var.set(f"扫描中…已看 {n} 个作品目录"), root.update_idletasks()))
        except ValueError as error:
            messagebox.showerror("无法扫描", str(error))
            return
        fill(found)
        update_status("  " + "；".join(warnings) if warnings else ("  没有发现需要修复的内容。" if not found else ""))

    def do_fix() -> None:
        chosen = [r for r in rows if r.movable and r.selected]
        if not chosen:
            messagebox.showinfo("没有可修复的项", "没有勾选任何可修复的项。")
            return
        if not messagebox.askyesno("确认修复", f"将处理 {len(chosen)} 项（改名 / 同盘移动，不覆盖，写日志，可撤销）。\n建议先关闭正在使用媒体库的播放器。\n\n确认开始？"):
            return
        outcome = execute(chosen, str(LOG_DIR))
        done = {id(row): (ok, note) for row, ok, note in outcome["results"]}
        for item, row in by_item.items():
            if id(row) in done:
                ok, note = done[id(row)]
                row.selected = False
                row.status, row.note = ("已修复", note) if ok else ("失败", note)
                table.item(item, tags=("done",) if ok else ("failed",))
                refresh_row(item)
        status_var.set(f"完成：成功 {outcome['done']}，失败 {outcome['failed']}；日志：{outcome['log']}")
        messagebox.showinfo("完成", f"成功 {outcome['done']} 项，失败 {outcome['failed']} 项。\n\n日志：{outcome['log']}\n（要还原：“撤销一次修复…”，选这份日志。）")

    def do_undo() -> None:
        chosen = filedialog.askopenfilename(initialdir=str(LOG_DIR), filetypes=[("修复日志", "*.csv")])
        if not chosen:
            return
        if not messagebox.askyesno("确认撤销", "按这份日志把改过的名字 / 移动过的文件还原。\n只还原日志里成功的步骤，位置被占用的会跳过。\n\n确认？"):
            return
        outcome = undo(chosen)
        text = f"已还原 {outcome['restored']} 步。"
        if outcome["skipped"]:
            text += f"\n跳过 {len(outcome['skipped'])} 步（例如 {outcome['skipped'][0][1]}）。"
        messagebox.showinfo("撤销完成", text + "\n请重新扫描。")

    scan_button.configure(command=do_scan)
    fix_button.configure(command=do_fix)
    undo_button.configure(command=do_undo)
    root.mainloop()


def _cli(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) == 2 and argv[0] == "--undo":
        outcome = undo(argv[1])
        print(f"已还原 {outcome['restored']} 步；跳过 {len(outcome['skipped'])} 步")
        for path, note in outcome["skipped"]:
            print("  跳过", path, note)
        return 0
    apply = "--apply" in argv
    rest = [a for a in argv if a != "--apply"]
    if len(rest) != 1:
        print("用法：python ffcc_dirty_repair.py <媒体库目录> [--apply]   |   python ffcc_dirty_repair.py --undo <日志.csv>   （无参数 = 图形界面）")
        return 2
    rows, warnings = scan(rest[0])
    for warning in warnings:
        print("提示：", warning)
    for row in rows:
        print(row.status, "|", KIND_LABEL[row.kind], "|", row.detail, "|", row.note)
    print(f"共 {len(rows)} 项，可修复 {sum(r.movable for r in rows)} 项")
    if apply:
        outcome = execute([r for r in rows if r.movable], str(LOG_DIR))
        print(f"成功 {outcome['done']}，失败 {outcome['failed']}；日志 {outcome['log']}")
    return 0


def _run_gui_safely(title: str) -> None:
    """pythonw has no console: an exception would end the window silently. Write logs/crash.txt and show the error instead."""
    try:
        run_gui()
    except Exception:  # noqa: BLE001 - last line of defence of a GUI entry point
        import traceback

        text = traceback.format_exc()
        log_dir = LOG_DIR
        try:
            log_dir.mkdir(exist_ok=True)
            (log_dir / "crash.txt").write_text(text, encoding="utf-8")
        except OSError:
            pass
        try:
            import tkinter
            from tkinter import messagebox

            root = tkinter.Tk()
            root.withdraw()
            messagebox.showerror(title, "程序启动或运行出错（已写入 logs/crash.txt）：\n\n" + text[-1500:])
        except Exception:  # noqa: BLE001
            pass
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(_cli(sys.argv[1:]))
    _run_gui_safely("FFCC 脏数据修复工具")
