"""Input snapshot, FC2 number recognition and Phase A in-batch conflicts (P4-C8 contract 8, 14, 19.6.1).

Pure functions: zero network, zero filesystem access, no engine / image client. The only use of
``os`` is ``os.path.basename`` (number recognition) and ``os.name`` (conflict key); numbers come
from the frozen Phase 1 ``normalize_fc2_number`` -- there is no second parser.

``bounded_snapshot`` is the **only** place that reads the caller's ``items`` container. It never
calls ``len(items)`` / ``tuple(items)`` / ``list(items)``: it iterates once, collects at most
``MAX_BATCH_ITEMS`` references and probes exactly once more for overflow, so resource correctness
never depends on the caller's ``__len__``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping, Sequence, Set
from dataclasses import dataclass

from fc2_metadata_core.normalize import FC2RecognitionStatus, normalize_fc2_number
from fc2_organizer.discovery import DiscoveredMediaItem
from fc2_organizer.orchestration.errors import OrchestrationInputError, OrchestrationResourceLimitError
from fc2_organizer.orchestration.models import MAX_BATCH_ITEMS, IssueReason, ResourceLimitReason, type_name

__all__ = ["Recognition", "bounded_snapshot", "validate_media_items", "recognize", "fc2_recognition_text", "fc2_path_recognition_text"]

_MAX_REPORTED_INVALID = 10
_TEXT_TYPES = (str, bytes, bytearray, memoryview)


def _container_failure(items: object) -> str | None:
    """Contract section 8 container kinds, judged on ``type(items)`` (``__class__`` is never consulted)."""
    cls = type(items)
    if issubclass(cls, _TEXT_TYPES):
        return "items must be a Sequence of DiscoveredMediaItem, not a single text / bytes value"
    if issubclass(cls, (Set, Mapping, Iterator)) or not issubclass(cls, Sequence):
        return f"items must be an ordered Sequence (list / tuple) of DiscoveredMediaItem, not {type_name(items)}"
    return None


def bounded_snapshot(items: object) -> tuple[object, ...]:
    """Contract section 19.6.1: container check, then a bounded single pass.

    ``iter(items)`` once; at most ``MAX_BATCH_ITEMS`` elements collected; exactly one overflow
    ``next()``. A ``MAX_BATCH_ITEMS + 1``-th element raises
    ``OrchestrationResourceLimitError(BATCH_ITEM_LIMIT)`` immediately (its reference is not kept and
    nothing more is read). An ordinary ``Exception`` from ``iter()`` / ``next()`` (``StopIteration``
    ending the pass aside) becomes ``OrchestrationInputError`` naming only its class; any other
    ``BaseException`` propagates unchanged. Element types are *not* checked here.
    """
    failure = _container_failure(items)
    if failure is not None:
        raise OrchestrationInputError(failure)
    iteration_error: str | None = None
    overflow = False
    collected: list[object] = []
    try:
        iterator = iter(items)
    except Exception as exc:  # noqa: BLE001 - mapped to a typed input error below, never chained
        iteration_error = type_name(exc)
    if iteration_error is None:
        exhausted = False
        while len(collected) < MAX_BATCH_ITEMS:
            try:
                collected.append(next(iterator))
            except StopIteration:
                exhausted = True
                break
            except Exception as exc:  # noqa: BLE001
                iteration_error = type_name(exc)
                break
        if iteration_error is None and not exhausted:
            try:
                next(iterator)  # the single overflow probe; its element is never bound
            except StopIteration:
                pass
            except Exception as exc:  # noqa: BLE001
                iteration_error = type_name(exc)
            else:
                overflow = True
    if overflow:
        collected.clear()
        raise OrchestrationResourceLimitError(ResourceLimitReason.BATCH_ITEM_LIMIT)
    if iteration_error is not None:
        collected.clear()
        raise OrchestrationInputError(f"iterating items raised {iteration_error}")
    snapshot = tuple(collected)
    collected.clear()
    return snapshot


def validate_media_items(snapshot: tuple[object, ...]) -> tuple[DiscoveredMediaItem, ...]:
    """All-or-nothing strict element check (contract section 8): every element must be an exact
    ``DiscoveredMediaItem``; the message lists at most 10 offending indices with class names and
    always the total count. No hook of a rejected element is run."""
    invalid: list[str] = []
    invalid_count = 0
    for index, element in enumerate(snapshot):
        if type(element) is DiscoveredMediaItem:
            continue
        invalid_count += 1
        if len(invalid) < _MAX_REPORTED_INVALID:
            invalid.append(f"[{index}] {type_name(element)}")
    if invalid_count:
        more = f" (+{invalid_count - len(invalid)} more)" if invalid_count > len(invalid) else ""
        raise OrchestrationInputError(
            f"{invalid_count} element(s) are not DiscoveredMediaItem: {', '.join(invalid)}{more}")
    return snapshot  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class Recognition:
    """Number recognition + Phase A verdict for one snapshot position (internal).

    ``reason`` is ``None`` (recognized, no conflict), ``NUMBER_NOT_RECOGNIZED`` or a
    ``DUPLICATE_*_IN_BATCH`` reason; ``conflict_with`` is the ascending union of peer indices.
    """

    index: int
    media_item: DiscoveredMediaItem
    canonical_number: str | None
    reason: IssueReason | None
    conflict_with: tuple[int, ...]


_DIGITS = "0123456789"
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


def fc2_path_recognition_text(path: str) -> str:
    """rc8（Owner 2026-12-02：“有文件夹获取番号的，也有文件名取番号的，也有纯文件名取番号的，文件会保存的特别乱，这就是刮削器整理的意义”）：
    一个文件的番号按这个顺序取，先找到的为准：

    ① 文件名里的番号（``fc2_recognition_text(<文件名>)``，含 rc7 / rc8 的各种写法）；
    ② 文件名**只有**数字（``4535253.mp4``——“纯数字一般情况下就是番号的数字部分”）：6–8 位数字直接接受；5 位数字太像普通编号，只有所在文件夹名里有同一个
       FC2 番号才接受；带别的文字的文件名（``4535253_sp``、``2024-01-01``）与 9 位以上数字不折叠；
    ③ 文件名里没有番号：用最近两级文件夹名里的 FC2 番号（先近后远；某一级里有多个不同的番号就放弃）。

    纯字符串处理（本包不用正则）。"""
    name = os.path.basename(path)
    folded = fc2_recognition_text(name)
    if normalize_fc2_number(folded).status is FC2RecognitionStatus.RECOGNIZED:
        return folded                                                        # ① 文件名里的番号
    dot = name.rfind(".")
    stem, extension = (name[:dot], name[dot:]) if dot > 0 else (name, "")
    folders = path.replace("\\", "/").rstrip("/").split("/")[:-1]
    folder_number = _folder_number(folders)
    # ② 纯数字文件名：6–7 位直接接受；5 位要文件夹确认；以 0 开头（不是 FC2 番号）与 8 位（几乎都是日期 20231105）不接受（评审 R8-03）
    if 5 <= len(stem) <= 7 and stem[0] != "0" and all(char in _DIGITS for char in stem):
        if len(stem) >= 6 or folder_number == "FC2-" + stem:
            return "FC2-" + stem + extension
    # ③ 文件名里没有番号才看文件夹；文件名里有被语法拒绝的 FC2 写法（FC2-PPV-123456789、FC2-PPV-4565638abc）或别的作品编号
    #   （ABP-123）时不看——那是另一个文件，不是这个文件夹的作品（评审 R8-01）
    if folder_number is not None and "fc2" not in name.casefold() and not _has_other_code(name):
        return folder_number + extension
    return folded


def _has_other_code(name: str) -> bool:
    """文件名里有别的作品编号的形状：2–6 个 ASCII 字母、一个连字符、2–5 个数字（``ABP-123``、``FSDSS-169``），字母前、数字后都不是字母 / 数字。"""
    size = len(name)
    for dash, char in enumerate(name):
        if char != "-":
            continue
        letters = dash
        while letters > 0 and name[letters - 1].isascii() and name[letters - 1].isalpha():
            letters -= 1
        digits = dash + 1
        while digits < size and name[digits] in _DIGITS:
            digits += 1
        if (2 <= dash - letters <= 6 and 2 <= digits - dash - 1 <= 5 and name[letters:dash].casefold() not in _PART_WORDS
                and not (digits < size and name[digits].isascii() and name[digits].isalpha())):
            return True
    return False


_PART_WORDS = frozenset({"part", "pt", "cd", "disc", "disk", "vol", "ep", "scene", "video", "clip", "no", "chapter", "ch"})   # “part-01”“cd-02”不是作品编号


def _digit_runs(text: str) -> list[str]:
    runs, current = [], ""
    for char in text + " ":
        if char in _DIGITS:
            current += char
        elif current:
            runs.append(current)
            current = ""
    return runs


def _folder_number(folders: list[str]) -> str | None:
    """最近两级文件夹名里的 FC2 番号（先近后远）；没有则 ``None``。一级文件夹名里还有第二个番号、或还有别的 6–8 位数字（``3000000~3000100`` 这样的区间、
    ``1111111 2222222`` 这样的并列）时放弃，不猜（评审 R8-04）。"""
    for folder in reversed(folders[-2:]):
        text = fc2_recognition_text(folder)
        verdict = normalize_fc2_number(text)
        if verdict.status is not FC2RecognitionStatus.RECOGNIZED:
            continue
        digits = verdict.canonical[4:]
        rest = text.replace(digits, "", 1)
        if normalize_fc2_number(rest).status is FC2RecognitionStatus.RECOGNIZED or any(6 <= len(run) <= 8 for run in _digit_runs(rest)):
            return None
        return verdict.canonical
    return None


def _canonical_number(item: DiscoveredMediaItem) -> str | None:
    result = normalize_fc2_number(fc2_path_recognition_text(item.source_path))
    return result.canonical if result.status is FC2RecognitionStatus.RECOGNIZED else None


def _source_key(source_path: str) -> str:
    return source_path.casefold() if os.name == "nt" else source_path


def _peers(groups: dict[str, list[int]], size: int) -> list[set[int]]:
    peers: list[set[int]] = [set() for _ in range(size)]
    for members in groups.values():
        if len(members) >= 2:
            for member in members:
                peers[member].update(other for other in members if other != member)
    return peers


def recognize(snapshot: tuple[DiscoveredMediaItem, ...]) -> tuple[Recognition, ...]:
    """Contract section 14.1-14.2 over a validated snapshot, output in index order.

    Recognized items are grouped by source key (Windows ``casefold``, POSIX exact) and by canonical
    number (== target directory). Every member of a group of size >= 2 is a conflict; the same-source
    reason wins over the same-target reason. Group keys only group; they never decide order.
    """
    numbers = [_canonical_number(item) for item in snapshot]
    by_source: dict[str, list[int]] = {}
    by_target: dict[str, list[int]] = {}
    for index, (item, number) in enumerate(zip(snapshot, numbers)):
        if number is None:
            continue
        by_source.setdefault(_source_key(item.source_path), []).append(index)
        by_target.setdefault(number, []).append(index)
    source_peers = _peers(by_source, len(numbers))
    target_peers = _peers(by_target, len(numbers))
    recognitions = []
    for index, (item, number) in enumerate(zip(snapshot, numbers)):
        if number is None:
            reason = IssueReason.NUMBER_NOT_RECOGNIZED
        elif source_peers[index]:
            reason = IssueReason.DUPLICATE_SOURCE_IN_BATCH
        elif target_peers[index]:
            reason = IssueReason.DUPLICATE_TARGET_IN_BATCH
        else:
            reason = None
        conflict_with = tuple(sorted(source_peers[index] | target_peers[index]))
        recognitions.append(Recognition(index, item, number, reason, conflict_with))
    return tuple(recognitions)
