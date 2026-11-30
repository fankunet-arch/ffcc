"""V-HTTP / V-LEDGER / V-CANCEL（核心）：真实回环套接字上的故障宿主（faultnet）+ 真实 httpx 传输 + 真实引擎。

每个场景：结果与失败种类；终态记录（构造时已由原合同 ``record_is_legal`` 逐字校验）；独立请求账本（方法 / 路径 / 体 / 头 / 次数）。
"""

from __future__ import annotations

import asyncio
import time

import pytest

from fc2_amane_batch import (
    AggregateTerminal,
    AmaneAggregationEngine,
    AmaneHostClient,
    AmaneHostConfig,
    AmaneHostCredential,
    CancelOutcome,
    CleanupTrigger,
    HostFailureKind,
    SubmissionState,
)
from fc2_metadata_core.aggregation import AggregateStatus
from fc2_metadata_core.errors import InvalidCanonicalNumberInputError

from amane_batch.faultnet import PLUGIN, Behaviour, FakeAmane, Fault, plugin_raw

TOKEN = "canary-token-0123456789"
NUMBER = "FC2-1234567"
ALLOWED_HEADERS = {"host", "content-length", "accept", "content-type", "user-agent", "authorization", "x-ffcc-attempt"}


def config(host, **overrides):
    values = dict(credential=AmaneHostCredential(TOKEN), request_timeout_seconds=2.0, poll_interval_seconds=0.05,
                  aggregate_deadline_seconds=5.0, cancel_budget_seconds=1.0, acknowledge_host_metadata_writes=True)
    values.update(overrides)
    return AmaneHostConfig(host.base_url if isinstance(host, FakeAmane) else host, **values)


async def run_one(host, number=NUMBER, setup=None, **overrides):
    await host.start()
    client = AmaneHostClient(config(host, **overrides))
    engine = AmaneAggregationEngine(client)
    try:
        if setup:
            setup(host)
        result = await engine.aggregate(number)
        return result, engine.audit_snapshot()
    finally:
        await client.aclose()
        await host.stop()


def only_record(snapshot):
    assert snapshot.in_flight == 0 and len(snapshot.records) == 1
    return snapshot.records[0]


def failure_kind(result):
    assert result.status is AggregateStatus.FAILED
    return result.source_results[0].error_detail.removeprefix("amane host: ")


def test_success_maps_only_the_plugin_raw_record_and_the_request_surface_is_exact():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(polls=2, display_title="Edited By User")
    result, snapshot = asyncio.run(run_one(host))
    assert result.status is AggregateStatus.SUCCESS
    md = result.metadata
    assert md.title == "Plugin Title" and md.number == NUMBER and md.actors == ("Actor A",)
    assert md.source_urls == () and dict(md.external_ids) == {}
    assert set(md.field_sources) >= {"title", "number"} and all(v == (PLUGIN,) for v in md.field_sources.values())
    record = only_record(snapshot)
    assert record.terminal is AggregateTerminal.SUCCESS and record.submission is SubmissionState.CREATION_CONFIRMED
    assert record.display_title_diverged is True
    posts = host.requests("POST", "/api/tasks")
    assert len(posts) == 1 and set(posts[0]["body"]) == {"type", "number", "content_type", "use_cache"}
    assert posts[0]["body"] == {"type": "scrape", "number": NUMBER, "content_type": "fc2", "use_cache": []}
    assert {r["attempt"] for r in host.ledger} == {record.attempt_id}
    assert all(r["cookie"] is None for r in host.ledger)                      # Set-Cookie 被拒绝、不回传
    assert all(set(r["header_names"]) <= ALLOWED_HEADERS for r in host.ledger)
    assert all(r["authorization"] == f"Bearer {TOKEN}" for r in host.ledger)
    assert [r["path"] for r in host.ledger if r["path"].startswith("/api/metadata/")] == [f"/api/metadata/{record.metadata_id}"]


def test_host_task_failed_is_a_structured_failure_without_cancel():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(final="failed")
    result, snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == "task_failed"
    record = only_record(snapshot)
    assert record.cleanup_trigger is CleanupTrigger.NONE and record.terminal_status == "failed"
    assert host.requests("POST", "/api/tasks/batch") == []


def test_vanished_task_needs_no_cancel():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(final="vanish")
    result, snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == "task_vanished"
    record = only_record(snapshot)
    assert record.cancel is CancelOutcome.UNCERTAIN_TASK_VANISHED and not record.cancel_post_attempted


def test_deadline_cancels_exactly_its_own_task_and_never_a_bystander():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(final="hold")
    holder = {}
    result, snapshot = asyncio.run(run_one(host, setup=lambda h: holder.setdefault("bystander", h.create_bystander()),
                                           aggregate_deadline_seconds=1.0))
    assert failure_kind(result) == "deadline"
    record = only_record(snapshot)
    assert record.cleanup_trigger is CleanupTrigger.DEADLINE
    assert record.cancel is CancelOutcome.TERMINAL_FAILED_OBSERVED
    cancels = host.requests("POST", "/api/tasks/batch")
    assert len(cancels) == 1 and cancels[0]["body"] == {"action": "cancel", "task_ids": [record.host_task_id]}
    assert host.tasks[holder["bystander"]]["status"] in ("queued", "running")


@pytest.mark.parametrize("fault, kind", [
    (Fault("POST", "/api/tasks", "status:500"), "server_error"),
    (Fault("POST", "/api/tasks", "status:429"), "rate_limited"),
    (Fault("POST", "/api/tasks", "badjson", arg=202), "schema_invalid"),
    (Fault("POST", "/api/tasks", "toolarge"), "response_too_large"),  # 响应体上限在流式读取中先触发（先于状态码判定）
    (Fault("POST", "/api/tasks", "redirect"), "http_unexpected"),
])
def test_submit_failures_are_creation_unknown_and_never_retried(fault, kind):
    host = FakeAmane()
    host.faults.append(fault)
    result, snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == kind
    record = only_record(snapshot)
    assert record.submission is SubmissionState.CREATION_UNKNOWN
    assert record.cancel is CancelOutcome.UNCERTAIN_SUBMISSION_UNRESOLVED
    assert len(host.requests("POST", "/api/tasks")) == 1 and len(host.ledger) == 1


def test_lost_202_leaves_an_orphan_and_p6_sends_nothing_more():
    host = FakeAmane()
    host.faults.append(Fault("POST", "/api/tasks", "drop_response"))
    result, snapshot = asyncio.run(run_one(host))
    assert only_record(snapshot).submission is SubmissionState.CREATION_UNKNOWN
    assert len(host.tasks) == 1 and len(host.ledger) == 1     # 宿主上有孤儿任务；P6 不找回、不再请求
    assert snapshot.creation_unknown == 1 and snapshot.uncertain_cancellations == 1


def test_wrong_token_is_auth_rejected():
    host = FakeAmane(token="the-real-token")
    result, snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == "auth_rejected"
    assert only_record(snapshot).submission is SubmissionState.CREATION_UNKNOWN


def test_echo_mismatch_cancels_the_created_task():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(echo_number="FC2-7654321", final="hold")
    result, snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == "schema_invalid"
    record = only_record(snapshot)
    assert record.cleanup_trigger is CleanupTrigger.ECHO_MISMATCH and record.cancel_post_attempted


@pytest.mark.parametrize("behaviour, kind", [
    (Behaviour(result={"field_sources": {"title": PLUGIN}, "failed_sites": []}), "result_invalid"),
    (Behaviour(result={"metadata_id": True, "field_sources": {"title": PLUGIN}, "failed_sites": []}), "result_invalid"),
    (Behaviour(result={"metadata_id": "7/../../tasks/1", "field_sources": {"title": PLUGIN}, "failed_sites": []}), "result_invalid"),
    (Behaviour(field_sources={"title": "javdb"}), "attribution_foreign"),
    (Behaviour(field_sources={"poster_urls": PLUGIN}), "attribution_foreign"),
])
def test_done_precheck_failures_send_zero_metadata_requests(behaviour, kind):
    host = FakeAmane()
    host.behaviours[NUMBER] = behaviour
    result, snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == kind
    assert host.requests("GET", "/api/metadata/") == []
    after_done = [r for r in host.ledger][-1]
    assert after_done["path"].startswith("/api/tasks/")      # DONE 之后零个额外请求


@pytest.mark.parametrize("raw, kind", [
    ({PLUGIN: plugin_raw(NUMBER), "javdb": plugin_raw(NUMBER)}, "attribution_foreign"),
    ({"javdb": plugin_raw(NUMBER)}, "attribution_foreign"),
    ({PLUGIN + ":ja": plugin_raw(NUMBER)}, "attribution_foreign"),
    ({PLUGIN: None}, "metadata_contract"),
    ({PLUGIN: {**plugin_raw(NUMBER), "actors": "x"}}, "metadata_contract"),
    ({PLUGIN: plugin_raw("FC2-1111111")}, "metadata_number_mismatch"),
    ({PLUGIN: {**plugin_raw(NUMBER), "title": "   "}}, "metadata_below_minimum"),
])
def test_value_level_provenance_is_fail_closed(raw, kind):
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(raw=raw)
    result, _snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == kind


def test_url_hygiene_counts_dropped_urls():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(raw={PLUGIN: plugin_raw(NUMBER, poster=("https://ok.example/p.jpg", " https://bad/x",
                                                                               "/relative.jpg"), thumb=("", ))})
    result, snapshot = asyncio.run(run_one(host))
    assert result.metadata.poster_urls == ("https://ok.example/p.jpg",)
    assert only_record(snapshot).dropped_url_count == 3


def test_metadata_404_is_metadata_missing():
    host = FakeAmane()
    host.faults.append(Fault("GET", r"/api/metadata/\d+", "status:404"))
    result, _ = asyncio.run(run_one(host))
    assert failure_kind(result) == "metadata_missing"


def test_consecutive_observation_failures_abandon_with_cleanup():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(final="hold")
    for nth in (1, 2, 3):
        host.faults.append(Fault("GET", r"/api/tasks/\d+", "status:503", nth=nth))
    result, snapshot = asyncio.run(run_one(host))
    assert failure_kind(result) == "server_error"
    record = only_record(snapshot)
    assert record.cleanup_trigger is CleanupTrigger.OBSERVATION_FAILURE and record.cancel_post_attempted


def test_invalid_number_is_zero_network_and_no_record():
    host = FakeAmane()

    async def go():
        await host.start()
        client = AmaneHostClient(config(host))
        engine = AmaneAggregationEngine(client)
        try:
            with pytest.raises(InvalidCanonicalNumberInputError):
                await engine.aggregate("not-a-number")
            return engine.audit_snapshot()
        finally:
            await client.aclose()
            await host.stop()

    snapshot = asyncio.run(go())
    assert host.ledger == [] and snapshot.started == 0


# ---------------------------------------------------------------- cancellation (V-CANCEL core)

async def _cancel_during(host, when: str, *, second_cancel_after: float | None = None):
    await host.start()
    client = AmaneHostClient(config(host, cancel_budget_seconds=1.0))
    engine = AmaneAggregationEngine(client)
    try:
        task = asyncio.create_task(engine.aggregate(NUMBER))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            await asyncio.sleep(0.01)
            if when == "post" and host.requests("POST", "/api/tasks"):
                break
            if when == "observe" and host.requests("GET", "/api/tasks/"):
                break
        task.cancel()
        if second_cancel_after is not None:
            while not host.requests("POST", "/api/tasks/batch") and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            await asyncio.sleep(second_cancel_after)
            task.cancel()
        error = None
        try:
            await task
        except asyncio.CancelledError as exc:
            error = exc
        return error, engine.audit_snapshot()
    finally:
        await client.aclose()
        await host.stop()


def test_cancel_during_post_is_unknown_and_sends_nothing_more():
    host = FakeAmane()
    host.faults.append(Fault("POST", "/api/tasks", "stall"))
    error, snapshot = asyncio.run(_cancel_during(host, "post"))
    assert isinstance(error, asyncio.CancelledError) and error.__cause__ is None
    record = only_record(snapshot)
    assert record.terminal is AggregateTerminal.CANCELLED and record.submission is SubmissionState.CREATION_UNKNOWN
    assert len(host.ledger) == 1


def test_cancel_during_observation_cancels_exactly_once_and_observes_the_terminal_state():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(final="hold")
    error, snapshot = asyncio.run(_cancel_during(host, "observe"))
    assert isinstance(error, asyncio.CancelledError)
    record = only_record(snapshot)
    assert record.cleanup_trigger is CleanupTrigger.CALLER_CANCEL
    assert record.cancel is CancelOutcome.TERMINAL_FAILED_OBSERVED and record.cancel_request_confirmed
    assert len(host.requests("POST", "/api/tasks/batch")) == 1


def test_second_cancel_interrupts_cleanup_and_stops_all_io():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(final="hold")
    host.faults.append(Fault("POST", "/api/tasks/batch", "stall"))
    error, snapshot = asyncio.run(_cancel_during(host, "observe", second_cancel_after=0.1))
    record = only_record(snapshot)
    assert record.cancel is CancelOutcome.UNCERTAIN_CLEANUP_INTERRUPTED
    assert record.cancel_post_attempted and not record.cancel_request_confirmed
    count = len(host.ledger)
    asyncio.run(asyncio.sleep(0.3))
    assert len(host.ledger) == count


def test_cancel_request_without_valid_confirmation_is_no_response():
    host = FakeAmane()
    host.behaviours[NUMBER] = Behaviour(final="hold")
    host.faults.append(Fault("POST", "/api/tasks/batch", "body", arg=(200, {"task_ids": [1]})))
    error, snapshot = asyncio.run(_cancel_during(host, "observe"))
    assert only_record(snapshot).cancel is CancelOutcome.UNCERTAIN_NO_RESPONSE


# ---------------------------------------------------------------- transport (V-HTTP)

async def _probe(host, **overrides):
    await host.start()
    client = AmaneHostClient(config(host, **overrides))
    started = time.monotonic()
    try:
        await client.probe_worker()
        return None, time.monotonic() - started
    except Exception as exc:  # noqa: BLE001 - the test inspects the type
        return exc, time.monotonic() - started
    finally:
        await client.aclose()
        await host.stop()


def test_slowloris_headers_are_bounded_by_the_total_deadline():
    host = FakeAmane()
    host.faults.append(Fault("GET", "/api/tasks/worker", "dribble", arg=0.1))
    error, elapsed = asyncio.run(_probe(host, request_timeout_seconds=1.0))
    assert getattr(error, "kind", None) is HostFailureKind.HOST_TIMEOUT
    assert elapsed < 1.0 + 0.45


@pytest.mark.parametrize("action, kind", [
    ("toolarge", HostFailureKind.HOST_RESPONSE_TOO_LARGE),
    ("deep", HostFailureKind.HOST_RESPONSE_TOO_COMPLEX),
    ("badjson", HostFailureKind.HOST_SCHEMA_INVALID),
    ("reset", HostFailureKind.HOST_NETWORK),
    ("redirect", HostFailureKind.HOST_HTTP_UNEXPECTED),
    ("status:403", HostFailureKind.HOST_AUTH_REJECTED),
])
def test_transport_failures_map_to_closed_kinds(action, kind):
    host = FakeAmane()
    host.faults.append(Fault("GET", "/api/tasks/worker", action))
    error, _ = asyncio.run(_probe(host))
    assert getattr(error, "kind", None) is kind
    assert error.__cause__ is None and error.__context__ is None


def test_connection_refused_is_host_connection():
    async def go():
        # Windows 对已关闭的回环端口会重试约 2 秒才返回 ECONNREFUSED；每阶段次级超时为 t/4（§10.2 第 5 条），
        # 因此取 t = 12 s（连接阶段 3 s）；生产缺省 15 s 时连接阶段为 3.75 s
        client = AmaneHostClient(config("http://127.0.0.1:1", request_timeout_seconds=12.0))
        try:
            await client.probe_worker()
        except Exception as exc:  # noqa: BLE001
            return exc
        finally:
            await client.aclose()

    error = asyncio.run(go())
    assert getattr(error, "kind", None) is HostFailureKind.HOST_CONNECTION
