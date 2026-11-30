"""G1 独立审核发现的回归测试（G1-01 / G1-02 / G1-07）。"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from fc2_amane_batch import (
    AmaneAggregationEngine,
    AmaneHostClient,
    AmaneHostConfig,
    AmaneHostCredential,
    CleanupTrigger,
)

from amane_batch.faultnet import Behaviour, FakeAmane, Fault

TOKEN = "canary-token-0123456789"
NUMBER = "FC2-1234567"


def cfg(host, **overrides):
    values = dict(credential=AmaneHostCredential(TOKEN), request_timeout_seconds=2.0, poll_interval_seconds=0.05,
                  aggregate_deadline_seconds=5.0, cancel_budget_seconds=1.0, acknowledge_host_metadata_writes=True)
    values.update(overrides)
    return AmaneHostConfig(host.base_url, **values)


async def _cancel_during_metadata(cancel_fault, use_timeout):
    host = FakeAmane(token=TOKEN)
    host.behaviours[NUMBER] = Behaviour(polls=1)
    host.faults.append(Fault("GET", r"/api/metadata/\d+", "stall", arg=30))
    if cancel_fault:
        host.faults.append(Fault("POST", "/api/tasks/batch", cancel_fault, arg=30 if cancel_fault == "stall" else None))
    await host.start()
    client = AmaneHostClient(cfg(host, request_timeout_seconds=8.0 if use_timeout else 2.0))
    engine = AmaneAggregationEngine(client)
    try:
        if use_timeout:
            try:
                async with asyncio.timeout(0.6):
                    await engine.aggregate(NUMBER)
                outcome = "returned"
            except TimeoutError:
                outcome = "caller-timeout"
        else:
            task = asyncio.ensure_future(engine.aggregate(NUMBER))
            end = time.monotonic() + 5
            while not host.requests("GET", "/api/metadata/") and time.monotonic() < end:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.05)
            task.cancel()
            try:
                await task
                outcome = "returned"
            except asyncio.CancelledError:
                outcome = "cancelled"
        return outcome, engine.audit_snapshot()
    finally:
        await client.aclose()
        await host.stop()


@pytest.mark.parametrize("cancel_fault, use_timeout, expected", [
    (None, False, "cancelled"),
    ("status:500", False, "cancelled"),
    ("reset", False, "cancelled"),
    ("stall", True, "caller-timeout"),
])
def test_g1_01_cancel_during_metadata_fetch_keeps_the_callers_exception_and_a_legal_record(cancel_fault, use_timeout,
                                                                                          expected):
    outcome, snapshot = asyncio.run(_cancel_during_metadata(cancel_fault, use_timeout))
    assert outcome == expected
    assert snapshot.in_flight == 0 and len(snapshot.records) == 1    # 记录由原谓词在构造时逐字校验
    record = snapshot.records[0]
    assert record.cleanup_trigger is CleanupTrigger.CALLER_CANCEL
    if record.cancel.name.startswith("TERMINAL_"):
        assert record.terminal_status in ("done", "failed")
    else:
        assert record.terminal_status is None


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-32"])
def test_g1_02_non_utf8_json_is_rejected_before_any_structure_limit_can_be_bypassed(encoding):
    from fc2_amane_batch import _wire
    deep = "[" * 41 + "]" * 41
    for payload in (deep, json.dumps(list(range(25000))), '{"a": 1}'):
        kind, obj = _wire.decode(payload.encode(encoding))
        assert kind is not None and obj is None, (encoding, payload[:20])


def test_g1_02_utf8_structure_limits_still_apply():
    from fc2_amane_batch import HostFailureKind, _wire
    assert _wire.decode(("[" * 41 + "]" * 41).encode("utf-8")) == (HostFailureKind.HOST_RESPONSE_TOO_COMPLEX, None)
    assert _wire.decode(json.dumps(list(range(25000))).encode()) == (HostFailureKind.HOST_RESPONSE_TOO_COMPLEX, None)
    assert _wire.decode('{"a": [1, "é"]}'.encode("utf-8")) == (None, {"a": [1, "é"]})
    assert _wire.decode(b"\xef\xbb\xbf{}")[0] is HostFailureKind.HOST_SCHEMA_INVALID   # BOM：不是合法 JSON 文本


def test_g1_07_preview_validation_is_total():
    from fc2_amane_batch import AmaneBatchContractError, AmaneBatchPreview
    for args in (((), (), (1,)), (None, None, None), ((1,), ("x",), ())):
        with pytest.raises(AmaneBatchContractError):
            AmaneBatchPreview(*args)
