"""V-CONFIG / V-CANARY / V-CANCEL（归属）：凭据与配置、异常图封闭、取消归属不变量 O1–O5 及三个红孪生。"""

from __future__ import annotations

import asyncio
import copy
import json
import pickle
import subprocess
import sys
from pathlib import Path

import pytest

from fc2_amane_batch import (
    AmaneBatchConfigError,
    AmaneHostCallError,
    AmaneHostClient,
    AmaneHostConfig,
    AmaneHostCredential,
)

from amane_batch.audit_support import sensitive_paths, text_leaks
from amane_batch.faultnet import FakeAmane, Fault

TOKEN = "CANARYTOK-" + "x" * 24


# ---------------------------------------------------------------- V-CONFIG

def test_credential_is_redacted_unserializable_and_identity_compared():
    credential = AmaneHostCredential(TOKEN)
    assert repr(credential) == str(credential) == f"{credential}" == "AmaneHostCredential(<redacted>)"
    for action in (lambda: pickle.dumps(credential), lambda: copy.copy(credential), lambda: copy.deepcopy(credential)):
        with pytest.raises(TypeError):
            action()
    assert credential != AmaneHostCredential(TOKEN) and credential == credential
    assert hash(credential) == id(credential)


@pytest.mark.parametrize("token", [TOKEN + "\x01", TOKEN + "é", "CANARYTOK has space", "", "CANARYTOK" + "y" * 600, 12345])
def test_invalid_tokens_never_appear_in_any_exception_graph(token):
    credential = AmaneHostCredential(token)        # R6.3 §6：构造不抛出，非法令牌被立即丢弃
    with pytest.raises(AmaneBatchConfigError) as raised:
        AmaneHostConfig("https://amane.example", credential, acknowledge_host_metadata_writes=True)
    error = raised.value
    assert error.__cause__ is None and error.__context__ is None
    assert sensitive_paths(error, token="CANARYTOK") == []
    assert text_leaks(error, token="CANARYTOK") == []


@pytest.mark.parametrize("url, ok", [
    ("https://amane.example", True), ("https://amane.example/", True), ("http://127.0.0.1:8000", True),
    ("http://localhost:8000", True), ("http://[::1]:8000", True), ("http://192.168.1.5:8000", False),
    ("http://amane.example", False), ("https://user:pw@amane.example", False), ("https://amane.example/api", False),
    ("https://amane.example?x=1", False), ("ftp://amane.example", False), ("", False),
])
def test_base_url_policy(url, ok):
    build = lambda: AmaneHostConfig(url, None, acknowledge_host_metadata_writes=True)  # noqa: E731
    if ok:
        assert build().base_url == url.rstrip("/")
    else:
        with pytest.raises(AmaneBatchConfigError):
            build()


@pytest.mark.parametrize("field, value, ok", [
    ("cancel_budget_seconds", 0.49, False), ("cancel_budget_seconds", 0.5, True), ("cancel_budget_seconds", 60.0, True),
    ("cancel_budget_seconds", 60.01, False), ("request_timeout_seconds", 0.0, False), ("request_timeout_seconds", 120.0, True),
    ("poll_interval_seconds", 0.04, False), ("poll_interval_seconds", 0.05, True), ("aggregate_deadline_seconds", 0.99, False),
    ("aggregate_deadline_seconds", 3600.0, True), ("max_consecutive_poll_errors", 0, False),
    ("max_consecutive_poll_errors", 10, True), ("request_timeout_seconds", True, False),
    ("request_timeout_seconds", float("nan"), False), ("acknowledge_host_metadata_writes", False, False),
])
def test_numeric_ranges_and_the_write_acknowledgement(field, value, ok):
    values = {"acknowledge_host_metadata_writes": True, field: value}
    build = lambda: AmaneHostConfig("http://127.0.0.1:1", None, **values)  # noqa: E731
    if ok:
        build()
    else:
        with pytest.raises(AmaneBatchConfigError):
            build()


def test_construction_does_no_io():
    client = AmaneHostClient(AmaneHostConfig("http://127.0.0.1:1", AmaneHostCredential(TOKEN),
                                             acknowledge_host_metadata_writes=True))
    asyncio.run(client.aclose())


# ---------------------------------------------------------------- V-CANARY：强制失败矩阵（5 个公共方法 × 失败）

METHODS = {
    "submit_scrape": (lambda c: c.submit_scrape("FC2-1234567"), "POST", "/api/tasks"),
    "observe_task": (lambda c: c.observe_task(7), "GET", r"/api/tasks/7"),
    "cancel_task": (lambda c: c.cancel_task(7), "POST", "/api/tasks/batch"),
    "fetch_metadata": (lambda c: c.fetch_metadata(7), "GET", r"/api/metadata/7"),
    "probe_worker": (lambda c: c.probe_worker(), "GET", "/api/tasks/worker"),
}
FAILURES = ["status:401", "status:500", "badjson", "deep", "reset", "stall"]


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("method", sorted(METHODS))
def test_failure_exceptions_reach_the_caller_with_a_closed_graph(method, failure):
    call, verb, path = METHODS[method]

    async def go():
        host = FakeAmane(token=TOKEN)
        host.faults.append(Fault(verb, path, failure, arg=(30 if failure == "stall" else None)))
        await host.start()
        client = AmaneHostClient(AmaneHostConfig(host.base_url, AmaneHostCredential(TOKEN), request_timeout_seconds=0.6,
                                                 acknowledge_host_metadata_writes=True))
        try:
            await call(client)
        except AmaneHostCallError as error:
            return error
        finally:
            await client.aclose()
            await host.stop()

    error = asyncio.run(go())
    assert isinstance(error, AmaneHostCallError)
    assert error.__cause__ is None and error.__context__ is None and error.args == ("amane host call failed",)
    assert sensitive_paths(error, token=TOKEN) == []
    assert text_leaks(error, token=TOKEN) == []


def test_caller_cancellation_exit_is_a_fresh_instance_with_a_clean_graph():
    async def go():
        host = FakeAmane(token=TOKEN)
        host.faults.append(Fault("GET", "/api/tasks/worker", "stall", arg=30))
        await host.start()
        client = AmaneHostClient(AmaneHostConfig(host.base_url, AmaneHostCredential(TOKEN),
                                                 acknowledge_host_metadata_writes=True))
        task = asyncio.ensure_future(client.probe_worker())
        await asyncio.sleep(0.2)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError as error:
            caught = error
        await client.aclose()
        await host.stop()
        return caught

    error = asyncio.run(go())
    assert error.__cause__ is None and error.args == ()
    assert sensitive_paths(error, token=TOKEN) == []


def test_response_files_paths_never_leave_the_reader():
    from fc2_amane_batch import _wire
    md = _wire.read_metadata({"metadata": {"id": 3, "number": "FC2-1", "raw": {}, "files": ["C:/canary-host-path"]},
                              "files": [{"path": "C:/canary-host-path"}]}, 3)
    assert "canary-host-path" not in repr(md)


# ---------------------------------------------------------------- V-CANCEL：取消归属（真实回环 + 子进程红孪生）

RUNNER = Path(__file__).with_name("mutant_run.py")


def run_scenario(mutation, scenario):
    completed = subprocess.run([sys.executable, str(RUNNER), mutation, scenario], capture_output=True, text=True,
                               timeout=60)
    assert completed.returncode == 0, completed.stderr[-800:]
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_o3_deadline_only_is_host_timeout_without_a_leaked_cancel_count():
    out = run_scenario("none", "deadline-only")
    assert out == {"result": "timeout", "cancelling_after": 0, "later_await": "ok"}


def test_o2_rc10a_caller_cancel_in_the_same_iteration_as_the_deadline_wins():
    out = run_scenario("none", "deadline-and-caller")
    assert out["timer_found"] and out["result"] == "cancelled"


def test_o2_callers_own_timeout_still_works_around_a_p6_call():
    assert run_scenario("none", "caller-timeout")["result"] == "caller-timeout"


def test_o1_caller_keeps_its_cancel_count():
    assert run_scenario("none", "caller-cancel-count")["result"] == 1


@pytest.mark.parametrize("mutation, scenario", [
    ("fired-only", "deadline-and-caller"),        # 只按 fired 判超时：调用方取消被转换成 HOST_TIMEOUT
    ("no-uncancel", "deadline-only"),              # 不撤销自己的取消：纯 deadline 变成取消 / 计数泄漏
    ("always-uncancel", "caller-cancel-count"),    # 无条件撤销：抹掉调用方的取消计数
])
def test_attribution_red_twins_are_caught(mutation, scenario):
    green = run_scenario("none", scenario)
    red = run_scenario(mutation, scenario)
    assert red != green, f"{mutation} was not detected: green={green} red={red}"


# ---------------------------------------------------------------- G1-04：deadline 定时器回调中的致命异常

EXPIRE_PROBE = Path(__file__).with_name("expire_probe.py")


def _expire_probe(mutation):
    completed = subprocess.run([sys.executable, str(EXPIRE_PROBE), mutation], capture_output=True, text=True, timeout=300)
    assert completed.returncode == 0, completed.stderr[-800:]
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_g1_04_fatal_in_the_deadline_timer_callback_exposes_no_credential():
    out = _expire_probe("none")
    assert out["fired"] >= 20 and out["violations"] == 0 and out["resume_fired"], out


def test_g1_04_red_twin_strong_task_reference_is_detected():
    out = _expire_probe("strong-ref")
    assert out["fired"] >= 20 and out["violations"] == out["fired"], out
