"""每个 aggregate 一个宿主任务生命周期（原合同 §9、§10.2、§10.3；私有）。

全部清理在 aggregate 自己的 task 内联执行；包内不创建任何 task。每条终态记录在抛出 / 返回之前同步写入（无 I/O）；
致命 ``BaseException`` 不写记录（R6.1 §6）。记录组合由原合同 ``record_is_legal``（逐字）在构造时校验。
"""

import asyncio

from fc2_amane_batch import _mapping
from fc2_amane_batch.audit import (
    AggregateTerminal,
    CancelOutcome,
    CleanupTrigger,
    HostFailureKind,
    SubmissionState,
    TimestampRelation,
)
from fc2_amane_batch.errors import AmaneHostCallError

_NONTERMINAL = ("queued", "running")


class _Attempt:
    """一次 aggregate 的可变状态（只在其所属 aggregate 的 task 内被改动）。"""

    __slots__ = ("seq", "attempt_id", "begin_event", "number", "started", "submission", "host_task_id",
                 "task_known_event", "cancel_event", "cancel_post_attempted", "cancel_request_confirmed",
                 "nonterminal_observed", "terminal_status", "metadata_id", "polls", "requests", "dropped_url_count",
                 "display_title_diverged", "timestamp_relation", "done")

    def __init__(self, seq, attempt_id, begin_event, number, started):
        self.seq = seq
        self.attempt_id = attempt_id
        self.begin_event = begin_event
        self.number = number
        self.started = started
        self.submission = SubmissionState.SUBMISSION_NOT_ATTEMPTED
        self.host_task_id = None
        self.task_known_event = None
        self.cancel_event = None
        self.cancel_post_attempted = False
        self.cancel_request_confirmed = False
        self.nonterminal_observed = False
        self.terminal_status = None
        self.metadata_id = None
        self.polls = 0
        self.requests = 0
        self.dropped_url_count = 0
        self.display_title_diverged = False
        self.timestamp_relation = TimestampRelation.INDETERMINATE
        self.done = False


def _elapsed_ms(st):
    return max(0.0, (asyncio.get_running_loop().time() - st.started) * 1000.0)


def finish(engine, st, trigger, cancel, terminal, outcome):
    """同步写入终态记录（一次）；返回该 aggregate 的 Core 结果（FAILED / SUCCESS 时）或 ``None``。"""
    if st.submission is SubmissionState.SUBMISSION_ATTEMPTED:
        st.submission = SubmissionState.CREATION_UNKNOWN
    if trigger is not CleanupTrigger.NONE and cancel not in (CancelOutcome.TERMINAL_DONE_OBSERVED,
                                                             CancelOutcome.TERMINAL_FAILED_OBSERVED):
        # G1-01：清理路径的 terminal_status 只表示“取消之后观察到的终态”（原谓词）；正常路径在 metadata 请求前写入的
        # "done" 不得带入取消 / 致命 / 放弃记录
        st.terminal_status = None
    elapsed = _elapsed_ms(st)
    engine._ledger.complete(dict(
        seq=st.seq, attempt_id=st.attempt_id, number=st.number, host_task_id=st.host_task_id, outcome=outcome,
        terminal_status=st.terminal_status, submission=st.submission, cleanup_trigger=trigger, cancel=cancel,
        terminal=terminal, cancel_post_attempted=st.cancel_post_attempted,
        cancel_request_confirmed=st.cancel_request_confirmed, nonterminal_observed=st.nonterminal_observed,
        begin_event=st.begin_event, task_known_event=st.task_known_event, cancel_event=st.cancel_event,
        polls=st.polls, requests=st.requests, dropped_url_count=st.dropped_url_count,
        display_title_diverged=st.display_title_diverged, timestamp_relation=st.timestamp_relation,
        metadata_id=st.metadata_id, elapsed_ms=elapsed))
    st.done = True
    if terminal is AggregateTerminal.FAILED:
        return _mapping.failed_result(st.number, outcome, elapsed)
    return None


async def _cancel_flow(engine, st):
    """原合同 §10.2 第 3 条：仅 ``S = CONFIRMED``。返回 ``CancelOutcome``（严格优先级）。"""
    client = engine._client
    config = engine._config
    loop = asyncio.get_running_loop()
    deadline_at = loop.time() + config.cancel_budget_seconds
    st.cancel_post_attempted = True
    st.cancel_event = engine._ledger.event()
    st.requests += 1
    answer = None
    try:
        answer = await client._cancel_task(
            st.host_task_id, st.attempt_id, max(0.05, min(config.request_timeout_seconds, deadline_at - loop.time())))
    except AmaneHostCallError:
        answer = None
    if answer is None:
        return CancelOutcome.UNCERTAIN_NO_RESPONSE
    st.cancel_request_confirmed = True
    if answer.missing >= 1:
        return CancelOutcome.UNCERTAIN_TASK_VANISHED
    while True:
        remaining = deadline_at - loop.time()
        if remaining <= 0:
            break
        st.requests += 1
        st.polls += 1
        observed = None
        vanished = False
        try:
            observed = await client._observe_task(
                st.host_task_id, st.attempt_id, max(0.05, min(config.request_timeout_seconds, remaining)))
        except AmaneHostCallError as error:
            vanished = error.kind is HostFailureKind.HOST_TASK_VANISHED
        if vanished:
            return CancelOutcome.UNCERTAIN_TASK_VANISHED
        if observed is not None:
            if observed.status in _NONTERMINAL:
                st.nonterminal_observed = True
            elif observed.status == "done":
                st.terminal_status = "done"
                return CancelOutcome.TERMINAL_DONE_OBSERVED
            else:
                st.terminal_status = "failed"
                return CancelOutcome.TERMINAL_FAILED_OBSERVED
        remaining = deadline_at - loop.time()
        if remaining <= 0:
            break
        await asyncio.sleep(min(config.poll_interval_seconds, remaining))
    if st.nonterminal_observed:
        return CancelOutcome.UNCERTAIN_NOT_TERMINAL
    return CancelOutcome.UNCERTAIN_OBSERVATION_FAILED


async def cleanup(engine, st):
    """返回 ``(CancelOutcome, interrupted)``。``interrupted`` = 清理期间再次收到取消（原合同 §10.2 第 4 条）。"""
    if st.submission is SubmissionState.SUBMISSION_ATTEMPTED:
        st.submission = SubmissionState.CREATION_UNKNOWN
    if st.submission is SubmissionState.SUBMISSION_NOT_ATTEMPTED:
        return CancelOutcome.NOTHING_TO_CANCEL, False
    if st.submission is SubmissionState.CREATION_UNKNOWN:
        return CancelOutcome.UNCERTAIN_SUBMISSION_UNRESOLVED, False
    interrupted = False
    outcome = None
    try:
        outcome = await _cancel_flow(engine, st)
    except asyncio.CancelledError:
        interrupted = True
    if interrupted:
        st.terminal_status = None
        return CancelOutcome.UNCERTAIN_CLEANUP_INTERRUPTED, True
    return outcome, False


async def _abandon(engine, st, trigger, outcome):
    """非取消触发的放弃（deadline / 观察失败 / echo 不符 / 提交未决）：内联清理后返回 FAILED；被二次取消打断则抛出取消。"""
    cancel, interrupted = await cleanup(engine, st)
    if interrupted:
        finish(engine, st, CleanupTrigger.CALLER_CANCEL, cancel, AggregateTerminal.CANCELLED, None)
        raise asyncio.CancelledError()
    return finish(engine, st, trigger, cancel, AggregateTerminal.FAILED, outcome)


def _done_failure(engine, st, kind):
    return finish(engine, st, CleanupTrigger.NONE, CancelOutcome.NOT_APPLICABLE, AggregateTerminal.FAILED, kind)


async def run(engine, st):
    """提交 → 观察 → 终态处理。返回 Core ``AggregationResult``。"""
    client = engine._client
    config = engine._config
    loop = asyncio.get_running_loop()
    deadline_at = st.started + config.aggregate_deadline_seconds

    # ---- 提交（每个 aggregate 至多一次 POST；永不重试）
    engine._ledger.attempted(st.seq)
    st.submission = SubmissionState.SUBMISSION_ATTEMPTED
    st.requests += 1
    created = None
    kind = None
    try:
        created = await client._submit_scrape(st.number, st.attempt_id, config.request_timeout_seconds)
    except AmaneHostCallError as error:
        kind = error.kind
    if created is None:
        st.submission = SubmissionState.CREATION_UNKNOWN
        return await _abandon(engine, st, CleanupTrigger.SUBMISSION_UNRESOLVED, kind)
    st.submission = SubmissionState.CREATION_CONFIRMED
    st.host_task_id = created.id
    st.task_known_event = engine._ledger.confirmed(st.seq)
    payload = created.payload
    if not (created.type == "scrape" and payload.get("number") == st.number and payload.get("content_type") == "fc2"):
        return await _abandon(engine, st, CleanupTrigger.ECHO_MISMATCH, HostFailureKind.HOST_SCHEMA_INVALID)

    # ---- 观察（有界；至少一次 GET）
    errors = 0
    first = True
    observed = None
    while True:
        remaining = deadline_at - loop.time()
        if remaining <= 0 and not first:
            return await _abandon(engine, st, CleanupTrigger.DEADLINE, HostFailureKind.HOST_DEADLINE)
        first = False
        st.requests += 1
        st.polls += 1
        observed = None
        kind = None
        try:
            observed = await client._observe_task(
                st.host_task_id, st.attempt_id, max(0.05, min(config.request_timeout_seconds, max(remaining, 0.05))))
        except AmaneHostCallError as error:
            kind = error.kind
        if observed is None:
            if kind is HostFailureKind.HOST_TASK_VANISHED:
                return finish(engine, st, CleanupTrigger.OBSERVATION_FAILURE, CancelOutcome.UNCERTAIN_TASK_VANISHED,
                              AggregateTerminal.FAILED, HostFailureKind.HOST_TASK_VANISHED)
            if kind is HostFailureKind.HOST_AUTH_REJECTED:
                return await _abandon(engine, st, CleanupTrigger.OBSERVATION_FAILURE, kind)
            errors += 1
            if errors >= config.max_consecutive_poll_errors:
                return await _abandon(engine, st, CleanupTrigger.OBSERVATION_FAILURE, kind)
        else:
            errors = 0
            if observed.status in ("done", "failed"):
                break
        remaining = deadline_at - loop.time()
        if remaining > 0:
            await asyncio.sleep(min(config.poll_interval_seconds, remaining))

    # ---- 终态
    if observed.status == "failed":
        st.terminal_status = "failed"
        return _done_failure(engine, st, HostFailureKind.HOST_TASK_FAILED)
    st.terminal_status = "done"
    task_view = {"status": observed.status, "result": observed.result}
    verdict = _mapping.done_result_precheck(task_view)
    if verdict[0] != "OK":
        return _done_failure(engine, st, _mapping.kind_by_name(verdict[1]))
    st.metadata_id = verdict[1]
    st.requests += 1
    metadata = None
    kind = None
    try:
        metadata = await client._fetch_metadata(st.metadata_id, st.attempt_id, config.request_timeout_seconds)
    except AmaneHostCallError as error:
        kind = error.kind
    if metadata is None:
        return _done_failure(engine, st, kind)
    if metadata.title_present:
        raw_plugin = metadata.raw.get(_mapping.PLUGIN_SOURCE_ID)
        raw_title = raw_plugin.get("title") if isinstance(raw_plugin, dict) else None
        st.display_title_diverged = metadata.title != raw_title
    st.timestamp_relation = _mapping.timestamp_relation(observed.finished_at, metadata.updated_at)
    mapped = _mapping.map_host_result(task_view, {"id": metadata.id, "number": metadata.number, "raw": metadata.raw},
                                      st.number, _mapping.normalize_text)
    metadata = None
    if mapped[0] != "OK":
        return _done_failure(engine, st, _mapping.kind_by_name(mapped[1]))
    normalized = _mapping.build_metadata(mapped[1])
    if normalized is None:
        return _done_failure(engine, st, HostFailureKind.HOST_METADATA_CONTRACT)
    st.dropped_url_count = mapped[2]
    elapsed = _elapsed_ms(st)
    finish(engine, st, CleanupTrigger.NONE, CancelOutcome.NOT_APPLICABLE, AggregateTerminal.SUCCESS, None)
    return _mapping.success_result(st.number, normalized, elapsed)
