"""完整业务闭环（Owner 合同 C1 / D1）：扫描 → 预览 → 确认 → 执行 → 关联文件 → 核验 → 失败重试 → 报告。

全部调度、并发、规划、NFO、图片、预检、执行与重试都由 CLOSED 的 P4 ``BatchOrchestrator`` 完成（``preview`` /
``execute`` / ``preview_retry`` / ``merge_retry``）；本模块只负责组装、关联文件、执行日志与把结果交给界面。
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path

from fc2_organizer.discovery import DiscoveryPolicy, DiscoveryResult, discover_media
from fc2_organizer.images.transport import HttpxImageClient  # 文档化的生产入口（images/__init__.py 第 21 行）
from fc2_organizer.orchestration import (
    BatchExecutionResult,
    BatchOrchestrator,
    BatchPreview,
    CancellationToken,
    ExecutionDisposition,
    OrchestrationConfig,
    PreviewState,
    merge_retry,
)
from fc2_metadata_core.batch import BatchConfig
from fc2_organizer.execution import ExecutionStatus

from fc2_organizer_app.companions import (
    CompanionOutcome,
    CompanionPlan,
    CompanionStatus,
    find_companions,
    move_companion,
    plan_companions,
)
from fc2_organizer_app.engines import EngineBundle, build_engine
from fc2_organizer_app.journal import RunJournal
from fc2_organizer_app.settings import AppSettings, app_home

__all__ = ["WorkflowError", "PreviewRound", "RunResult", "OrganizerSession"]


class WorkflowError(RuntimeError):
    """用户可读的流程错误（中文、固定文本）。"""


WINDOWS_MAX_PATH = 260
EXTRAFANART_NAME_ALLOWANCE = 16  # "fanart9999.jpg" 一类文件名的长度余量
P4_TEMP_NAME_LENGTH = len(".fc2tmp-" + "0" * 32 + ".part")  # P4 执行器在目标目录内建立的临时文件名（45 字符）


def long_paths_enabled() -> bool:
    """Windows 是否启用了长路径（``LongPathsEnabled = 1``；CPython 本身声明 longPathAware）。非 Windows 视为启用。"""
    if os.name != "nt":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            return winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


@dataclass
class PreviewRound:
    preview: BatchPreview
    companions: dict[int, list[CompanionPlan]] = field(default_factory=dict)
    ambiguous_companions: list[str] = field(default_factory=list)
    refused_companions: list[str] = field(default_factory=list)
    discovery: DiscoveryResult | None = None
    path_too_long: dict[int, int] = field(default_factory=dict)  # 原始下标 → 最长计划路径长度（EL-011）


@dataclass
class RunResult:
    result: BatchExecutionResult
    companion_outcomes: list[CompanionOutcome] = field(default_factory=list)
    journal_path: str | None = None
    path_too_long: dict[int, int] = field(default_factory=dict)


class OrganizerSession:
    """一个会话 = 一个元数据引擎 + 一个图片客户端 + 一个 P4 ``BatchOrchestrator``（同一 library_root）。

    用法::

        async with OrganizerSession(settings, library_root) as session:
            discovery = session.scan(source_dir)
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)          # 只执行 READY 条目（P4 规则）
            retry_round = await session.preview_retry(run)
    """

    def __init__(self, settings: AppSettings, library_root: str, *, home: Path | None = None,
                 engine_bundle: EngineBundle | None = None, image_client=None) -> None:
        self.settings = settings.validated()
        self.home = home or app_home()
        if type(library_root) is not str or not library_root:
            raise WorkflowError("请先选择目标媒体库目录")
        self.library_root = library_root
        self._bundle = engine_bundle
        self._image_client = image_client
        self._owns_image_client = image_client is None
        self._orchestrator: BatchOrchestrator | None = None

    # ---- lifecycle
    async def __aenter__(self) -> "OrganizerSession":
        await self.open()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def open(self) -> None:
        if self._bundle is None:
            self._bundle = build_engine(self.settings, self.home)
        if self._image_client is None:
            self._image_client = HttpxImageClient()
        config = OrchestrationConfig(metadata=BatchConfig(max_in_flight_items=self.settings.max_in_flight_items))
        self._orchestrator = BatchOrchestrator(self._bundle.engine, self._image_client, self.library_root,
                                               config=config)

    async def aclose(self) -> None:
        try:
            if self._bundle is not None:
                await self._bundle.aclose()
        finally:
            if self._owns_image_client and self._image_client is not None:
                await self._image_client.aclose()

    @property
    def engine_progress(self) -> tuple[int, int]:
        return (self._bundle.engine.started, self._bundle.engine.finished) if self._bundle else (0, 0)

    @property
    def mode(self) -> str:
        return self._bundle.mode if self._bundle else self.settings.metadata_mode

    def audit_snapshot(self):
        return self._bundle.audit() if self._bundle is not None and self._bundle.audit is not None else None

    # ---- steps
    @staticmethod
    def scan(source_dir: str, policy: DiscoveryPolicy | None = None) -> DiscoveryResult:
        return discover_media(source_dir, policy)

    async def preview(self, items, *, discovery: DiscoveryResult | None = None) -> PreviewRound:
        if self._bundle is not None and self._bundle.preflight is not None:
            await self._bundle.preflight()
        preview = await self._orchestrator.preview(tuple(items))
        return self._attach_companions(preview, discovery)

    async def preview_retry(self, run: RunResult, scope=None) -> PreviewRound:
        if self._bundle is not None and self._bundle.preflight is not None:
            await self._bundle.preflight()
        preview = await self._orchestrator.preview_retry(run.result, scope=scope)
        return self._attach_companions(preview, None)

    def _attach_companions(self, preview: BatchPreview, discovery: DiscoveryResult | None) -> PreviewRound:
        all_sources = [item.media_item.source_path for item in preview.items]
        found, ambiguous = find_companions(all_sources)
        companions: dict[int, list[CompanionPlan]] = {}
        refused: list[str] = []
        too_long: dict[int, int] = {}
        check_length = not long_paths_enabled()
        for item in preview.items:
            if item.state is not PreviewState.READY or item.final_media_path is None:
                continue
            plans, rejected = plan_companions(item.index, item.final_media_path, found.get(item.source_path, []))
            if plans:
                companions[item.index] = plans
            refused.extend(rejected)
            if check_length:
                lengths = [len(p) for p in (item.final_media_path, item.nfo_target, item.poster_target,
                                            item.fanart_target, item.thumb_target) if p]
                # 执行器先在目录内写临时文件再发布：临时文件路径往往比最终文件名更长
                lengths.append(len(item.target_directory) + 1 + P4_TEMP_NAME_LENGTH)
                if item.extrafanart_directory:
                    lengths.append(len(item.extrafanart_directory) + 1 + max(EXTRAFANART_NAME_ALLOWANCE,
                                                                             P4_TEMP_NAME_LENGTH))
                lengths.extend(len(plan.target_path) for plan in plans)
                if max(lengths) >= WINDOWS_MAX_PATH:
                    too_long[item.index] = max(lengths)
        return PreviewRound(preview, companions, ambiguous, refused, discovery, too_long)

    async def execute(self, round_: PreviewRound, *, selection=None, cancel: CancellationToken | None = None) -> RunResult:
        """执行（P4 同步执行器放在工作线程里）。调用方必须已经向用户展示预览并取得确认。"""
        preview = round_.preview
        if round_.path_too_long:
            # EL-011：目标路径超过 Windows 限制的条目不交给执行器（否则 P4 会以不准确的原因失败），在报告中给出明确原因
            allowed = set(selection) if selection is not None else {i.index for i in preview.items if i.executable}
            selection = tuple(sorted(allowed - set(round_.path_too_long)))
            if not selection:
                raise WorkflowError("所有可整理条目的目标路径都超过 Windows 260 字符限制：请缩短目标媒体库路径，"
                                    "或在 Windows 中启用长路径支持后重试")
        entries = []
        for item in preview.items:
            if not item.executable or (selection is not None and item.index not in selection):
                continue
            entries.append({
                "index": item.index, "source_path": item.source_path, "source_size": item.source_size,
                "target_directory": item.target_directory, "target_media_path": item.final_media_path,
                "companions": [{"source": c.source_path, "target": c.target_path}
                               for c in round_.companions.get(item.index, [])],
            })
        journal = RunJournal(self.home, entries, library_root=self.library_root,
                             label=f"generation-{preview.generation}")
        result = await asyncio.to_thread(self._orchestrator.execute, preview, selection=selection, cancel=cancel)
        outcomes = await asyncio.to_thread(self._move_companions, result, round_)
        run = RunResult(result, outcomes, str(journal.path), dict(round_.path_too_long))
        journal.finish(_summary_dict(run))
        return run

    @staticmethod
    def _move_companions(result: BatchExecutionResult, round_: PreviewRound) -> list[CompanionOutcome]:
        outcomes: list[CompanionOutcome] = []
        for item in result.items:
            plans = round_.companions.get(item.index, [])
            if not plans:
                continue
            done = item.disposition is ExecutionDisposition.EXECUTED and item.execution_status is ExecutionStatus.SUCCESS
            for plan in plans:
                outcomes.append(move_companion(plan) if done
                                else CompanionOutcome(plan, CompanionStatus.SKIPPED_FILM_NOT_DONE, "影片未成功整理，字幕保留原处"))
        return outcomes

    def retry_companions(self, run: RunResult) -> list[CompanionOutcome]:
        """只重试失败 / 冲突 / 变化的关联文件（影片已成功）。重新取身份，因此只会搬运当前仍存在的源文件。"""
        retried: list[CompanionOutcome] = []
        for outcome in run.companion_outcomes:
            if outcome.status not in (CompanionStatus.FAILED, CompanionStatus.CONFLICT, CompanionStatus.SKIPPED_CHANGED):
                retried.append(outcome)
                continue
            fresh, _rejected = plan_companions(outcome.plan.item_index, outcome.plan.target_media_path,
                                               [(outcome.plan.source_path, outcome.plan.suffix)])
            retried.append(move_companion(fresh[0]) if fresh else outcome)
        run.companion_outcomes = retried
        return retried

    def merge(self, previous: RunResult, retry: RunResult) -> RunResult:
        merged = merge_retry(previous.result, retry.result)
        return RunResult(merged, previous.companion_outcomes + retry.companion_outcomes, retry.journal_path,
                         {**previous.path_too_long, **retry.path_too_long})


def _summary_dict(run: RunResult) -> dict:
    summary = run.result.summary
    counts = {name: getattr(summary, name) for name in (
        "total", "ready", "blocked", "unprepared", "executed", "success", "partial", "failed", "not_selected",
        "cancelled", "rejected", "aborted", "retryable", "deferred", "non_retryable")}
    counts["outcome"] = run.result.outcome.value
    counts["companions"] = {status.value: sum(1 for o in run.companion_outcomes if o.status is status)
                            for status in CompanionStatus}
    return counts
