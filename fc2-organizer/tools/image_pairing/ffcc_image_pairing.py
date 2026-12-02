# -*- coding: utf-8 -*-
"""FFCC 图片配对小工具（独立、只用 Python 标准库；配合 FFCC 1.0.0rc7 之前整理时留下的“老图片”）。

场景：影片已经被整理进媒体库（``<番号> <标题>\\<番号> <标题>.mp4``），但原来放在影片旁边的图片（封面 / 截图）还留在老目录里。
本工具扫描“图片所在目录”，按番号把图片配到媒体库里对应的作品目录，并改名为 ``<作品名>-poster.jpg`` / ``-fanart`` / ``-thumb`` / ``-image<K>``
（与 FFCC 1.0.0rc7 的规则一致），你可以逐张勾选，确认后再移动。

配对依据（宁可不配，也不配错）：
  1. 图片文件名里恰好有一个 FC2 番号 → 用它；
  2. 文件名里没有番号 → 看它所在的老目录名（一直向上到“图片所在目录”本身之前）里恰好有一个番号 → 用它；
     若这个老目录里还留着别的番号的影片，则不配；散放在“图片所在目录”根部的无番号图片不配。
  3. 媒体库里必须正好有一个同番号的作品目录（目录名是 ``FC2-1234567`` 或 ``FC2-1234567 标题``），否则不配。
安全：不覆盖任何已存在的文件（目标名被占用就换成 ``-image<K>``）；跨盘移动先复制并核对大小，再删除源；每次移动都写入日志 CSV（含 SHA-256）。

用法：双击“启动图片配对.cmd”；或  python ffcc_image_pairing.py   （无参数 = 图形界面）
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import errno
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ffcc_sheet_detect import (TRICKPLAY_SUFFIX, PillowMissing, analyze_sheet, assign_groups, have_pillow,  # noqa: E402
                               is_sheet_file_name, is_trickplay_dir_name, list_videos, video_order_problem)

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".avi", ".wmv", ".mov", ".m4v", ".ts", ".flv", ".mpg", ".mpeg", ".rmvb", ".webm", ".iso"})
MAX_IMAGES_PER_WORK = 40
_ROLES = (("poster", ("poster", "cover", "folder", "封面", "海报")),
          ("fanart", ("fanart", "backdrop", "background", "背景")),
          ("thumb", ("thumb", "thumbnail", "缩略")))
_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])(?<!\d)FC2[-_]*(?:PPV[-_]*)?([0-9]{5,8})(?![A-Za-z0-9])(?!\d)", re.IGNORECASE)
_WORK_DIR_RE = re.compile(r"^FC2[-_]*(?:PPV[-_]*)?([0-9]{5,8})(?![A-Za-z0-9])(?!\d)", re.IGNORECASE)
_DIGITS = "0123456789"


# ---- 与 FFCC 1.0.0rc8 的 fc2_recognition_text 相同的折叠（空格前缀 / 数字后一个字母 / fc3372316 / (FC2)(407820)）-------------------------------

_CLOSERS = frozenset(")]）】")
_OPENERS = frozenset("([（【")


def _skip(name: str, index: int) -> int:
    while index < len(name) and (name[index] in "-_" or name[index].isspace()):   # any white space (NBSP, ideographic space ...)
        index += 1
    return index


def _ascii_alnum(char: str) -> bool:
    return char.isascii() and char.isalnum()


def fc2_recognition_text(name: str) -> str:
    """rc7: the text the frozen Phase 1 grammar is applied to. Two real-world spellings the grammar rejects are folded to
    the form it accepts; everything else is returned unchanged:

    * a *space-separated* prefix -- ``FC2PPV 4565638`` / ``FC2 PPV 4565638`` / ``FC2-PPV 4565638`` -> ``FC2-4565638``;
    * (rc8) ``fc3372316`` -- ``fc`` directly followed by a whole 6-8 digit token (no ``2``) -> ``FC2-3372316``;
    * a single ASCII letter glued to the digits, a part marker such as ``FC2-PPV-2385025A`` (``A`` / ``B``) ->
      ``FC2-2385025`` (the letter is dropped for recognition only; the file itself is never renamed by this).

    The Phase 1 grammar (``FC2[-_]*(PPV[-_]*)?<5-8 digits>`` not followed by a letter / digit, pinned by the Amane plugin)
    stays the only parser. This changes nothing for names that were recognised before (a fold happens only when a space was
    skipped or a trailing letter was dropped; the digits are kept). Guards against false positives: ``FC2`` must not be glued
    to a preceding letter / digit, the digit run must be a whole 5-8 digit token (a trailing *single* letter followed by a
    non-alphanumeric character or the end is the only exception), and a space form *without* ``PPV`` needs exactly 6 or 7
    digits (``FC2 12345`` / ``FC2 20231105`` in a title are left alone); a letter may be followed by a CJK character. Pure string scanning (no regex in this package)."""
    parts: list[str] = []
    copied = 0                                   # name[:copied] has been copied to ``parts``
    index = 0
    while index < len(name):
        if (index > 0 and _ascii_alnum(name[index - 1])) or name[index:index + 2].upper() != "FC":
            index += 1
            continue
        if name[index + 2:index + 3] in _DIGITS[:2] + _DIGITS[3:] and name[index + 2:index + 3] != "":
            # rc8：“fc3372316”（FC 后面直接是 6–8 位数字、没有 “2”）——下载站常见的小写简写；数字必须是完整的一段
            end = index + 2
            while end < len(name) and name[end] in _DIGITS:
                end += 1
            if 6 <= end - index - 2 <= 8 and (end >= len(name) or not (_ascii_alnum(name[end]) or name[end].isdigit())):
                parts.append(name[copied:index])
                parts.append("FC2-" + name[index + 2:end])
                copied = end
                index = end
            else:
                index += 2
            continue
        if name[index:index + 3].upper() != "FC2":
            index += 1
            continue
        start = index
        cursor = _skip(name, index + 3)
        has_ppv = name[cursor:cursor + 3].upper() == "PPV"
        if has_ppv:
            cursor = _skip(name, cursor + 3)
        # rc8：``(FC2)(407820)`` —— “FC2” 与数字各放在一对括号里（收尾括号紧跟开头括号）
        bracketed = name[cursor:cursor + 1] in _CLOSERS and name[cursor + 1:cursor + 2] in _OPENERS
        if bracketed:
            cursor += 2
        end = cursor
        while end < len(name) and name[end] in _DIGITS:
            end += 1
        count = end - cursor
        whole_token = end >= len(name) or not (_ascii_alnum(name[end]) or name[end].isdigit())
        letter = (not whole_token and end < len(name) and name[end].isascii() and name[end].isalpha()
                  and (end + 1 >= len(name) or not name[end + 1].isalnum() or ord(name[end + 1]) >= 0x2E80))   # CJK may follow
        spaced = any(char.isspace() for char in name[start:cursor])
        if (5 <= count <= 8 and (whole_token or letter) and (spaced or letter or bracketed)
                and (not spaced or has_ppv or bracketed or count in (6, 7))):
            parts.append(name[copied:start])
            parts.append("FC2-" + name[cursor:end])
            copied = end + 1 if letter else end
            index = copied
        else:
            index = start + 3
    parts.append(name[copied:])
    return "".join(parts)


def numbers_in(name: str) -> list[str]:
    stem = os.path.splitext(name)[0]
    if 6 <= len(stem) <= 7 and stem.isascii() and stem.isdigit() and stem[0] != "0":       # 纯数字文件名：番号的数字部分（rc8，Owner 的规则）
        return [f"FC2-{stem}"]
    seen: list[str] = []
    for match in _TOKEN_RE.finditer(fc2_recognition_text(name)):
        number = f"FC2-{match.group(1)}"
        if number not in seen:
            seen.append(number)
    return seen


def image_target_name(stem: str, original_name: str, taken: set[str], counter: list[int]) -> str:
    original_stem, extension = os.path.splitext(original_name)
    lowered = original_stem.lower()
    role = next((role for role, words in _ROLES if any(word in lowered for word in words)), None)
    extension = extension.lower()
    while True:
        if role is not None and f"{stem}-{role}{extension}".casefold() not in taken:
            candidate = f"{stem}-{role}{extension}"
        else:
            counter[0] += 1
            candidate = f"{stem}-image{counter[0]}{extension}"
        if candidate.casefold() not in taken:
            taken.add(candidate.casefold())
            return candidate


# ---- 扫描 -------------------------------------------------------------------------------------------------------------------------

OK = "可移动"


@dataclass
class Entry:
    image: str                       # 图片完整路径
    relative: str                    # 相对“图片所在目录”
    number: str = ""
    basis: str = ""                  # 文件名 / 目录名
    work_dir: str = ""
    target: str = ""
    status: str = OK
    note: str = ""
    selected: bool = field(default=False)
    kind: str = "image"              # "image" 普通图片；"sheet" 快速缩略图拼图（rc9：原样搬进作品目录里的同名文件夹，不改名）

    @property
    def movable(self) -> bool:
        return self.status == OK


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _is_inside(path: str, parent: str) -> bool:
    path, parent = _norm(path), _norm(parent)
    return path == parent or path.startswith(parent.rstrip("\\/") + os.sep)


def index_library(library: str, max_depth: int = 3) -> dict[str, list[str]]:
    """媒体库里的作品目录：目录名以番号开头（``FC2-1234567`` 或 ``FC2-1234567 标题``）。不进入已识别的作品目录。"""
    found: dict[str, list[str]] = {}

    def walk(directory: str, depth: int) -> None:
        try:
            names = sorted(os.listdir(directory), key=str.casefold)
        except OSError:
            return
        for name in names:
            path = os.path.join(directory, name)
            if not os.path.isdir(path):
                continue
            match = _WORK_DIR_RE.match(fc2_recognition_text(name))
            if match:
                found.setdefault(f"FC2-{match.group(1)}", []).append(path)
            elif depth < max_depth:
                walk(path, depth + 1)

    walk(library, 1)
    return found


def _remaining_video_numbers(directory: str) -> set[str | None]:
    result: set[str | None] = set()
    try:
        names = os.listdir(directory)
    except OSError:
        return result
    for name in names:
        if os.path.splitext(name)[1].lower() in VIDEO_EXTENSIONS and os.path.isfile(os.path.join(directory, name)):
            numbers = numbers_in(name)
            result.add(numbers[0] if len(numbers) == 1 else None)
    return result


def _number_of_image(path: str, source: str, use_folder_names: bool) -> tuple[str, str, str]:
    """返回 (番号, 依据, 无法配对的原因)。"""
    numbers = numbers_in(os.path.basename(path))
    if len(numbers) == 1:
        return numbers[0], "文件名", ""
    if len(numbers) > 1:
        return "", "", "文件名里有多个番号"
    if not use_folder_names:
        return "", "", "文件名里没有番号"
    directory = os.path.dirname(path)
    while _norm(directory) != _norm(source) and _is_inside(directory, source):
        found = numbers_in(os.path.basename(directory))
        if len(found) == 1:
            others = _remaining_video_numbers(directory) - {found[0]}
            if others:
                return "", "", "老目录里还留着别的作品 / 无番号的影片"
            return found[0], "目录名", ""
        if len(found) > 1:
            return "", "", "老目录名里有多个番号"
        directory = os.path.dirname(directory)
    return "", "", "文件名和老目录名里都没有番号（或散放在根目录）"


def _thumbnail_note(path: str, name: str, parent_name: str) -> str:
    """rc9：不当普通图片处理的“快速缩略图”。返回说明（空 = 是普通图片，照常配对）。
    * ``320 - 10x10`` 文件夹里不是纯数字名的文件：不知道是什么，不动；
    * 文件名是 1–3 位数字（``0.jpg``）但不在 ``<宽> - <列>x<行>`` 文件夹里：有 Pillow 就看内容——是拼图就不动，不是才按普通图片；没有 Pillow 一律不动。"""
    if is_trickplay_dir_name(parent_name):
        return "" if is_sheet_file_name(name) else "缩略图文件夹里的其它文件，不移动"
    if not is_sheet_file_name(name):
        return ""
    if not have_pillow():
        return "文件名像快速缩略图（0.jpg、1.jpg …），没有 Pillow 无法确认，不移动"
    try:
        info, _why = analyze_sheet(path)
    except PillowMissing:
        return "文件名像快速缩略图，无法确认，不移动"
    return "快速缩略图拼图（不在“320 - 10x10”文件夹里），不移动" if info else ""


def _natural_key(text: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"([0-9]+)", text.casefold())]


def _plan_sheets(entries: list[Entry]) -> None:
    """快速缩略图拼图：每部影片有自己的缩略图文件夹 ``<影片主名>.trickplay\\320 - 10x10\\0.jpg`` …，搬到作品目录里**对应那部影片**的
    ``<新影片主名>.trickplay\\320 - 10x10\\``（原样，不改名）。来源按 ``….trickplay`` 文件夹分组；作品目录有几部影片，就按 -cd 先后、
    并核对拼图张数与影片时长来对应（对不上 / 分不出就不动）；目标文件夹已存在也不动（不混进别的拼图）。"""
    by_work: dict[str, dict[str, list[Entry]]] = {}
    for entry in entries:
        if entry.kind == "sheet" and entry.work_dir:
            video_level = os.path.dirname(os.path.dirname(entry.image))            # <影片旧主名>.trickplay（或更上一层）
            by_work.setdefault(entry.work_dir, {}).setdefault(_norm(video_level), []).append(entry)
    for work_dir, groups in by_work.items():
        ordered = sorted(groups.items(), key=lambda item: _natural_key(os.path.basename(item[0])))
        problem = ""
        folders = [{os.path.basename(os.path.dirname(e.image)) for e in group} for _key, group in ordered]
        if any(len(names) > 1 for names in folders):
            problem = "同一部影片有多个缩略图文件夹，不自动移动"
        videos = list_videos(work_dir)
        assigned: list[int] | None = None
        if not problem:
            problem = (video_order_problem(videos) if videos else "作品目录里没有影片，不知道缩略图属于哪一部")
        if not problem:
            assigned, problem = assign_groups([len(group) for _key, group in ordered], videos)
        for position, (_key, group) in enumerate(ordered):
            folder = os.path.basename(os.path.dirname(group[0].image))
            target_dir = ""
            group_problem = problem
            if not group_problem and assigned is not None:
                video = videos[assigned[position]]
                target_dir = os.path.join(work_dir, video.stem + TRICKPLAY_SUFFIX, folder)
                if os.path.lexists(target_dir):
                    group_problem = f"作品目录里已经有“{video.stem}{TRICKPLAY_SUFFIX}\\{folder}”，不覆盖、不混合"
            for entry in group:
                if group_problem:
                    entry.status, entry.note = "缩略图冲突", group_problem
                else:
                    entry.target = os.path.join(target_dir, os.path.basename(entry.image))


def scan(source: str, library: str, use_folder_names: bool = True, progress=None) -> list[Entry]:
    source, library = os.path.abspath(source), os.path.abspath(library)
    if not os.path.isdir(source):
        raise ValueError("图片所在目录不存在")
    if not os.path.isdir(library):
        raise ValueError("媒体库目录不存在")
    if _norm(source) == _norm(library):
        raise ValueError("图片所在目录与媒体库不能是同一个目录")
    if _is_inside(source, library):
        raise ValueError("图片所在目录在媒体库里面：请选媒体库之外的老目录（避免把作品目录里的图片当成老图片）")
    works = index_library(library)
    entries: list[Entry] = []
    visited = 0
    for root, dirs, files in os.walk(source):
        dirs[:] = sorted((d for d in dirs if not _is_inside(os.path.join(root, d), library) and not _is_link(os.path.join(root, d))),
                         key=str.casefold)                    # 评审 R8-11：链接 / junction 不进入（可能指回媒体库）
        visited += 1
        if progress and visited % 100 == 0:
            progress(visited)
        for name in sorted(files, key=str.casefold):
            if os.path.splitext(name)[1].lower() not in IMAGE_EXTENSIONS:
                continue
            path = os.path.join(root, name)
            entry = Entry(image=path, relative=os.path.relpath(path, source))
            parent_name = os.path.basename(root)
            skip_note = _thumbnail_note(path, name, parent_name)
            if skip_note:
                entry.status, entry.note = "缩略图", skip_note
                entries.append(entry)
                continue
            if is_trickplay_dir_name(parent_name) and is_sheet_file_name(name):
                entry.kind = "sheet"
            number, basis, why = _number_of_image(path, source, use_folder_names)
            if not number:
                entry.status, entry.note = "无法判断", why
            else:
                entry.number, entry.basis = number, basis
                dirs_for = works.get(number, [])
                if not dirs_for:
                    entry.status, entry.note = "库里没有", "媒体库里没有这个番号的作品目录（影片还没整理？）"
                elif len(dirs_for) > 1:
                    entry.status, entry.note = "作品目录不唯一", "；".join(os.path.basename(d) for d in dirs_for[:3])
                else:
                    entry.work_dir = dirs_for[0]
            entries.append(entry)
    _plan_sheets(entries)
    # 目标名：按作品目录分组，按相对路径顺序，避开作品目录里已有的文件
    grouped: dict[str, list[Entry]] = {}
    for entry in entries:
        if entry.work_dir and entry.kind == "image":
            grouped.setdefault(entry.work_dir, []).append(entry)
    for work_dir, group in grouped.items():
        if len(group) > MAX_IMAGES_PER_WORK:
            for entry in group:
                entry.status, entry.note = "图片太多", f"同一作品有 {len(group)} 张图片（超过 {MAX_IMAGES_PER_WORK}），不自动移动"
            continue
        taken = {n.casefold() for n in os.listdir(work_dir)}
        stem = os.path.basename(work_dir)
        counter = [0]
        for entry in sorted(group, key=lambda e: e.relative.casefold()):
            entry.target = os.path.join(work_dir, image_target_name(stem, os.path.basename(entry.image), taken, counter))
    for entry in entries:
        entry.selected = entry.movable
    return sorted(entries, key=lambda e: (not e.movable, e.number, e.relative.casefold()))


# ---- 移动 -------------------------------------------------------------------------------------------------------------------------

def _is_link(path: str) -> bool:
    """符号链接或 Windows junction / 其它重解析点。"""
    try:
        if os.path.islink(path):
            return True
        return bool(getattr(os.lstat(path), "st_file_attributes", 0) & 0x400)      # FILE_ATTRIBUTE_REPARSE_POINT
    except OSError:
        return True


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def move_one(source: str, target: str, make_dir: bool = False) -> tuple[bool, str]:
    """不覆盖地移动一张图片。返回 (成功, 说明)；失败时源文件保持原样。``make_dir``：目标所在的文件夹不存在时建一层（快速缩略图用）。"""
    if not os.path.isfile(source):
        return False, "源图片已不存在"
    if os.path.lexists(target):
        return False, "目标已存在，未覆盖"
    target_dir = os.path.dirname(target)
    if make_dir:
        for directory in (os.path.dirname(target_dir), target_dir):          # <影片主名>.trickplay 与 <宽> - 10x10 两层
            if not os.path.lexists(directory) and os.path.isdir(os.path.dirname(directory)):
                try:
                    os.mkdir(directory)
                except OSError as error:
                    return False, f"无法创建缩略图文件夹，源保留：{error}"
    if not os.path.isdir(target_dir):
        return False, "作品目录已不存在"
    try:
        os.rename(source, target)                     # 同一个盘：原子；目标已存在时 Windows 会拒绝
        return True, "已移动"
    except FileExistsError:
        return False, "目标已存在，未覆盖"
    except OSError as error:
        if error.errno != errno.EXDEV and getattr(error, "winerror", None) != 17:      # 只有“不在同一个盘”才走复制；其它错误（被占用、没权限）直接失败
            return False, f"移动失败，源保留：{error}"
    part = target + ".ffcc-part"                       # 跨盘：复制 → 核对大小 / 内容 → 改名 → 删源
    try:
        if os.path.lexists(part):
            return False, "临时文件已存在"
        shutil.copyfile(source, part)
        if os.path.getsize(part) != os.path.getsize(source) or _sha256(part) != _sha256(source):
            os.unlink(part)
            return False, "复制后校验不一致，源保留"
        if os.path.lexists(target):
            os.unlink(part)
            return False, "目标已存在，未覆盖"
        os.rename(part, target)
    except OSError as error:
        try:
            if os.path.lexists(part):
                os.unlink(part)
        except OSError:
            pass
        return False, f"移动失败，源保留：{error}"
    try:
        os.unlink(source)
    except OSError as error:                           # 已经复制成功，只是源没删掉：不报失败（否则重新扫描会再复制一份），提醒手动删
        return True, f"已复制到作品目录，但源图片没能删除（请手动删除）：{error}"
    return True, "已移动（跨盘复制后删除源）"


def execute(entries: list[Entry], log_dir: str, remove_empty_dirs: bool = False, source_root: str = "") -> dict:
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, time.strftime("image_pairing_%Y%m%d_%H%M%S.csv"))
    moved = failed = 0
    results: list[tuple[Entry, bool, str]] = []
    with open(log_path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "result", "note", "source", "target", "sha256"])
        for entry in entries:
            ok, note = move_one(entry.image, entry.target, make_dir=entry.kind == "sheet")
            try:
                digest = _sha256(entry.target) if ok else ""
            except OSError:
                digest = "（无法读取，未记录）"                   # 评审 R8-10：记录指纹失败不能中止剩余图片
            writer.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), "moved" if ok else "failed", note, entry.image, entry.target, digest])
            moved += ok
            failed += not ok
            results.append((entry, ok, note))
    removed: list[str] = []
    if remove_empty_dirs and source_root:
        for entry, ok, _note in results:
            directory = os.path.dirname(entry.image)
            while ok and _is_inside(directory, source_root) and _norm(directory) != _norm(source_root):
                try:
                    os.rmdir(directory)                   # 只删完全空的目录
                    removed.append(directory)
                except OSError:
                    break
                directory = os.path.dirname(directory)
    return {"moved": moved, "failed": failed, "log": log_path, "results": results, "removed_dirs": removed}


# ---- 图形界面 ---------------------------------------------------------------------------------------------------------------------

SETTINGS = Path(__file__).with_name("image_pairing_settings.json")


def run_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    try:
        settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    root = tk.Tk()
    root.title("FFCC 图片配对小工具")
    root.geometry("1180x640")
    root.minsize(760, 380)
    source_var = tk.StringVar(value=settings.get("source", ""))
    library_var = tk.StringVar(value=settings.get("library", ""))
    folder_var = tk.BooleanVar(value=settings.get("use_folder_names", True))
    rmdir_var = tk.BooleanVar(value=False)
    status_var = tk.StringVar(value="选好两个目录，点“扫描”。")
    entries: list[Entry] = []
    by_item: dict[str, Entry] = {}

    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    top.columnconfigure(1, weight=1)

    def browse(var):
        chosen = filedialog.askdirectory(initialdir=var.get() or None, mustexist=True)
        if chosen:
            var.set(os.path.normpath(chosen))

    ttk.Label(top, text="老图片所在目录：").grid(row=0, column=0, sticky="w")
    ttk.Entry(top, textvariable=source_var).grid(row=0, column=1, sticky="ew", padx=4, pady=2)
    ttk.Button(top, text="浏览…", command=lambda: browse(source_var)).grid(row=0, column=2)
    ttk.Label(top, text="媒体库目录（已整理）：").grid(row=1, column=0, sticky="w")
    ttk.Entry(top, textvariable=library_var).grid(row=1, column=1, sticky="ew", padx=4, pady=2)
    ttk.Button(top, text="浏览…", command=lambda: browse(library_var)).grid(row=1, column=2)
    options = ttk.Frame(top)
    options.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
    ttk.Checkbutton(options, text="图片名里没有番号时，按老目录名里的番号配对", variable=folder_var).pack(side="left")
    ttk.Checkbutton(options, text="移完后删除变空的老目录", variable=rmdir_var).pack(side="left", padx=16)

    bar = ttk.Frame(root, padding=(8, 0))
    bar.pack(fill="x")
    scan_button = ttk.Button(bar, text="① 扫描 / 配对")
    scan_button.pack(side="left")
    ttk.Button(bar, text="全选可移动", command=lambda: set_all(True)).pack(side="left", padx=(12, 0))
    ttk.Button(bar, text="全不选", command=lambda: set_all(False)).pack(side="left", padx=4)
    move_button = ttk.Button(bar, text="② 移动选中的图片")
    move_button.pack(side="left", padx=(12, 0))

    holder = ttk.Frame(root, padding=8)
    holder.pack(fill="both", expand=True)
    holder.columnconfigure(0, weight=1)
    holder.rowconfigure(0, weight=1)
    columns = ("sel", "status", "image", "number", "basis", "work", "target")
    table = ttk.Treeview(holder, columns=columns, show="headings", selectmode="browse")
    for key, title, width in (("sel", "选", 40), ("status", "状态", 90), ("image", "图片（相对老目录）", 300), ("number", "番号", 100),
                              ("basis", "依据", 60), ("work", "作品目录", 240), ("target", "新文件名", 300)):
        table.heading(key, text=title)
        table.column(key, width=width, minwidth=40, stretch=key in ("image", "work", "target"), anchor="center" if key in ("sel", "status", "basis") else "w")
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
        entry = by_item[item]
        status = entry.status
        table.item(item, values=("☑" if entry.selected else ("☐" if entry.movable else "—"), status, entry.relative, entry.number,
                                 entry.basis, os.path.basename(entry.work_dir),
                                 (os.path.relpath(entry.target, entry.work_dir) if entry.kind == "sheet"
                                  else os.path.basename(entry.target)) if entry.target else entry.note))

    def update_status() -> None:
        movable = [e for e in entries if e.movable]
        chosen = [e for e in movable if e.selected]
        status_var.set(f"共 {len(entries)} 张图片：可移动 {len(movable)}，已勾选 {len(chosen)}；其余 {len(entries) - len(movable)} 张无法配对（原因见“新文件名”列）。")

    def set_all(value: bool) -> None:
        for item, entry in by_item.items():
            if entry.movable:
                entry.selected = value
                refresh_row(item)
        update_status()

    def toggle(_event=None, item=None) -> None:
        item = item or table.focus()
        entry = by_item.get(item)
        if entry and entry.movable:
            entry.selected = not entry.selected
            refresh_row(item)
            update_status()

    def on_click(event) -> None:
        if table.identify_region(event.x, event.y) == "cell" and table.identify_column(event.x) == "#1":
            toggle(item=table.identify_row(event.y))

    table.bind("<Button-1>", on_click)
    table.bind("<Double-1>", lambda e: toggle(item=table.identify_row(e.y)) if table.identify_column(e.x) != "#1" else None)
    table.bind("<space>", toggle)

    def fill(new_entries: list[Entry]) -> None:
        nonlocal entries
        entries = new_entries
        table.delete(*table.get_children())
        by_item.clear()
        for entry in entries:
            item = table.insert("", "end", tags=() if entry.movable else ("bad",))
            by_item[item] = entry
            refresh_row(item)
        update_status()

    def save_settings() -> None:
        try:
            SETTINGS.write_text(json.dumps({"source": source_var.get(), "library": library_var.get(),
                                            "use_folder_names": folder_var.get()}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def do_scan() -> None:
        save_settings()
        status_var.set("扫描中…")
        root.update_idletasks()
        try:
            found = scan(source_var.get().strip(), library_var.get().strip(), folder_var.get(),
                         progress=lambda n: (status_var.set(f"扫描中…已看 {n} 个目录"), root.update_idletasks()))
        except ValueError as error:
            messagebox.showerror("无法扫描", str(error))
            status_var.set(str(error))
            return
        fill(found)
        if not found:
            status_var.set("没有找到图片（jpg / jpeg / png / webp）。")

    def do_move() -> None:
        chosen = [e for e in entries if e.movable and e.selected]
        if not chosen:
            messagebox.showinfo("没有可移动的图片", "没有勾选任何可移动的图片。")
            return
        if not messagebox.askyesno("确认移动", f"将移动 {len(chosen)} 张图片到媒体库里对应的作品目录并改名。\n\n"
                                               "· 不会覆盖已有文件；\n· 每次移动写入日志 CSV；\n· 失败的图片保留在原处。\n\n确认开始？"):
            return
        outcome = execute(chosen, str(Path(__file__).with_name("logs")), rmdir_var.get(), source_var.get().strip())
        done = {id(entry): (ok, note) for entry, ok, note in outcome["results"]}
        for item, entry in by_item.items():
            if id(entry) in done:
                ok, note = done[id(entry)]
                entry.selected = False
                if ok:
                    entry.status, entry.note = "已移动", note
                    table.item(item, tags=("done",))
                else:
                    entry.status, entry.note = "失败", note
                    table.item(item, tags=("failed",))
                refresh_row(item)
                if not ok:
                    table.set(item, "target", note)
        status_var.set(f"完成：已移动 {outcome['moved']}，失败 {outcome['failed']}；日志：{outcome['log']}")
        messagebox.showinfo("完成", f"已移动 {outcome['moved']} 张，失败 {outcome['failed']} 张。\n\n日志：{outcome['log']}")

    scan_button.configure(command=do_scan)
    move_button.configure(command=do_move)
    root.mainloop()


def _run_gui_safely(title: str) -> None:
    """pythonw has no console: an exception would end the window silently. Write logs/crash.txt and show the error instead."""
    try:
        run_gui()
    except Exception:  # noqa: BLE001 - last line of defence of a GUI entry point
        import traceback

        text = traceback.format_exc()
        log_dir = Path(__file__).with_name("logs")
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
        sys.stdout.reconfigure(encoding="utf-8")
        if len(sys.argv) != 3:
            print("用法：python ffcc_image_pairing.py [<老图片目录> <媒体库目录>]   （两个参数 = 只打印配对结果，不移动；无参数 = 图形界面）")
            sys.exit(2)
        for item in scan(sys.argv[1], sys.argv[2]):
            print(item.status, "|", item.relative, "|", item.number, item.basis, "|", os.path.basename(item.target) or item.note)
    else:
        _run_gui_safely("FFCC 图片配对小工具")
