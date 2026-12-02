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
from dataclasses import dataclass, field

from fc2_metadata_core.normalize import normalize_fc2_number
from fc2_organizer.orchestration.recognition import fc2_path_recognition_text, fc2_recognition_text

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
    warning: str = ""              # rc11 / rc12：没有缩略图可核对、分段与完整版并存、疑似假分段等提醒（显示在预览里）

    @property
    def count(self) -> int:
        return len(self.members)


@dataclass(frozen=True)
class MultipartAnalysis:
    items: tuple                   # 交给 P4 的条目（完整分段组只保留第 1 段）
    sets: dict                     # 第 1 段源路径（normcase）→ PartSet
    notes: dict                    # 源路径（normcase）→ 不整理的具体原因（同号但不是完整分段组）
    sides: dict = field(default_factory=dict)   # rc11：留下的那个条目的源路径（normcase）→ [SideFile]（重复副本 / 待确认，不交给 P4）
    held: dict = field(default_factory=dict)    # rc11：源路径（normcase）→ (类别, 原因)：这个条目本身不整理（疑似广告 / 样片）
    # rc13：带分段后缀、但已确认是完整版的文件（R4 / R11：旧版改名成 -1 的完整版）→ 不按“单独的分段”阻塞
    wholes: frozenset = frozenset()
    rules: dict = field(default_factory=dict)   # rc13：番号 → 命中的规则（R1 … R12，报告 / 验收用）


def number_of(path: str) -> str | None:
    return normalize_fc2_number(fc2_path_recognition_text(path)).canonical      # rc8：只有数字的文件名由所在文件夹名确认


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


_TRAILING_KEYWORD_RE = re.compile(r"(?:\A|[\s._-])(cd|dvd|disc|disk|part|pt|vol)[\s._-]*([0-9]{1,2})\Z", re.IGNORECASE)
_TRAILING_BARE_RE = re.compile(r"[\s._-]([0-9]{1,2})\Z")


def trailing_info(name: str, *, bare: bool = False) -> tuple[str, int] | None:
    """rc11（审核报告 A2）：文件名**末尾**的分段后缀。已整理过的来源文件名是 ``<番号> <标题>-cd1.mp4``——番号后面紧跟的是标题，
    ``segment_info`` 看不到末尾的 ``-cd1``，于是整组被当成“没有后缀”改编成 ``-1/-2``。

    ``bare=False``：只认带关键字的写法（``-cd1`` / ``part2`` / ``disc1`` …），单个文件就可以确定。
    ``bare=True``：另外认末尾的纯数字（``标题-1``）；标题本身可能以数字结尾，所以只在整组都有、序号恰好是 1..N 时才使用（见 ``_segment_infos``）。"""
    stem = fc2_recognition_text(os.path.splitext(name)[0]).rstrip()
    match = _TRAILING_KEYWORD_RE.search(stem)
    if match is not None:
        return match.group(1).lower(), int(match.group(2))
    if bare:
        match = _TRAILING_BARE_RE.search(stem)
        if match is not None:
            return "", int(match.group(1))
    return None


def _segment_infos(paths: list[str]) -> list[tuple[str, int] | None]:
    """每个文件的分段信息：先看番号后紧跟的后缀（rc4 / rc5 规则），没有时看文件名末尾的关键字后缀（rc11），
    整组都没有时，再看末尾的纯数字后缀（要求整组齐全且恰好是 1..N）。"""
    names = [os.path.basename(p) for p in paths]
    infos = [segment_info(n) or trailing_info(n) for n in names]
    if all(i is None for i in infos) and len(names) >= 2:
        bare = [trailing_info(n, bare=True) for n in names]
        if (all(b is not None for b in bare) and sorted(b[1] for b in bare) == list(range(1, len(names) + 1))
                and len({os.path.splitext(n)[1].lower() for n in names}) == 1):
            return bare
    return infos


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


def _natural(text: str) -> tuple[tuple[int, int | str], ...]:
    """自然序：``part2`` 排在 ``part10`` 前（评审 R8-02）；数字段按数值，其余按小写文字。"""
    chunks: list[tuple[int, int | str]] = []
    digits = ""
    letters = ""
    for char in text.casefold() + "\0":
        if char in "0123456789":
            if letters:
                chunks.append((1, letters))
                letters = ""
            digits += char
        else:
            if digits:
                chunks.append((0, int(digits)))
                digits = ""
            letters += char
    if letters.strip("\0"):
        chunks.append((1, letters.strip("\0")))
    return tuple(chunks)


def _order_key(path: str) -> tuple[tuple[tuple[int, int | str], ...], str]:
    return _natural(os.path.basename(path)), os.path.normcase(path)


def _reason(paths: list[str]) -> tuple[str | None, list[str], bool]:
    """完整分段组 / 编号组返回 ``(None, 排好序的路径, plain)``；否则返回 ``(原因, [], False)``。

    * ``plain = False``（目标 ``<名>-cd1`` … ``-cdN``）：分段齐全——写法一致的数字后缀恰好是 1..N，或者恰好一个没有后缀的文件（第 1 段）加上 2..N，
      扩展名相同。分段可以放在不同的文件夹里（Owner 2026-12-02：每个分段各下载在自己的文件夹）。
    * ``plain = True``（rc6 / rc8，目标 ``<名>-1`` … ``-N``）：其它情况——都没有后缀（rc6）、完整版与分段并存、``_sp`` 之类的特别篇、缺号、
      从 0 开始、写法不一致、扩展名不同……不能确定哪个是哪段，但内容不同的文件都是这部作品的文件，按顺序编号整理（一个没有后缀的文件在最前，
      有数字后缀的按序号，其余按文件名）。
    不整理（整组阻塞、源文件保留）：文件名含多个番号、有大小与内容都逐字节相同的文件（重复下载，只需保留一个；只按内容判断，文件名不参与）、
      文件无法读取、超过 ``MAX_PARTS`` 个。括号序号（``(1)``）内容不同时按 ``plain`` 编号整理。"""
    if any(len(_distinct_numbers(os.path.basename(p))) > 1 for p in paths):
        return ("其中有文件名含多个不同的 FC2 番号（无法确定是哪部作品）", [], False)        # R5-03（rc3 F03 同一规则）
    if len(paths) > MAX_PARTS:
        return (f"文件超过 {MAX_PARTS} 个", [], False)
    infos = _segment_infos(paths)
    # rc8（Owner 2026-12-02）：只有“大小相同且内容逐字节相同”才算重复，文件名不参与判断；括号序号 “(1)” 不再凭名字猜成重复——
    # 内容不同就按编号整理（不当作 -cd 分段，见下面 regular），内容相同由下面的重复检查阻塞。
    pairs = _identical_pairs(paths)
    if pairs is None:
        return ("其中有文件无法读取，无法确认内容是否相同", [], False)
    if pairs:
        a, b = pairs[0]
        return (f"其中 {os.path.basename(a)} 与 {os.path.basename(b)} 逐字节相同（重复下载），只需保留一个", [], False)
    styled = [(i, p) for i, p in zip(infos, paths) if i is not None]
    unsuffixed = sorted((p for i, p in zip(infos, paths) if i is None), key=_order_key)
    numbered = [p for _i, p in sorted(styled, key=lambda t: (t[0][1], _order_key(t[1])))]
    numbers = sorted(i[1] for i, _p in styled)
    regular = (len({i[0] for i, _p in styled}) <= 1 and not any(i[0].startswith("(") for i, _p in styled)
               and len(set(numbers)) == len(numbers)
               and len({os.path.splitext(p)[1].lower() for p in paths}) == 1)
    if regular and not unsuffixed and numbers == list(range(1, len(numbers) + 1)):
        return None, numbered, False
    if regular and len(unsuffixed) == 1 and styled and numbers == list(range(2, len(numbers) + 2)):
        return None, unsuffixed + numbered, False
    if len(unsuffixed) == 1:
        return None, unsuffixed + numbered, True
    return None, numbered + unsuffixed, True

def _name_has_number(path: str) -> bool:
    """文件名里有这部作品的番号。rc12（F9）：纯数字文件名（``4569231.mp4``）里有番号的数字也算——番号是借文件夹名确认的，
    但文件名本身写着同一串数字，不是“没有番号的广告”。"""
    name = os.path.basename(path)
    if normalize_fc2_number(fc2_recognition_text(name)).canonical is not None:
        return True
    number = number_of(path)
    if number is None:
        return False
    digits = number.rsplit("-", 1)[-1]
    return re.search(rf"(?<![0-9]){re.escape(digits)}(?![0-9])", name) is not None


AD_TEXT = "疑似广告 / 样片：文件名里没有番号（借用了文件夹名里的），而且时长只有 {minutes:.1f} 分钟（短于 3 分钟）"


def analyse(items, *, dedup: bool = True) -> MultipartAnalysis:
    """把一批扫描条目中的完整分段组折叠为第 1 段，其余同号条目照旧交给 P4（P4 会按同号阻塞）并附上具体原因。

    rc11：同号文件先去掉“重复副本 / 同一部片的另一个版本”（``dedup.resolve_group``）与“疑似广告 / 样片”——它们不交给 P4，
    作为 ``sides`` 挂在留下的那个条目上（该条目整理成功之后由 ``archive`` 归档）。``dedup=False`` 回到 rc10 的行为。"""
    from fc2_organizer_app.dedup import SideFile, is_suspected_ad, resolve_group
    from fc2_organizer_app.mediainfo import read_media_info

    groups: dict[str, list] = {}
    for item in items:
        number = number_of(item.source_path)
        if number is not None:
            groups.setdefault(number, []).append(item)
    sets: dict[str, PartSet] = {}
    notes: dict[str, str] = {}
    hidden: set[str] = set()
    sides: dict[str, list] = {}
    held: dict[str, tuple[str, str]] = {}
    wholes: set[str] = set()
    rules: dict[str, str] = {}

    def ad_reason(path: str) -> str | None:
        if not dedup or not is_suspected_ad(path, _name_has_number(path)):
            return None
        info = read_media_info(path)
        return AD_TEXT.format(minutes=(info.duration_seconds or 0) / 60.0)

    for number, members in groups.items():
        paths = [m.source_path for m in members]
        extra: list = []                       # 挂在留下的条目上的同号文件
        warning = ""
        ads = {p: r for p in paths if (r := ad_reason(p)) is not None}
        if ads:
            good = [p for p in paths if p not in ads]
            if not good:                       # 全是疑似广告：留第一个作为（被拦下的）条目，其余挂在它上面
                first = sorted(paths, key=_order_key)[0]
                held[os.path.normcase(first)] = ("hold", ads[first])
                for p in paths:
                    if p != first:
                        extra.append(SideFile(p, "hold", ads[p], None))
                paths = [first]
            else:
                extra.extend(SideFile(p, "hold", r, None) for p, r in ads.items())
                paths = good
        if len(paths) >= 2 and dedup:
            resolution = resolve_group(paths, _order_key, _segment_infos)
            if resolution is not None:
                rules[number] = resolution.rule
                extra.extend(resolution.sides)
                warning = resolution.warning
                if resolution.hold_all:
                    # rc13 原则 3：拿不准 → 整组进“待确认”（不按分段编号）；第一个文件作为被拦下的条目，其余挂在它上面
                    group = sorted(resolution.remaining, key=_order_key)
                    first = group[0]
                    held[os.path.normcase(first)] = ("hold", resolution.hold_all)
                    extra = [SideFile(p, "hold", resolution.hold_all, None) for p in group[1:]] + extra
                    paths = [first]
                else:
                    paths = resolution.remaining
                    if resolution.complete is not None:
                        wholes.add(os.path.normcase(resolution.complete))
        for side in extra:
            hidden.add(os.path.normcase(side.path))
        if len(paths) < 2:
            if extra:
                sides.setdefault(os.path.normcase(paths[0]), []).extend(extra)
            continue
        reason, ordered, plain = _reason(paths)
        if reason is None:
            infos = _segment_infos(ordered)
            style = "" if plain else next(i[0] for i in infos if i is not None)       # rc8：第 1 段可以是没有后缀的那个文件
            sets[os.path.normcase(ordered[0])] = PartSet(number, tuple(ordered), style, plain, warning)   # rc12：-cdN 组也显示提醒（F5）
            hidden.update(os.path.normcase(p) for p in ordered[1:])
            if extra:
                sides.setdefault(os.path.normcase(ordered[0]), []).extend(extra)
            continue
        names = "、".join(os.path.basename(p) for p in paths[:4]) + ("…" if len(paths) > 4 else "")
        text = (f"同一作品 {number} 在本批中有 {len(paths)} 个文件（{names}），{reason}：本条不会被整理，源文件保留。"
                "处理方法：如果它们是同一作品的几段，把文件名改为 "
                f"{number}-1、{number}-2 …（或 -cd1、-cd2 …）后重新预览即可整理；如果是重复文件，只保留一个")
        for path in paths:
            notes[os.path.normcase(path)] = text
    # 单个文件的疑似广告（不在多文件组里）
    for number, members in groups.items():
        if len(members) == 1:
            path = members[0].source_path
            reason = ad_reason(path)
            if reason is not None:
                held[os.path.normcase(path)] = ("hold", reason)
    kept = tuple(item for item in items if os.path.normcase(item.source_path) not in hidden)
    return MultipartAnalysis(kept, sets, notes, sides, held, frozenset(wholes), rules)
