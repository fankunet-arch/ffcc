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

rc6（Owner 2026-12-02）：同一番号的几个文件**都没有**分段后缀、且内容两两不同（Owner 确认是目录中不同的文件）时，按文件名顺序
整理为 ``<名>-1.<ext>``、``<名>-2.<ext>`` …；其中有逐字节相同的文件（重复下载）、或有的带后缀有的不带（完整版与分段并存）时仍整组阻塞。
本模块只读（只在比较同号文件内容时读取文件）：不移动文件。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from fc2_metadata_core.normalize import normalize_fc2_number
from fc2_organizer.orchestration.recognition import fc2_recognition_text

__all__ = ["MAX_PARTS", "PartSet", "MultipartAnalysis", "segment_info", "analyse", "part_target_name",
           "number_of"]

MAX_PARTS = 20
_INFO_RE = re.compile(
    r"\A(?:[\s._-]*(cd|dvd|disc|disk|part|pt|vol)[\s._-]*|[\s._-]+)([(\[])?([0-9]{1,2})[)\]]?(?!\w)(?![.,][0-9])",
    re.IGNORECASE)


@dataclass(frozen=True)
class PartSet:
    number: str                    # 规范番号 FC2-xxxxxxx
    members: tuple[str, ...]       # 源文件路径，按分段序号 1..N 排列（plain 组按文件名顺序）
    style: str                     # "" = 纯数字；否则关键字（小写）
    plain: bool = False            # rc6：同号、都没有分段后缀、内容不同的文件 → 目标名 <名>-1、<名>-2（不是 -cdK）

    @property
    def count(self) -> int:
        return len(self.members)


@dataclass(frozen=True)
class MultipartAnalysis:
    items: tuple                   # 交给 P4 的条目（完整分段组只保留第 1 段）
    sets: dict                     # 第 1 段源路径（normcase）→ PartSet
    notes: dict                    # 源路径（normcase）→ 不整理的具体原因（同号但不是完整分段组）


def number_of(path: str) -> str | None:
    return normalize_fc2_number(fc2_recognition_text(os.path.basename(path))).canonical


def segment_info(name: str) -> tuple[str, int] | None:
    """文件名在（第一个）番号之后的分段信息 ``(写法, 序号)``；没有分段后缀返回 ``None``。"""
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    stem = fc2_recognition_text(os.path.splitext(name)[0])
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
    return {m.group(1) for m in _FC2_TOKEN_RE.finditer(fc2_recognition_text(name))}


def part_target_name(stem: str, index: int, extension: str, *, plain: bool = False) -> str:
    """多分段作品第 ``index`` 段的目标文件名：``<stem>-cd<K>.<ext>``（有分段后缀的完整分段组），
    或 ``<stem>-<K>.<ext>``（rc6：同号、都没有分段后缀、内容不同的文件）。``stem`` 是作品目录 / 第 1 段在 P4 中的主名。"""
    return f"{stem}-{index}{extension.lower()}" if plain else f"{stem}-cd{index}{extension.lower()}"


def _identical_pairs(paths: list[str]) -> list[tuple[str, str]] | None:
    """逐字节相同的文件对（先比大小，大小相同才比内容）；任一文件无法读取 → ``None``。"""
    import filecmp
    sizes: dict[int, list[str]] = {}
    for path in paths:
        try:
            sizes.setdefault(os.path.getsize(path), []).append(path)
        except OSError:
            return None
    pairs: list[tuple[str, str]] = []
    for same in sizes.values():
        for i in range(len(same)):
            for j in range(i + 1, len(same)):
                try:
                    if filecmp.cmp(same[i], same[j], shallow=False):
                        pairs.append((same[i], same[j]))
                except OSError:
                    return None
    return pairs


def _mixed_reason(paths: list[str], infos: list) -> tuple[str | None, list[str], bool]:
    """rc8（Owner 2026-12-02 的真实文件）：同号文件里**有的**带分段后缀、有的没有。

    * 恰好一个没有后缀，其余是 2、3 … N 且写法一致（``X.mp4`` + ``X-2.mp4``、``X.mp4`` + ``X_2.mp4``）：没有后缀的是第 1 段，
      按完整分段组整理为 ``-cd1`` … ``-cdN``；
    * 其它混合（``X_1`` / ``X_2`` / ``X_sp1`` / ``X_sp2``、完整版与分段并存 …）：不能确定哪个是哪段，按 rc6 的“同号不同文件”规则编号为
      ``-1`` … ``-N``（有数字分段后缀的按序号在前，其余按文件名顺序）。
    两种情况下都要求没有逐字节相同的文件（重复下载）；括号序号（``(1)``）、多个番号、分段序号重复、写法混用、超过上限仍然阻塞。"""
    if len(paths) > MAX_PARTS:
        return (f"文件超过 {MAX_PARTS} 个", [], False)
    if any(i is not None and (i[0].startswith("(") or i[1] == 0) for i in infos):
        return ("括号中的序号（如 “(1)”“(2)”）通常是重复下载时自动加的编号，不当作分段", [], False)
    styled = [(i, p) for i, p in zip(infos, paths) if i is not None]
    if len({i[0] for i, _p in styled}) > 1:
        return ("分段后缀的写法不一致", [], False)
    if len({i[1] for i, _p in styled}) != len(styled):
        return ("分段序号重复", [], False)
    pairs = _identical_pairs(paths)
    if pairs is None:
        return ("其中有文件无法读取，无法确认内容是否相同", [], False)
    if pairs:
        a, b = pairs[0]
        return (f"其中 {os.path.basename(a)} 与 {os.path.basename(b)} 逐字节相同（重复下载），只需保留一个", [], False)
    numbered = [p for _i, p in sorted(styled, key=lambda t: t[0][1])]
    unsuffixed = sorted((p for i, p in zip(infos, paths) if i is None), key=lambda p: (os.path.basename(p).casefold(), os.path.normcase(p)))
    one_unsuffixed = len(unsuffixed) == 1
    consecutive = sorted(i[1] for i, _p in styled) == list(range(2, len(styled) + 2))
    same_place = (len({os.path.normcase(os.path.dirname(p)) for p in paths}) == 1
                  and len({os.path.splitext(p)[1].lower() for p in paths}) == 1)
    if one_unsuffixed and consecutive and same_place:
        return None, unsuffixed + numbered, False
    return None, numbered + unsuffixed, True


def _reason(paths: list[str]) -> tuple[str | None, list[str], bool]:
    """完整分段组返回 ``(None, 按序号排列的路径, 是否为“无后缀、内容不同”的编号组)``；否则返回 ``(原因, [], False)``。"""
    if any(len(_distinct_numbers(os.path.basename(p))) > 1 for p in paths):
        return ("其中有文件名含多个不同的 FC2 番号（无法确定是哪部作品）", [], False)        # R5-03（rc3 F03 同一规则）
    infos = [segment_info(os.path.basename(p)) for p in paths]
    plain = sum(1 for i in infos if i is None)
    if plain == len(paths):
        # rc6（Owner 2026-12-02）：同号、都没有分段后缀的文件。Owner 确认它们是目录中两个不同的文件——内容不同就按文件名顺序
        # 编号为 -1、-2 …整理；逐字节相同的是重复下载，不能整理成两段（只保留一个）
        if len(paths) > MAX_PARTS:
            return (f"文件超过 {MAX_PARTS} 个", [], False)
        pairs = _identical_pairs(paths)
        if pairs is None:
            return ("其中有文件无法读取，无法确认内容是否相同", [], False)
        if pairs:
            a, b = pairs[0]
            return (f"其中 {os.path.basename(a)} 与 {os.path.basename(b)} 逐字节相同（重复下载），只需保留一个", [], False)
        ordered = sorted(paths, key=lambda p: (os.path.basename(p).casefold(), os.path.normcase(p)))
        return None, ordered, True
    if plain:
        return _mixed_reason(paths, infos)
    if any(style.startswith("(") for style, _k in infos):
        return ("括号中的序号（如 “(1)”“(2)”）通常是重复下载时自动加的编号，不当作分段", [], False)   # R5-06
    if len({style for style, _k in infos}) > 1:
        return ("分段后缀的写法不一致", [], False)
    if len({os.path.normcase(os.path.dirname(p)) for p in paths}) > 1:
        return ("这些分段不在同一个目录中", [], False)
    if len({os.path.splitext(p)[1].lower() for p in paths}) > 1:
        return ("这些分段的文件类型（扩展名）不同", [], False)
    numbers = [k for _s, k in infos]
    if len(set(numbers)) != len(numbers):
        return ("分段序号重复", [], False)
    if len(paths) > MAX_PARTS:
        return (f"分段超过 {MAX_PARTS} 个", [], False)
    missing = sorted(set(range(1, max(numbers) + 1)) - set(numbers))
    if 0 in numbers or missing:
        text = "、".join(str(k) for k in missing) if missing else "0"
        return (f"分段不完整（缺第 {text} 段）" if missing else "分段序号从 0 开始，无法确定顺序", [], False)
    ordered = [p for _k, p in sorted(zip(numbers, paths))]
    return None, ordered, False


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
        reason, ordered, plain = _reason(paths)
        if reason is None:
            infos = [segment_info(os.path.basename(p)) for p in ordered]
            style = "" if plain else next(i[0] for i in infos if i is not None)       # rc8：第 1 段可以是没有后缀的那个文件
            sets[os.path.normcase(ordered[0])] = PartSet(number, tuple(ordered), style, plain)
            hidden.update(os.path.normcase(p) for p in ordered[1:])
            continue
        names = "、".join(os.path.basename(p) for p in paths[:4]) + ("…" if len(paths) > 4 else "")
        text = (f"同一作品 {number} 在本批中有 {len(paths)} 个文件（{names}），{reason}：本条不会被整理，源文件保留。"
                "处理方法：如果它们是同一作品的几段，把文件名改为 "
                f"{number}-1、{number}-2 …（或 -cd1、-cd2 …）后重新预览即可整理；如果是重复文件，只保留一个")
        for path in paths:
            notes[os.path.normcase(path)] = text
    kept = tuple(item for item in items if os.path.normcase(item.source_path) not in hidden)
    return MultipartAnalysis(kept, sets, notes)
