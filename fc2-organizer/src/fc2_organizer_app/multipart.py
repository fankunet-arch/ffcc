"""rc5（Owner 裁决 A，2026-12-01）：完整的多分段作品整理为 ``<番号>\\<番号>-cd1.<ext>`` … ``<番号>-cdN.<ext>``。

P4（CLOSED）只整理“一个番号 = 一个媒体文件 = ``<番号>.<ext>``”，同一批中同号的文件全部按 ``batch_conflict`` 阻塞。
本模块在应用层、P4 之前识别**完整的分段组**，只把第 1 段交给 P4；P4 成功后由应用层把第 1 段改名为 ``-cd1``，
其余分段用与字幕相同的不覆盖传输原语移动为 ``-cdK``（见 ``workflow``）。命名采用 Kodi / Jellyfin 的多分段（stacking）
约定；NFO 与图片仍是 ``<番号>.nfo`` / ``poster.jpg`` 等（一部作品一份）。

完整分段组（全部满足才整理；否则整组照旧阻塞、源文件保留，并给出具体原因）：

* 本批中该番号的**每个**文件都在番号后带分段 / 序号后缀（``-1``、``_2``、``-cd1``、``part2`` …，规则同 rc4 ``segment_suffix``）；
* 后缀的写法一致（都是纯数字，或都是同一个关键字如 ``cd``）；
* 序号恰好是 1、2 … N（N ≥ 2，最多 ``MAX_PARTS``），没有缺号、没有重复；
* 位于同一目录、扩展名相同（不区分大小写）。

只有一个文件、或者有不带后缀的同号文件（可能是重复下载或完整版与分段并存）时都不整理。本模块只读：不打开、不移动文件。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from fc2_metadata_core.normalize import normalize_fc2_number

__all__ = ["MAX_PARTS", "PartSet", "MultipartAnalysis", "segment_info", "analyse", "part_target_name",
           "number_of"]

MAX_PARTS = 20
_INFO_RE = re.compile(
    r"\A(?:[\s._-]*(cd|dvd|disc|disk|part|pt|vol)[\s._-]*|[\s._-]+)([(\[])?([0-9]{1,2})[)\]]?(?!\w)(?![.,][0-9])",
    re.IGNORECASE)


@dataclass(frozen=True)
class PartSet:
    number: str                    # 规范番号 FC2-xxxxxxx
    members: tuple[str, ...]       # 源文件路径，按分段序号 1..N 排列
    style: str                     # "" = 纯数字；否则关键字（小写）

    @property
    def count(self) -> int:
        return len(self.members)


@dataclass(frozen=True)
class MultipartAnalysis:
    items: tuple                   # 交给 P4 的条目（完整分段组只保留第 1 段）
    sets: dict                     # 第 1 段源路径（normcase）→ PartSet
    notes: dict                    # 源路径（normcase）→ 不整理的具体原因（同号但不是完整分段组）


def number_of(path: str) -> str | None:
    return normalize_fc2_number(os.path.basename(path)).canonical


def segment_info(name: str) -> tuple[str, int] | None:
    """文件名在（第一个）番号之后的分段信息 ``(写法, 序号)``；没有分段后缀返回 ``None``。"""
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    stem = os.path.splitext(name)[0]
    match = _FC2_TOKEN_RE.search(stem)
    if match is None:
        return None
    suffix = _INFO_RE.match(stem[match.end():])
    if suffix is None:
        return None
    # R5-06：括号中的序号（``X (1)``、``X [2]``）通常是浏览器 / 系统给重复下载加的编号，写法标记为 "(" 前缀
    bracket = "(" if suffix.group(2) else ""
    return bracket + (suffix.group(1) or "").lower(), int(suffix.group(3))


def _distinct_numbers(name: str) -> set[str]:
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    return {m.group(1) for m in _FC2_TOKEN_RE.finditer(name)}


def part_target_name(number: str, index: int, extension: str) -> str:
    return f"{number}-cd{index}{extension.lower()}"


def _reason(paths: list[str]) -> tuple[str | None, list[str]]:
    """完整分段组返回 ``(None, 按序号排列的路径)``；否则返回 ``(原因, [])``。"""
    if any(len(_distinct_numbers(os.path.basename(p))) > 1 for p in paths):
        return ("其中有文件名含多个不同的 FC2 番号（无法确定是哪部作品）", [])        # R5-03（rc3 F03 同一规则）
    infos = [segment_info(os.path.basename(p)) for p in paths]
    plain = sum(1 for i in infos if i is None)
    if plain:
        return (f"其中 {plain} 个文件没有分段后缀（可能是重复下载，或完整版与分段并存）", [])
    if any(style.startswith("(") for style, _k in infos):
        return ("括号中的序号（如 “(1)”“(2)”）通常是重复下载时自动加的编号，不当作分段", [])   # R5-06
    if len({style for style, _k in infos}) > 1:
        return ("分段后缀的写法不一致", [])
    if len({os.path.normcase(os.path.dirname(p)) for p in paths}) > 1:
        return ("这些分段不在同一个目录中", [])
    if len({os.path.splitext(p)[1].lower() for p in paths}) > 1:
        return ("这些分段的文件类型（扩展名）不同", [])
    numbers = [k for _s, k in infos]
    if len(set(numbers)) != len(numbers):
        return ("分段序号重复", [])
    if len(paths) > MAX_PARTS:
        return (f"分段超过 {MAX_PARTS} 个", [])
    missing = sorted(set(range(1, max(numbers) + 1)) - set(numbers))
    if 0 in numbers or missing:
        text = "、".join(str(k) for k in missing) if missing else "0"
        return (f"分段不完整（缺第 {text} 段）" if missing else "分段序号从 0 开始，无法确定顺序", [])
    ordered = [p for _k, p in sorted(zip(numbers, paths))]
    return None, ordered


def analyse(items) -> MultipartAnalysis:
    """把一批扫描条目中的完整分段组折叠为第 1 段，其余同号条目照旧交给 P4（P4 会按同号阻塞）并附上具体原因。"""
    groups: dict[str, list] = {}
    for item in items:
        number = number_of(item.source_path)
        if number is not None:
            groups.setdefault(number, []).append(item)
    sets: dict[str, PartSet] = {}
    notes: dict[str, str] = {}
    hidden: set[str] = set()
    for number, members in groups.items():
        if len(members) < 2:
            continue
        paths = [m.source_path for m in members]
        reason, ordered = _reason(paths)
        if reason is None:
            style = segment_info(os.path.basename(ordered[0]))[0]
            sets[os.path.normcase(ordered[0])] = PartSet(number, tuple(ordered), style)
            hidden.update(os.path.normcase(p) for p in ordered[1:])
            continue
        names = "、".join(os.path.basename(p) for p in paths[:4]) + ("…" if len(paths) > 4 else "")
        text = (f"同一作品 {number} 在本批中有 {len(paths)} 个文件（{names}），{reason}：不是完整的分段组，"
                "本条不会被整理，源文件保留。处理方法：如果它们是同一作品的几段，把文件名改为 "
                f"{number}-1、{number}-2 …（或 -cd1、-cd2 …）后重新预览即可整理；如果是重复文件，只保留一个")
        for path in paths:
            notes[os.path.normcase(path)] = text
    kept = tuple(item for item in items if os.path.normcase(item.source_path) not in hidden)
    return MultipartAnalysis(kept, sets, notes)
