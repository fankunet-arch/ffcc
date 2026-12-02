"""rc10（Owner 2026-12-02：“可以，但是 .trickplay 前的名称要跟着对应影片名称一同修改”）：影片旁边的快速缩略图文件夹跟着影片走。

Jellyfin 给**每部影片**各建一个 ``<影片主名>.trickplay\\<宽> - <列>x<行>\\0.jpg、1.jpg …``（例如
``fc2-ppv-3177923_1-nyap2p.com.trickplay\\320 - 10x10``）。影片被整理并改名后，这个文件夹要跟过去，并且 ``.trickplay`` 前面的名字
换成影片的**新**主名：``<新影片主名>.trickplay\\320 - 10x10\\0.jpg``。多部影片（``-cd1`` / ``-cd2``）各带各自的文件夹。

归属只看名字：``<影片主名>.trickplay``（不区分大小写）与该影片在同一个目录里，就是这部影片的，不会有别的归属者。

规则（宁可不移动，也不搬错 / 不覆盖）：

* 文件夹里只能有常规文件和普通子文件夹（深度 ≤ 3）；有链接 / 特殊文件 / 读不了的条目 → 整个文件夹不移动（源保留）；
* 文件夹里一个文件都没有，或超过 ``MAX_FILES`` 个 → 不移动；
* 目标 ``<新影片主名>.trickplay`` 已存在 → 不合并、不移动（预览时就拒绝）；
* 没有启用 Windows 长路径时，目标目录路径 ≥ 248 或文件路径 ≥ 260 个字符 → 不移动（预览时就拒绝，原因写进报告）；
* 每个文件与字幕 / 图片走同一个不覆盖的搬运原语（``companions.move_companion``，kind = ``trickplay``）：文件名不改，
  目标里缺的目录由 ``move_companion`` 逐层新建；文件搬完、源文件夹变空后，只删除**空**的源目录；
* 影片没有成功入库时一个文件都不动（与字幕 / 图片相同）。
"""

from __future__ import annotations

import os

from fc2_organizer.execution import EntryIdentity, EntryType, _fs
from fc2_organizer_app.companions import CompanionPlan, plan_transfer

__all__ = ["TRICKPLAY_SUFFIX", "MAX_FILES", "KIND", "find_trickplay", "plan_trickplay", "trickplay_root", "trickplay_target_dir"]

TRICKPLAY_SUFFIX = ".trickplay"
KIND = "trickplay"                      # CompanionPlan.kind
MAX_FILES = 2000                        # 3 小时的影片约 108 张；再多就不是快速缩略图了
MAX_DIRECTORY_PATH = 248                # Windows：``CreateDirectory`` 的路径须短于 248（260 − 12，留给 8.3 文件名）
MAX_FILE_PATH = 260
MAX_DEPTH = 3                          # <影片主名>.trickplay \ <宽> - <列>x<行> （再多留一层余量）


def _walk(root: str, depth: int, found: list[tuple[str, str]], relative: str) -> bool:
    """收集 ``(源文件路径, 相对 .trickplay 文件夹的路径)``；遇到任何不是常规文件 / 普通目录的条目 → ``False``。"""
    names = _fs.list_names(root)
    if isinstance(names, OSError):
        return False
    for name in sorted(names):
        path = os.path.join(root, name)
        identity = _fs.snapshot(path)
        if not isinstance(identity, EntryIdentity):
            return False
        rel = os.path.join(relative, name) if relative else name
        if identity.entry_type is EntryType.FILE:
            found.append((path, rel))
            if len(found) > MAX_FILES:
                return False
        elif identity.entry_type is EntryType.DIRECTORY and depth < MAX_DEPTH:
            if not _walk(path, depth + 1, found, rel):
                return False
        else:
            return False
    return True


def find_trickplay(video_path: str) -> tuple[str | None, list[tuple[str, str]] | None]:
    """影片同目录里的 ``<影片主名>.trickplay``。返回 ``(文件夹路径, [(源文件, 相对路径)])``：
    没有这个文件夹 → ``(None, None)``；有但不能安全移动 → ``(文件夹路径, None)``。只列目录、不打开文件。"""
    directory = os.path.dirname(video_path)
    wanted = (os.path.splitext(os.path.basename(video_path))[0] + TRICKPLAY_SUFFIX).casefold()
    names = _fs.list_names(directory)
    if isinstance(names, OSError):
        return None, None
    matches = [n for n in names if n.casefold() == wanted]
    if not matches:
        return None, None
    folder = os.path.join(directory, matches[0])
    identity = _fs.snapshot(folder)
    if not isinstance(identity, EntryIdentity) or identity.entry_type is not EntryType.DIRECTORY:
        return folder, None
    found: list[tuple[str, str]] = []
    if not _walk(folder, 1, found, "") or not found:
        return folder, None
    return folder, found


def trickplay_target_dir(final_media_path: str) -> str:
    """影片整理后的 ``<作品目录>\\<新影片主名>.trickplay``。"""
    stem = os.path.splitext(os.path.basename(final_media_path))[0]
    return os.path.join(os.path.dirname(final_media_path), stem + TRICKPLAY_SUFFIX)


def trickplay_root(path: str) -> str | None:
    """``path`` 往上第一个名字以 ``.trickplay`` 结尾的目录（含自身）；没有 → ``None``。"""
    current = path
    while True:
        if os.path.basename(current).casefold().endswith(TRICKPLAY_SUFFIX):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _wlen(path: str) -> int:
    return len(path.encode("utf-16-le", "surrogatepass")) // 2


def plan_trickplay(item_index: int, source_video: str, final_media_path: str, *, limit_paths: bool = False
                   ) -> tuple[list[CompanionPlan], list[str], list[str]]:
    """为一部影片的 ``.trickplay`` 文件夹建立搬运计划；返回 ``(计划, 无法移动的源文件夹, 说明)``。

    ``limit_paths``：没有启用 Windows 长路径时为 ``True``——目标里最深的**目录**路径要短于 248 个 UTF-16 码元（``CreateDirectory`` 的上限，
    比文件的 260 更严），最长的文件路径要短于 260；超过就整个文件夹不动（源保留），并在说明里写明原因（rc10 实机验证发现：
    真实的长标题 + ``-cd1.trickplay\\320 - 10x10`` 会超过 248，目录建不出来）。"""
    folder, files = find_trickplay(source_video)
    if folder is None:
        return [], [], []
    name = os.path.basename(folder)
    if files is None:
        return [], [folder], [f"缩略图文件夹 {name} 未移动：里面有链接 / 特殊文件、是空文件夹或文件过多"]
    target_dir = trickplay_target_dir(final_media_path)
    if not isinstance(_fs.snapshot(target_dir), OSError) or os.path.lexists(target_dir):
        # 目标文件夹已存在 / 无法确认不存在：不合并、不覆盖
        return [], [folder], [f"缩略图文件夹 {name} 未移动：作品目录里已有 {os.path.basename(target_dir)}（不合并、不覆盖）"]
    if limit_paths:
        deepest_dir = max(_wlen(os.path.join(target_dir, os.path.dirname(relative))) for _source, relative in files)
        deepest_file = max(_wlen(os.path.join(target_dir, relative)) for _source, relative in files)
        if deepest_dir >= MAX_DIRECTORY_PATH or deepest_file >= MAX_FILE_PATH:
            return [], [folder], [f"缩略图文件夹 {name} 未移动：目标路径太长（目录 {deepest_dir} / 文件 {deepest_file} 个字符，"
                                  f"Windows 未启用长路径时目录须短于 {MAX_DIRECTORY_PATH}、文件须短于 {MAX_FILE_PATH}）；"
                                  "启用 Windows 长路径后重新整理，或缩短媒体库路径"]
    plans: list[CompanionPlan] = []
    for source, relative in files:
        plan = plan_transfer(item_index, source, os.path.join(target_dir, relative), kind=KIND)
        if plan is None:
            # 任何一个文件不能计划 → 整个文件夹不动，不拆开
            return [], [folder], [f"缩略图文件夹 {name} 未移动：{os.path.basename(source)} 不是普通文件或无法读取"]
        plans.append(plan)
    return plans, [], []
