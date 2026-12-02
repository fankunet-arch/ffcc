"""预览与结果的用户报告：逐条状态、失败原因、目标路径、标题、字段来源（F06）、字幕结果；导出 JSON / CSV。

报告只含本地路径、番号、标题与结构化状态；不含凭据、响应体或来源站点的原始文本。
"""

from __future__ import annotations

import csv
import json
import os
import secrets
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from fc2_organizer.execution import ExecutionStatus
from fc2_organizer.orchestration import ExecutionDisposition, IssueReason, ItemWarning, OrchestrationStage, PreviewState

from fc2_organizer_app.companions import CompanionStatus
from fc2_organizer_app.imaging import role_failure_text
from fc2_organizer_app.multipart import part_target_name
from fc2_organizer_app.sidecar_trickplay import KIND as TRICKPLAY_KIND, trickplay_root
from fc2_organizer_app.workflow import PreviewRound, RunResult, film_in_library

__all__ = ["ReportRow", "preview_rows", "result_rows", "export_report", "REASON_TEXT", "COMPANION_TEXT",
           "STATUS_CODES", "status_counts", "status_summary_text", "csv_safe"]

# rc3 B04：GUI / CLI / CSV / JSON / 执行日志共用的业务状态码
STATUS_CODES = ("SUCCESS", "PARTIAL", "FAILED", "CANCELLED", "BLOCKED", "NOT_STARTED")
STATUS_CODE_TEXT = {"SUCCESS": "成功", "PARTIAL": "部分成功", "FAILED": "失败", "CANCELLED": "已取消",
                    "BLOCKED": "阻塞", "NOT_STARTED": "未开始", "READY": "可整理", "HELD": "待确认"}
HELD_TEXT = "待确认"           # rc13：本条（连同同号文件）整组移进 _FFCC\待确认，不计入阻塞
_BLOCKING_REASONS = frozenset({IssueReason.NUMBER_NOT_RECOGNIZED, IssueReason.DUPLICATE_SOURCE_IN_BATCH,
                               IssueReason.DUPLICATE_TARGET_IN_BATCH, IssueReason.PREFLIGHT_BLOCKED})

REASON_TEXT = {
    IssueReason.NUMBER_NOT_RECOGNIZED: "文件名中未识别到 FC2 番号",
    IssueReason.DUPLICATE_SOURCE_IN_BATCH: "同一源文件在本批中重复（硬链接）",
    IssueReason.DUPLICATE_TARGET_IN_BATCH: "本批中多个文件指向同一目标（同号）",
    IssueReason.METADATA_UNAVAILABLE: "所有来源都未取得元数据",
    IssueReason.METADATA_ENGINE_FAILURE: "元数据引擎异常",
    IssueReason.PLANNING_REJECTED: "无法生成整理计划",
    IssueReason.PUBLICATION_REJECTED: "元数据不满足发布要求",
    IssueReason.NFO_RENDER_FAILED: "NFO 生成失败",
    IssueReason.IMAGE_ACQUISITION_ERROR: "图片获取失败",
    IssueReason.MANIFEST_REJECTED: "产物清单校验失败",
    IssueReason.PREFLIGHT_BLOCKED: "执行前检查未通过（目标已存在 / 源已变化等）",
    IssueReason.PREFLIGHT_REJECTED: "执行前检查被拒绝",
    IssueReason.CHECKPOINT_REJECTED: "续传检查点失效",
    IssueReason.EXECUTION_FAILED: "执行失败（源文件保留）",
    IssueReason.EXECUTION_PARTIAL: "部分完成（已完成的步骤见结果，可续传）",
    IssueReason.EXECUTION_REJECTED: "执行被拒绝",
    IssueReason.EXECUTION_ABORTED: "执行中止",
}

COMPANION_TEXT = {
    CompanionStatus.PLANNED: "将移动",
    CompanionStatus.MOVED: "已移动",
    CompanionStatus.CONFLICT: "目标已存在，未覆盖",
    CompanionStatus.SKIPPED_CHANGED: "预览后被修改，已跳过",
    CompanionStatus.SKIPPED_FILM_NOT_DONE: "影片尚未完成，字幕保留原处（续传完成后移动）",
    CompanionStatus.PUBLISHED_SOURCE_KEPT: "已复制到目标但源未删除",
    CompanionStatus.FAILED: "移动失败，源保留",
}


@dataclass(frozen=True)
class ReportRow:
    index: int
    source_path: str
    number: str
    status: str            # 预览：可整理 / 阻塞 / 未就绪；结果：成功 / 部分成功 / 失败 / 未就绪 / 未选择 / 已取消
    reason: str
    target_media_path: str
    title: str
    field_sources: str     # "title←fc2db_net; poster_urls←javdb …"
    subtitles: str
    warnings: str
    retryable: str
    status_code: str = ""   # rc3 B04：SUCCESS / PARTIAL / FAILED / CANCELLED / BLOCKED / NOT_STARTED（预览：READY / BLOCKED / FAILED）
    gaps: str = ""          # rc3 B04：资料缺口（来源未提供 / 下载失败 / 字幕未完成 ...），用户可读
    destination: str = ""   # rc11：去向——这个文件（以及同号的重复副本 / 待确认文件）最终会去哪里


def _field_sources(metadata_item) -> tuple[str, str]:
    result = getattr(metadata_item, "aggregation_result", None) if metadata_item is not None else None
    meta = getattr(result, "metadata", None)
    if meta is None:
        return "", ""
    pairs = "; ".join(f"{name}←{','.join(src)}" for name, src in sorted(meta.field_sources.items()))
    return meta.title or "", pairs


def _reason(issue) -> str:
    if issue is None:
        return ""
    text = REASON_TEXT.get(issue.reason, issue.reason.value)
    return f"{text}（{issue.stage.value}）"


_ROLE_TEXT = {"poster": "poster", "fanart": "fanart", "thumb": "thumb", "extrafanart": "extrafanart"}
_ABSENT = {ItemWarning.POSTER_ABSENT: "poster", ItemWarning.FANART_ABSENT: "fanart",
           ItemWarning.THUMB_ABSENT: "thumb", ItemWarning.NO_EXTRAFANART: "extrafanart"}


def _image_gaps(item) -> tuple[list[str], bool]:
    """返回 (缺口说明, 是否有“来源提供了但下载失败”的图片)。来源本身没有提供某种图片不算传输失败，但要写明。"""
    warnings = set(getattr(item, "warnings", ()) or ())
    failures = getattr(item, "image_failures", ()) or ()
    failed_roles = {f.role.value for f in failures}
    holder = getattr(item, "metadata", None)
    meta = getattr(getattr(holder, "aggregation_result", None), "metadata", None)
    gaps: list[str] = []
    download_failed = False
    for warning, role in _ABSENT.items():
        if warning not in warnings:
            continue
        if role in failed_roles:
            # rc4 §5：写明真实原因（例：WebP 图片已损坏 / HTTP 404），转换失败不被笼统地说成“下载失败”
            gaps.append(f"{_ROLE_TEXT[role]} 未取得（{role_failure_text(failures, role, meta)}）")
            download_failed = True
        else:
            gaps.append(f"来源未提供 {_ROLE_TEXT[role]}")
    recovered = sorted(r for r in failed_roles if r not in {_ABSENT[w] for w in warnings if w in _ABSENT})
    if recovered:
        gaps.append("部分图片候选下载失败（已改用其它候选）：" + "、".join(recovered))
    if ItemWarning.METADATA_PARTIAL in warnings:
        gaps.append("部分来源失败，字段可能不全")
    if ItemWarning.LEFTOVER_TEMPORARIES in warnings:
        gaps.append("目标目录残留本软件临时文件")
    return gaps, download_failed


NUMBER_CONFLICT_TEXT = "文件名中含多个不同的 FC2 番号（{numbers}），无法确定是哪部作品：本条不会被整理，请改正文件名"
PATH_TOO_LONG_TEXT = "目标路径过长（{n} 字符，超过 Windows 260 字符限制）：请缩短目标媒体库路径或启用 Windows 长路径支持；本条不会被整理"
SEGMENT_TEXT = ("文件名在番号后带有分段 / 序号后缀「{suffix}」，可能只是多分段作品中的一段，单独一个文件无法确定是否为完整作品："
                "本条不会被整理，源文件保留，请人工确认（完整的单个文件请去掉该后缀后重新预览）")


def _set_not_processed(part_set) -> str:
    names = "、".join(Path(p).name for p in part_set.members[1:4]) + ("…" if part_set.count > 4 else "")
    return f"多分段作品：共 {part_set.count} 段（其余分段：{names}），本条未整理，全部分段保留在原处"


def _excluded_reason(index: int, holder) -> str | None:
    """rc3 F03 / EL-011 / rc4 §7：被排除、不交给执行器的条目的原因（优先级：多个番号 > 分段后缀 > 路径过长）。"""
    conflict = holder.number_conflicts.get(index)
    if conflict:
        return NUMBER_CONFLICT_TEXT.format(numbers=conflict)
    blocked = getattr(holder, "multipart_blocked", {}).get(index)
    if blocked:
        return blocked
    suffix = getattr(holder, "segment_suffixes", {}).get(index)
    if suffix:
        return SEGMENT_TEXT.format(suffix=suffix)
    too_long = holder.path_too_long.get(index)
    if too_long:
        return PATH_TOO_LONG_TEXT.format(n=too_long)
    return None


_CATEGORY_DIR = {"duplicate": "重复", "hold": "待确认", "failed": "失败", "unrecognized": "未识别",
                 "incomplete": "未下完", "residue": "已处理残留"}


def _archive_label(category: str, number: str) -> str:
    parts = ["_FFCC", _CATEGORY_DIR[category]] + ([number] if number else [])
    return "\\".join(parts)


SIDE_STATUS = {"duplicate": "重复副本", "hold": "待确认"}
SIDE_CODES = {"duplicate": "DUPLICATE", "hold": "HOLD"}       # 不在 STATUS_CODES 里：不计入成功 / 阻塞等汇总


def _side_destination(side, number: str, *, done: bool | None = None, records: dict | None = None,
                      will_run: bool = True) -> str:
    """一个重复副本 / 待确认文件的去向文字。预览（``done=None``）：``will_run`` = 保留的条目会被整理；
    结果：``done`` = 保留的条目整理成功，``records`` = 本轮归档记录（按原路径）。"""
    label = _archive_label(side.category, number)
    if done is None:
        return f"{label}（整理后归档）" if will_run else "留在原处（保留的那份本轮不整理，暂不归档）"
    if done is False:
        return "留在原处（主影片未整理成功，暂不归档）"
    record = (records or {}).get(os.path.normcase(side.path))
    if record is None:
        return "留在原处（未归档）"
    if record.status == "moved":
        return f"已归档到 {label}"
    return f"留在原处（归档未完成：{record.detail or record.status}）"


def _side_destinations(sides, number: str, *, done: bool | None = None, records: dict | None = None,
                       will_run: bool = True) -> list[str]:
    """同号的重复副本 / 待确认文件的去向文字（写在保留的那条的“去向”里）。"""
    return [f"{Path(side.path).name} → {_side_destination(side, number, done=done, records=records, will_run=will_run)}"
            for side in sides or []]


def _side_rows(index: int, sides, number: str, kept_path: str, **kwargs) -> list["ReportRow"]:
    """rc12（F9）：每个重复副本 / 待确认文件自己一行（按文件名能在报告里搜到）。"""
    rows = []
    for side in sides or []:
        rows.append(ReportRow(
            index=index, source_path=side.path, number=number, status=SIDE_STATUS.get(side.category, side.category),
            reason=side.reason, target_media_path="", title="", field_sources="", subtitles="", warnings="",
            retryable="", status_code=SIDE_CODES.get(side.category, side.category.upper()),
            gaps=f"同号保留的是：{Path(side.kept or kept_path).name}",
            destination=_side_destination(side, number, **kwargs)))
    return rows


def _retry_text(holder, number: str | None) -> str:
    """rc12（F10）：第一次所有来源都没有取得元数据（网络 / 限流），批次中自动重试过一次。"""
    ok = getattr(holder, "metadata_retries", {}).get(number or "")
    if ok is None:
        return ""
    return ("元数据第一次未取得（网络 / 限流），自动重试后成功" if ok
            else "元数据第一次未取得（网络 / 限流），自动重试一次仍未取得，可稍后“重试失败项”")


def _folder_number_warning(source_path: str) -> str:
    """文件名里的番号与所在文件夹名里的番号不一致时的提醒（按文件名整理，请人工确认放对了地方）。"""
    from fc2_organizer_app.multipart import _distinct_numbers
    in_name = _distinct_numbers(Path(source_path).name)
    in_folder = _distinct_numbers(Path(source_path).parent.name)
    if in_name and in_folder and in_name.isdisjoint(in_folder):
        return (f"文件名里的番号（{'、'.join(sorted(in_name))}）与所在文件夹名里的番号（{'、'.join(sorted(in_folder))}）不一致："
                "按文件名里的番号整理，请确认文件放对了文件夹")
    return ""


def _note_text(note: str) -> str:
    """同目录“未处理”的说明：字幕未归属（rc3）与缩略图文件夹未移动（rc10，条目文字本身已写明原因）。"""
    return note if note.startswith("缩略图文件夹") else f"同目录字幕未归属：{note}"


def _trickplay_folders(plans) -> dict[str, list]:
    """rc10：把一部影片的 ``.trickplay`` 文件逐个计划 / 结果按目标文件夹合并成一项（报告里不逐文件列出几十行）。"""
    folders: dict[str, list] = {}
    for plan in plans:
        root = trickplay_root(plan.target_path)
        if root is not None:
            folders.setdefault(root, []).append(plan)
    return folders


def preview_rows(round_: PreviewRound) -> list[ReportRow]:
    rows = []
    state_text = {PreviewState.READY: "可整理", PreviewState.BLOCKED: "阻塞", PreviewState.UNPREPARED: "未就绪"}
    state_code = {PreviewState.READY: "READY", PreviewState.BLOCKED: "BLOCKED", PreviewState.UNPREPARED: "FAILED"}
    for item in round_.preview.items:
        title, sources = _field_sources(item.metadata)
        subs = round_.companions.get(item.index, [])
        excluded = _excluded_reason(item.index, round_)
        gaps, _failed = _image_gaps(item) if item.state is PreviewState.READY else ([], False)
        gaps = gaps + [_note_text(note) for note in round_.companion_notes.get(item.index, [])]
        # rc5：同号但不是完整分段组的条目（P4 按同号阻塞），原因写明缺哪一段 / 为什么不能整理
        reason = excluded or round_.multipart_notes.get(item.index) or _reason(item.issue)
        target = item.final_media_path or ""
        part_set = round_.part_sets.get(item.index)
        if part_set is not None and item.index in round_.multipart_targets and not excluded:
            target = round_.multipart_targets[item.index][1]
            first_stem = Path(target).stem
            base = first_stem[: -len("-1")] if part_set.plain else first_stem[: -len("-cd1")]
            last = part_target_name(base, part_set.count, Path(target).suffix, plain=part_set.plain)
            gaps.insert(0, f"多分段作品：共 {part_set.count} 段，整理为 {Path(target).name} … {last}")
        elif part_set is not None:
            gaps.insert(0, _set_not_processed(part_set))        # R5-05：第 1 段未就绪 / 阻塞时也说明这是 N 段作品
        retry_text = _retry_text(round_, item.canonical_number)       # rc12 F10
        if retry_text:
            gaps.append(retry_text)
        mismatch = _folder_number_warning(item.source_path)           # rc11（审核报告 B6）
        if mismatch and not excluded:
            gaps.append(mismatch)
        held = round_.held.get(item.index)
        number_text = item.canonical_number or ""
        if held is not None:
            destination = f"本条不整理 → {_archive_label(held[0], number_text)}（执行时移入，可拖回原处重新预览）"
        elif excluded or item.state is not PreviewState.READY:
            destination = "留在原处（未整理）"
        else:
            destination = f"媒体库：{Path(target).parent.name}" if target else ""
        will_run = held is not None or (not excluded and item.state is PreviewState.READY)    # 待确认的条目执行时连同副本一起归档
        sides_text = _side_destinations(round_.sides.get(item.index), number_text, will_run=will_run)
        if sides_text:
            destination = "；".join([destination] + sides_text) if destination else "；".join(sides_text)
        if part_set is not None and part_set.warning and not excluded:
            gaps.append(part_set.warning)
        rows.append(ReportRow(
            index=item.index, source_path=item.source_path, number=item.canonical_number or "",
            status=HELD_TEXT if held is not None else "阻塞" if excluded else state_text[item.state],
            reason=reason,
            target_media_path=target, title=title, field_sources=sources,
            # rc7：影片旁边的图片也列在这一栏（前缀“图片”），预览时就能看到它们会被改成什么名字
            subtitles="; ".join([("图片 " if s.kind == "image" else "") + f"{Path(s.source_path).name} → {Path(s.target_path).name}"
                                 for s in subs if s.kind != TRICKPLAY_KIND]
                                + [f"缩略图文件夹 {Path(trickplay_root(group[0].source_path) or '').name} → {Path(root).name}（{len(group)} 个文件）"
                                   for root, group in _trickplay_folders(s for s in subs if s.kind == TRICKPLAY_KIND).items()]),
            warnings=",".join(w.value for w in item.warnings), retryable="",
            status_code=("HELD" if held is not None else "BLOCKED" if excluded else state_code[item.state]),
            gaps="；".join(gaps), destination=destination))
        rows.extend(_side_rows(item.index, round_.sides.get(item.index), number_text, item.source_path, will_run=will_run))
    return rows


def _result_code(item, companions, too_long: bool) -> tuple[str, list[str]]:
    """rc3 B04：一个条目的业务状态码与缺口。不以“视频已移动”作为整个条目成功的依据。"""
    if too_long:
        return "BLOCKED", []
    disposition = item.disposition
    if disposition is ExecutionDisposition.EXECUTED:
        status = item.execution_status
        gaps, download_failed = _image_gaps(item)
        media = getattr(item, "final_media_path", None)
        if media and "来源未提供 poster" in gaps and os.path.isfile(os.path.join(os.path.dirname(media), "poster.jpg")):
            # rc6：来源没有 poster，但封面已由缩略图复制出来了——不要再说封面缺失（独立评审 R6-07）
            gaps = ["poster 由缩略图复制" if g == "来源未提供 poster" else g for g in gaps]
        bad = [c for c in companions if c.status is not CompanionStatus.MOVED]
        bad_parts = [c for c in bad if c.plan.kind == "part"]
        if bad_parts:   # rc5：多分段作品中未入库的分段（源文件保留在原处）
            gaps.extend(f"分段 {Path(c.plan.target_path).name} 未入库（{c.detail or COMPANION_TEXT[c.status]}）"
                        for c in bad_parts)
        bad_images = [c for c in bad if c.plan.kind == "image"]
        bad_tricks = [c for c in bad if c.plan.kind == TRICKPLAY_KIND]
        bad_subs = [c for c in bad if c.plan.kind not in ("part", "image", TRICKPLAY_KIND)]
        if bad_subs:
            gaps.append(f"{len(bad_subs)} 个字幕未完成")
        if bad_tricks:      # rc10：缩略图文件夹里的文件没有移动完（源文件保留在原处）
            gaps.append(f"缩略图文件夹有 {len(bad_tricks)} 个文件未移动"
                        f"（{bad_tricks[0].detail or COMPANION_TEXT[bad_tricks[0].status]}）")
        if bad_images:      # rc7：影片旁边的图片没有移动（源文件保留在原处）
            gaps.append(f"{len(bad_images)} 张图片未移动（{bad_images[0].detail or COMPANION_TEXT[bad_images[0].status]}）")
        if status is ExecutionStatus.SUCCESS:
            return ("PARTIAL" if bad or download_failed else "SUCCESS"), gaps
        if status is ExecutionStatus.PARTIAL:
            gaps.insert(0, "影片已入库，附属文件未完成" if film_in_library(item) else "影片未入库（源文件仍在），目标目录已部分生成")
            return "PARTIAL", gaps
        return "FAILED", gaps
    if disposition is ExecutionDisposition.NOT_READY:
        issue = item.issue
        if issue is not None and issue.reason in _BLOCKING_REASONS:
            return "BLOCKED", []
        return "FAILED", []
    return {ExecutionDisposition.NOT_SELECTED: "NOT_STARTED", ExecutionDisposition.CANCELLED: "CANCELLED",
            ExecutionDisposition.REJECTED: "FAILED", ExecutionDisposition.ABORTED: "FAILED"}[disposition], []


def _result_status(item, companions) -> str:
    disposition = item.disposition
    if disposition is ExecutionDisposition.EXECUTED:
        status = item.execution_status
        bad = [c for c in companions if c.status is not CompanionStatus.MOVED]
        if status is ExecutionStatus.SUCCESS:
            if any(c.plan.kind == "part" for c in bad):
                return "部分成功（多分段作品未全部入库，未入库的分段保留在原处，可重试）"
            if bad and all(c.plan.kind == "image" for c in bad):
                return "部分成功（图片未移动，源图片保留在原处，可重试）"
            if bad and all(c.plan.kind in ("image", TRICKPLAY_KIND) for c in bad):
                return "部分成功（图片 / 缩略图文件未移动完，源文件保留在原处，可重试）"
            return "部分成功（字幕未完成，可重试字幕）" if bad else "成功"
        if status is ExecutionStatus.PARTIAL:
            # G2-04：区分“影片已入库、附属文件未完成”与“影片尚未入库（源仍在，可续传）”
            if film_in_library(item):
                return "部分成功（影片已入库，附属文件未完成，可续传；字幕在续传完成后移动）"
            return "未完成（影片未入库，源文件仍在，可续传）"
        return "失败"
    return {ExecutionDisposition.NOT_READY: "未就绪", ExecutionDisposition.NOT_SELECTED: "未选择",
            ExecutionDisposition.CANCELLED: "已取消", ExecutionDisposition.REJECTED: "失败",
            ExecutionDisposition.ABORTED: "失败"}[disposition]


def _source_aware(text: str, item) -> str:
    """G2-10：“源文件保留”只在源文件确实仍在时才这样说。"""
    if "源文件保留" in text and not os.path.exists(item.source_path):
        return text.replace("源文件保留", "源文件已不在原处，请核对目标位置")
    return text


def _companion_text(outcome) -> str:
    image = outcome.plan.kind == "image"
    trick = outcome.plan.kind == TRICKPLAY_KIND
    if outcome.status is CompanionStatus.FAILED and not os.path.exists(outcome.plan.source_path):
        return ("移动后校验未通过，源已不在原处，请核对目标图片" if image
                else "移动后校验未通过，源已不在原处，请核对目标缩略图文件" if trick
                else "移动后校验未通过，源已不在原处，请核对目标字幕")
    text = COMPANION_TEXT[outcome.status]
    return text.replace("字幕", "图片") if image else text.replace("字幕", "缩略图文件") if trick else text


def _trickplay_result_texts(outcomes) -> list[str]:
    """rc10：每个 ``.trickplay`` 文件夹一句话：全部移动 / 其中几个没有移动。"""
    texts = []
    for root, group in _trickplay_folders_of(outcomes).items():
        moved = sum(1 for c in group if c.status is CompanionStatus.MOVED)
        source = Path(trickplay_root(group[0].plan.source_path) or "").name
        texts.append(f"缩略图文件夹 {source} → {Path(root).name}：已移动 {moved} / {len(group)} 个文件"
                     + ("" if moved == len(group) else f"（{_companion_text(next(c for c in group if c.status is not CompanionStatus.MOVED))}）"))
    return texts


def _trickplay_folders_of(outcomes) -> dict[str, list]:
    folders: dict[str, list] = {}
    for outcome in outcomes:
        root = trickplay_root(outcome.plan.target_path)
        if root is not None:
            folders.setdefault(root, []).append(outcome)
    return folders


def result_rows(run: RunResult) -> list[ReportRow]:
    by_item: dict[int, list] = {}
    for outcome in run.companion_outcomes:
        by_item.setdefault(outcome.plan.item_index, []).append(outcome)
    rows = []
    for item in run.result.items:
        title, sources = _field_sources(item.metadata)
        companions = by_item.get(item.index, [])
        kind = item.retry_kind.value
        excluded = _excluded_reason(item.index, run)
        code, gaps = _result_code(item, companions, bool(excluded))
        gaps = gaps + [_note_text(note) for note in run.companion_notes.get(item.index, [])]   # R3-08
        status = "阻塞" if excluded else _result_status(item, companions)
        if code == "PARTIAL" and status == "成功":   # 例：影片与字幕都完成但来源提供的图片下载失败
            status = "部分成功（来源提供的图片未取得，原因见“缺口”；可用“批量重刮 · 仅补图片”补齐）"
        target = item.final_media_path or ""
        parts = [c for c in companions if c.plan.kind == "part"]
        if item.index in run.multipart_targets and item.disposition is ExecutionDisposition.EXECUTED:
            # rc5：改名后的 -cd1（改名失败时如实显示 P4 发布的位置）
            published, final = run.multipart_targets[item.index]
            # R5-04：按磁盘实际情况统计（P4 失败时第 1 段不在媒体库，目标栏不显示不存在的路径）
            first_in_library = os.path.lexists(final) or os.path.lexists(published)
            target = final if os.path.lexists(final) else published if os.path.lexists(published) else ""
            moved = sum(1 for c in parts if c.status is CompanionStatus.MOVED)
            gaps.insert(0, f"多分段作品：{moved + (1 if first_in_library else 0)} / {len(parts) + 1} 段已入库"
                           + ("" if moved + first_in_library == len(parts) + 1 else "（未入库的分段保留在原处）"))
        elif item.index in run.part_sets:
            gaps.insert(0, _set_not_processed(run.part_sets[item.index]))
        retry_text = _retry_text(run, item.canonical_number)          # rc12 F10
        if retry_text:
            gaps.append(retry_text)
        part_set = run.part_sets.get(item.index)
        if part_set is not None and part_set.warning and not excluded:
            # rc12（TC-15 实测发现）：预览里的“疑似版本 / 被包含 / 疑似以前整理成假分段”提醒，结果里也要保留（需人工确认的依据）
            gaps.append(part_set.warning)
        number_text = item.canonical_number or ""
        moved_from = {os.path.normcase(r.original): r for r in run.archive_records if r.status == "moved"}
        moved_any = {**{os.path.normcase(r.original): r for r in run.archive_records}, **moved_from}
        if item.index in run.held:
            status, code = HELD_TEXT, "HELD"         # rc13：待确认的条目单独统计（不算阻塞）
            record = moved_from.get(os.path.normcase(item.source_path))
            destination = (f"已移入 {_archive_label(run.held[item.index][0], number_text)}" if record is not None
                           else "留在原处（未整理）")
        elif item.disposition is ExecutionDisposition.EXECUTED and target:
            destination = f"媒体库：{Path(target).parent.name}"
        else:
            destination = "留在原处（未整理）"
        side_done = (item.disposition is ExecutionDisposition.EXECUTED and item.execution_status is ExecutionStatus.SUCCESS) \
            or item.index in run.held
        side_text = _side_destinations(run.sides.get(item.index), number_text, done=side_done, records=moved_any)
        if side_text:
            destination = "；".join([destination] + side_text)
        rows.append(ReportRow(
            index=item.index, source_path=item.source_path, number=item.canonical_number or "",
            status=status,
            reason=excluded or run.multipart_notes.get(item.index) or _source_aware(_reason(item.issue), item),
            target_media_path=target, title=title, field_sources=sources,
            subtitles="; ".join([("图片 " if c.plan.kind == "image" else "") + f"{Path(c.plan.source_path).name}: {_companion_text(c)}"
                                 for c in companions if c.plan.kind not in ("part", TRICKPLAY_KIND)]
                                + _trickplay_result_texts([c for c in companions if c.plan.kind == TRICKPLAY_KIND])),
            warnings=",".join(w.value for w in item.warnings),
            retryable="" if kind == "none" else kind, status_code=code, gaps="；".join(gaps), destination=destination))
        rows.extend(_side_rows(item.index, run.sides.get(item.index), number_text, item.source_path,
                               done=side_done, records=moved_any))
    return rows


def status_counts(rows: list[ReportRow]) -> dict[str, int]:
    counts = Counter(row.status_code for row in rows)
    result = {code: counts.get(code, 0) for code in STATUS_CODES}
    if "READY" in counts:          # R3-07：预览报告统计可整理条目
        result["READY"] = counts["READY"]
    if "HELD" in counts:           # rc13：整组待确认的作品（每组一行；同组其余文件是 HOLD 行，不重复计数）
        result["HELD"] = counts["HELD"]
    return result


def status_summary_text(rows: list[ReportRow]) -> str:
    counts = status_counts(rows)
    codes = STATUS_CODES + (("HELD",) if counts.get("HELD") else ())
    return "；".join(f"{STATUS_CODE_TEXT[c]} {counts.get(c, 0)}" for c in codes)


_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value) -> object:
    """rc3 E04：以 = + - @ 制表符 / 回车开头的文本单元格前加单引号，Excel 不会把来自外部的字段当作公式执行。"""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIX):
        return "'" + value
    return value


def _unique_stem(directory: Path, label: str) -> str:
    """rc3 E04：同秒多次导出不覆盖旧报告（文件名加序号；JSON 以独占方式创建）。"""
    base = f"{label}-{time.strftime('%Y%m%d-%H%M%S')}"
    for attempt in range(1000):
        stem = base if attempt == 0 else f"{base}-{attempt + 1}"
        if not (directory / f"{stem}.json").exists() and not (directory / f"{stem}.csv").exists():
            return stem
    return f"{base}-{secrets.token_hex(4)}"


def export_report(rows: list[ReportRow], directory: Path, *, label: str, summary: dict | None = None) -> tuple[Path, Path]:
    """写出 ``<label>-<时间>[-序号].json`` 与同名 ``.csv``（UTF-8 BOM，Excel 可直接打开）。从不覆盖已有报告。
    摘要中总是带 ``status_counts``（与界面 / 命令行显示的统计同源）。"""
    directory.mkdir(parents=True, exist_ok=True)
    full_summary = dict(summary or {})
    full_summary.setdefault("status_counts", status_counts(rows))
    for _attempt in range(5):
        stem = _unique_stem(directory, label)
        json_path = directory / f"{stem}.json"
        csv_path = directory / f"{stem}.csv"
        try:
            with open(json_path, "x", encoding="utf-8") as handle:
                json.dump({"summary": full_summary, "items": [asdict(r) for r in rows]}, handle,
                          ensure_ascii=False, indent=1)
        except FileExistsError:
            continue
        with open(csv_path, "x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            headers = ["序号", "源文件", "番号", "状态码", "状态", "原因", "资料缺口", "去向", "目标媒体", "标题", "字段来源", "字幕",
                       "警告", "可重试"]
            writer.writerow(headers)
            for r in rows:
                writer.writerow([csv_safe(v) for v in (r.index, r.source_path, r.number, r.status_code, r.status,
                                                       r.reason, r.gaps, r.destination, r.target_media_path, r.title, r.field_sources,
                                                       r.subtitles, r.warnings, r.retryable)])
        return json_path, csv_path
    raise FileExistsError("无法为报告取得未被占用的文件名")
