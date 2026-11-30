"""门面结果模型（原合同 §20.4）：多轮预览、最新视图、可重试集合与确定性汇总。

READY / 冲突结论只对其所属一轮的输入集合有效（§13.4）：``ready_round_local`` 不是全局可执行 READY；
``cross_round_verified == (rounds == 1)``。
"""

import dataclasses

from fc2_organizer.discovery import DiscoveredMediaItem, DiscoveryIssue
from fc2_organizer.orchestration import BatchPreview, IssueReason, OrchestrationStage, PreviewState

from fc2_amane_batch.errors import AmaneBatchContractError

__all__ = ["AmaneBatchRound", "AmaneBatchPreview", "AmaneBatchSummary", "AmaneRoundCounts", "RETRYABLE_REASONS"]

RETRYABLE_REASONS = (IssueReason.METADATA_UNAVAILABLE, IssueReason.METADATA_ENGINE_FAILURE)


@dataclasses.dataclass(frozen=True, slots=True)
class AmaneRoundCounts:
    generation: int
    total: int
    ready: int
    blocked: int
    unprepared: int


@dataclasses.dataclass(frozen=True, slots=True)
class AmaneBatchSummary:
    total: int
    ready_round_local: int
    blocked: int
    unprepared: int
    warned: int
    retried: int
    rounds: int
    cross_round_verified: bool
    per_round: "tuple[AmaneRoundCounts, ...]"
    stage_counts: "tuple[tuple[OrchestrationStage, int], ...]"
    metadata_failures: "tuple[tuple[IssueReason, int], ...]"
    retryable: int


@dataclasses.dataclass(frozen=True, slots=True)
class AmaneBatchRound:
    generation: int
    origin_indices: "tuple[int, ...]"
    preview: BatchPreview


def _retryable(view):
    out = []
    for index, (_generation, item) in enumerate(view):
        issue = item.issue
        if (item.state is PreviewState.UNPREPARED and issue is not None and issue.stage is OrchestrationStage.METADATA
                and issue.reason in RETRYABLE_REASONS):
            out.append(index)
    return tuple(out)


def _views(items, rounds):
    """逐轮构建最新视图；返回每轮之后的视图列表（用于校验每轮只重试上一视图的可重试条目）。"""
    views = []
    current = [None] * len(items)
    for round_ in rounds:
        for position, origin in enumerate(round_.origin_indices):
            current[origin] = (round_.generation, round_.preview.items[position])
        views.append(tuple(current))
    return views


@dataclasses.dataclass(frozen=True, slots=True)
class AmaneBatchPreview:
    items: "tuple[DiscoveredMediaItem, ...]"
    discovery_issues: "tuple[DiscoveryIssue, ...]"
    rounds: "tuple[AmaneBatchRound, ...]"

    def __post_init__(self):
        if not _valid(self):
            raise AmaneBatchContractError("inconsistent AmaneBatchPreview")

    def latest(self, index):
        try:
            return self._latest(index)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    @property
    def retryable_indices(self):
        try:
            return self._retryable_indices()
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    @property
    def summary(self):
        try:
            return self._summary()
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    def _latest(self, index):
        return _views(self.items, self.rounds)[-1][index]

    def _retryable_indices(self):
        return _retryable(_views(self.items, self.rounds)[-1])

    def _summary(self):
        return _summary(self)


def _valid(preview):
    if type(preview.items) is not tuple or type(preview.discovery_issues) is not tuple or type(preview.rounds) is not tuple:
        return False
    if not preview.rounds or any(type(round_) is not AmaneBatchRound for round_ in preview.rounds):
        return False   # G1-07：先确认类型再读属性，保证本谓词对任意输入都是全函数
    if preview.rounds[0].origin_indices != tuple(range(len(preview.items))):
        return False
    previous_view = None
    current = [None] * len(preview.items)
    for k, round_ in enumerate(preview.rounds):
        if type(round_) is not AmaneBatchRound or round_.generation != k or type(round_.preview) is not BatchPreview:
            return False
        origins = round_.origin_indices
        if type(origins) is not tuple or len(origins) != len(round_.preview.items):
            return False
        if any(b <= a for a, b in zip(origins, origins[1:])):
            return False
        if k > 0 and not set(origins) <= set(_retryable(previous_view)):
            return False
        for position, origin in enumerate(origins):
            if not 0 <= origin < len(preview.items):
                return False
            if round_.preview.items[position].media_item is not preview.items[origin]:
                return False
            current[origin] = (round_.generation, round_.preview.items[position])
        previous_view = tuple(current)
    return True


def _summary(preview):
    view = _views(preview.items, preview.rounds)[-1]
    ready = blocked = unprepared = warned = 0
    stages = {}
    reasons = {}
    for _generation, item in view:
        if item.state is PreviewState.READY:
            ready += 1
        elif item.state is PreviewState.BLOCKED:
            blocked += 1
        else:
            unprepared += 1
        if item.warnings:
            warned += 1
        if item.state is not PreviewState.READY and item.issue is not None:
            stages[item.issue.stage] = stages.get(item.issue.stage, 0) + 1
            if item.issue.stage is OrchestrationStage.METADATA:
                reasons[item.issue.reason] = reasons.get(item.issue.reason, 0) + 1
    retried = set()
    for round_ in preview.rounds[1:]:
        retried.update(round_.origin_indices)
    per_round = []
    for round_ in preview.rounds:
        s = round_.preview.summary
        per_round.append(AmaneRoundCounts(round_.generation, s.total, s.ready, s.blocked, s.unprepared))
    return AmaneBatchSummary(
        total=len(view), ready_round_local=ready, blocked=blocked, unprepared=unprepared, warned=warned,
        retried=len(retried), rounds=len(preview.rounds), cross_round_verified=len(preview.rounds) == 1,
        per_round=tuple(per_round),
        stage_counts=tuple((stage, stages[stage]) for stage in OrchestrationStage if stage in stages),
        metadata_failures=tuple((reason, reasons[reason]) for reason in IssueReason if reason in reasons),
        retryable=len(_retryable(view)))
