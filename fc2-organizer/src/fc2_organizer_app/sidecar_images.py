"""rc7（Owner 2026-12-02：“原来里面的图片就忽略不复制了吗？最好也可以处理重命名后归过去”）：源目录里放在影片旁边的图片。

下载的作品常常是 ``<作品目录>\\影片.mp4 + 封面 / 截图图片``。整理后这些图片不应被丢在原处：影片整理成功之后，把属于这部作品的图片
**移动并改名**到作品目录里（不覆盖、不丢失，失败保留源文件；与字幕走同一个不覆盖的搬运原语，也同样记入执行日志、可核验 / 补完）。

归属规则（宁可不移动，也不把别的作品的图片搬错）：

* 图片与影片在同一个目录里，扩展名是 jpg / jpeg / png / webp；
* 图片文件名里写了 FC2 番号：只有番号与这部影片一致、且文件名里没有别的番号才归属；
* 图片文件名里没有番号：只有当这个目录是**这部作品专用的目录**才归属——目录里的全部视频都是同一个番号，并且这个目录不是源目录本身
  （散放在源目录根部的图片无法判断属于谁，不移动）。

目标名（都在作品目录里，名字以影片主名开头，所以不会与来源写入的 ``poster.jpg`` / ``thumb.jpg`` 冲突）：
原名含 poster / cover / folder / 封面 / 海报 → ``<名>-poster.<ext>``；含 fanart / backdrop / background / 背景 → ``<名>-fanart.<ext>``；
含 thumb / thumbnail / 缩略 → ``<名>-thumb.<ext>``；其它 → ``<名>-image<K>.<ext>``（K 从 1 起，按文件名顺序）。重名时加序号。
"""

from __future__ import annotations

import os

from fc2_organizer.execution import _fs
from fc2_organizer_app.companions import COMPETING_VIDEO_EXTENSIONS, CompanionPlan, plan_transfer
from fc2_organizer_app.multipart import number_of
from fc2_organizer.orchestration.recognition import fc2_recognition_text

__all__ = ["IMAGE_EXTENSIONS", "MAX_IMAGES_PER_WORK", "find_images", "plan_images", "image_target_name",
           "is_thumbnail_sheet_name"]

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_IMAGES_PER_WORK = 40                # 一个作品目录里最多搬运这么多张（再多就不是封面 / 截图了，不移动）
_ROLES = (("poster", ("poster", "cover", "folder", "封面", "海报")),
          ("fanart", ("fanart", "backdrop", "background", "背景")),
          ("thumb", ("thumb", "thumbnail", "缩略")))


def is_thumbnail_sheet_name(name: str) -> bool:
    """rc9（Owner 2026-12-02）：播放器的“快速缩略图”拼图（Jellyfin 的 ``320 - 10x10\\0.jpg``、``1.jpg`` …）：文件名只有 1–3 位数字。
    它们不是封面 / 截图，不能改名成 ``-image<K>`` 混进作品图片里（rc7 / rc8 的图片配对工具曾这样处理过，见修复工具）。"""
    stem = os.path.splitext(name)[0]
    return 1 <= len(stem) <= 3 and stem.isascii() and stem.isdigit()


def _numbers_in(name: str) -> list[str]:
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    seen: list[str] = []
    for match in _FC2_TOKEN_RE.finditer(fc2_recognition_text(name)):
        number = f"FC2-{match.group(1)}"
        if number not in seen:
            seen.append(number)
    return seen


def _directory_facts(directory: str, cache: dict | None):
    """目录里的 (视频番号集合, [(图片名, 图片名里的番号)])；一轮预览里每个目录只读一次（独立评审 R7-02）。读不了目录 → ``None``。"""
    key = os.path.normcase(directory)
    if cache is not None and key in cache:
        return cache[key]
    names = _fs.list_names(directory)
    if isinstance(names, OSError):
        facts = None
    else:
        video_numbers = {number_of(os.path.join(directory, n)) for n in names
                         if os.path.splitext(n)[1].lower() in COMPETING_VIDEO_EXTENSIONS}
        images = [(n, _numbers_in(n)) for n in sorted(names) if os.path.splitext(n)[1].lower() in IMAGE_EXTENSIONS]
        facts = (video_numbers, images)
    if cache is not None:
        cache[key] = facts
    return facts


def find_images(video_path: str, number: str, source_root: str | None, cache: dict | None = None) -> list[str]:
    """属于这部影片的同目录图片（只列目录、不打开文件），按文件名顺序。``cache`` 由调用方在一轮预览内共用。"""
    directory = os.path.dirname(video_path)
    facts = _directory_facts(directory, cache)
    if facts is None:
        return []
    video_numbers, images = facts
    # 专用目录：目录里剩下的视频都是这个番号（没有视频了——例如续传 / 重试轮里影片已入库——也算：这部作品是它唯一的归属者），
    # 并且不是源目录本身。没有番号的视频（number_of → None）使目录不专用。
    dedicated = (video_numbers <= {number}
                 and not (source_root and os.path.normcase(os.path.abspath(directory)) ==
                          os.path.normcase(os.path.abspath(source_root))))
    found = []
    for name, numbers in images:
        if is_thumbnail_sheet_name(name):
            continue                       # rc9：``0.jpg`` / ``1.jpg`` 是快速缩略图拼图，不是封面 / 截图，原地保留
        if numbers:
            if numbers == [number]:
                found.append(os.path.join(directory, name))
        elif dedicated:
            found.append(os.path.join(directory, name))
    return found if len(found) <= MAX_IMAGES_PER_WORK else []

def image_target_name(stem: str, original_name: str, taken: set[str], counter: list[int]) -> str:
    """作品目录里的目标文件名（``taken`` 是已用名字的 casefold 集合，调用方传入；``counter`` 是 ``-image<K>`` 的计数）。"""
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


def plan_images(item_index: int, final_media_path: str, images: list[str], taken: set[str]) -> tuple[list[CompanionPlan], list[str]]:
    """为一个作品的图片建立搬运计划；返回 ``(计划, 无法建立计划的源路径)``。``taken`` 是该作品目录里已规划的文件名（casefold）。"""
    directory = os.path.dirname(final_media_path)
    stem = os.path.splitext(os.path.basename(final_media_path))[0]
    plans: list[CompanionPlan] = []
    refused: list[str] = []
    counter = [0]
    for source in images:
        target = os.path.join(directory, image_target_name(stem, os.path.basename(source), taken, counter))
        plan = plan_transfer(item_index, source, target, kind="image")
        if plan is None:
            refused.append(source)
            continue
        plans.append(plan)
    return plans, refused
