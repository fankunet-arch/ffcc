"""预览与结果的用户报告：逐条状态、失败原因、目标路径、标题、字段来源（F06）、字幕结果；导出 JSON / CSV。

报告只含本地路径、番号、标题与结构化状态；不含凭据、响应体或来源站点的原始文本。
"""

from __future__ import annotations

import csv
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from fc2_organizer.execution import ExecutionStatus
from fc2_organizer.orchestration import ExecutionDisposition, IssueReason, PreviewState

from fc2_organizer_app.companions import CompanionStatus
from fc2_organizer_app.workflow import PreviewRound, RunResult, film_in_library

__all__ = ["ReportRow", "preview_rows", "result_rows", "export_report", "REASON_TEXT", "COMPANION_TEXT"]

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


PATH_TOO_LONG_TEXT = "目标路径过长（{n} 字符，超过 Windows 260 字符限制）：请缩短目标媒体库路径或启用 Windows 长路径支持；本条不会被整理"


def preview_rows(round_: PreviewRound) -> list[ReportRow]:
    rows = []
    state_text = {PreviewState.READY: "可整理", PreviewState.BLOCKED: "阻塞", PreviewState.UNPREPARED: "未就绪"}
    for item in round_.preview.items:
        title, sources = _field_sources(item.metadata)
        subs = round_.companions.get(item.index, [])
        too_long = round_.path_too_long.get(item.index)
        rows.append(ReportRow(
            index=item.index, source_path=item.source_path, number=item.canonical_number or "",
            status="阻塞" if too_long else state_text[item.state],
            reason=PATH_TOO_LONG_TEXT.format(n=too_long) if too_long else _reason(item.issue),
            target_media_path=item.final_media_path or "", title=title, field_sources=sources,
            subtitles="; ".join(f"{Path(s.source_path).name} → {Path(s.target_path).name}" for s in subs),
            warnings=",".join(w.value for w in item.warnings), retryable=""))
    return rows


def _result_status(item, companions) -> str:
    disposition = item.disposition
    if disposition is ExecutionDisposition.EXECUTED:
        status = item.execution_status
        bad = [c for c in companions if c.status is not CompanionStatus.MOVED]
        if status is ExecutionStatus.SUCCESS:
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
    if outcome.status is CompanionStatus.FAILED and not os.path.exists(outcome.plan.source_path):
        return "移动后校验未通过，源已不在原处，请核对目标字幕"
    return COMPANION_TEXT[outcome.status]


def result_rows(run: RunResult) -> list[ReportRow]:
    by_item: dict[int, list] = {}
    for outcome in run.companion_outcomes:
        by_item.setdefault(outcome.plan.item_index, []).append(outcome)
    rows = []
    for item in run.result.items:
        title, sources = _field_sources(item.metadata)
        companions = by_item.get(item.index, [])
        kind = item.retry_kind.value
        too_long = run.path_too_long.get(item.index)
        rows.append(ReportRow(
            index=item.index, source_path=item.source_path, number=item.canonical_number or "",
            status=_result_status(item, companions),
            reason=PATH_TOO_LONG_TEXT.format(n=too_long) if too_long else _source_aware(_reason(item.issue), item),
            target_media_path=item.final_media_path or "", title=title, field_sources=sources,
            subtitles="; ".join(f"{Path(c.plan.source_path).name}: {_companion_text(c)}" for c in companions),
            warnings=",".join(w.value for w in item.warnings),
            retryable="" if kind == "none" else kind))
    return rows


def export_report(rows: list[ReportRow], directory: Path, *, label: str, summary: dict | None = None) -> tuple[Path, Path]:
    """写出 ``<label>-<时间>.json`` 与同名 ``.csv``（UTF-8 BOM，Excel 可直接打开）。"""
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{label}-{time.strftime('%Y%m%d-%H%M%S')}"
    json_path = directory / f"{stem}.json"
    csv_path = directory / f"{stem}.csv"
    json_path.write_text(json.dumps({"summary": summary or {}, "items": [asdict(r) for r in rows]},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        headers = ["序号", "源文件", "番号", "状态", "原因", "目标媒体", "标题", "字段来源", "字幕", "警告", "可重试"]
        writer.writerow(headers)
        for r in rows:
            writer.writerow([r.index, r.source_path, r.number, r.status, r.reason, r.target_media_path, r.title,
                             r.field_sources, r.subtitles, r.warnings, r.retryable])
    return json_path, csv_path
