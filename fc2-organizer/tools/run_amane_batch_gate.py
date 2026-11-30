#!/usr/bin/env python3
"""P6-C1 真实宿主门（V-HOST；原合同 §22 / E6-11..E6-16 / E6-23）：真实 Amane 源码宿主 + 真实 P5 插件 + 真实 P4 下游。

    python tools/run_amane_batch_gate.py --host v0.15.0=<venv python> --host v0.18.0=<venv python> \
        --amane-root v0.15.0=<amane-v0.15.0 源码> --amane-root v0.18.0=<amane-v0.18.0 源码> --out <evidence.json>

只读复用 P5-C2 已 CLOSED 的工具（宿主进程、sidecar 放置、Core wheel / plugin zip 构建器）；每个宿主使用一次性临时数据目录。
证据只含结构化结论：番号、状态、计数、哈希；不含令牌、端口或绝对路径。
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import sys
import tempfile
import time
import traceback
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "tests"), str(REPO / "adapters" / "amane")]

import httpx  # noqa: E402

from fc2_amane_batch import (  # noqa: E402
    AggregateTerminal,
    AmaneAggregationEngine,
    AmaneBatchIntegration,
    AmaneHostClient,
    AmaneHostConfig,
    AmaneHostCredential,
    AmaneHostPreflightError,
    HostPreflightReason,
)
from fc2_metadata_core.aggregation import AggregateStatus, AggregationConfig, MultiSourceEngine, SourceConfig  # noqa: E402
from fc2_metadata_core.http.httpx_client import HttpxTransport  # noqa: E402
from fc2_metadata_core.sources.adapters import build_default_registry  # noqa: E402
from fc2_organizer.images.transport import HttpxImageClient  # noqa: E402
from fc2_organizer.orchestration import OrchestrationConfig, PreviewState  # noqa: E402
from fc2_metadata_core.batch import BatchConfig  # noqa: E402

from amane_batch import upstream as upstream_module  # noqa: E402
from phase4_acceptance._corpus import jpeg_bytes  # noqa: E402

PLUGIN_ID = "ffcc.fc2-metadata"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


COMPAT = _load(REPO / "tools" / "run_amane_compat_gate.py", "p6_gate_compat")
WHEEL = _load(REPO / "tools" / "build_core_wheel.py", "p6_gate_wheel")
RELEASE = _load(REPO / "tools" / "build_amane_release.py", "p6_gate_release")


class Checks:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def check(self, scenario: str, name: str, ok: bool, observed=None) -> bool:
        self.items.append({"scenario": scenario, "check": name, "status": "PASS" if ok else "FAIL",
                           "observed": observed})
        print(f"  [{'PASS' if ok else 'FAIL'}] {scenario}: {name}" + ("" if ok else f" -> {observed!r}"), flush=True)
        return ok


def build_artifacts(work: Path) -> tuple[str, bytes, bytes, str]:
    name, wheel, _tree = WHEEL.build_wheel_bytes(REPO / "src" / "fc2_metadata_core", REPO / "pyproject.toml")
    wheel_path = work / name
    wheel_path.write_bytes(wheel)
    stage1 = RELEASE.build_stage1(REPO, wheel_path)
    zip_bytes = stage1["files"][f"{PLUGIN_ID}-0.1.0.zip"]
    return name, wheel, zip_bytes, RELEASE.sha256_hex(wheel)


def precheck_upstream(up) -> dict:
    """派生页先经真实 Core 引擎预检（原合同 §22.4）。"""
    async def go():
        urls = up.base_urls()
        config = AggregationConfig.create(sources=[SourceConfig(source_id=s, base_url=urls[s], deadline_seconds=5.0)
                                                   for s in ("fc2db_net", "javdb", "av123")])
        async with HttpxTransport() as transport:
            engine = MultiSourceEngine(config, build_default_registry(), transport)
            out = {}
            for digits in upstream_module.ALL_OK + upstream_module.DEGRADED + upstream_module.TOTAL_FAILURE:
                result = await engine.aggregate(f"FC2-{digits}")
                out[digits] = (result.status.value, bool(result.metadata and result.metadata.title))
            return out
    return asyncio.run(go())


def host_api(host, method, path, body=None):
    return host.api(method, path, json_body=body)


def prepare_host(host, up, wheel_name, wheel, zip_bytes, checks: Checks, label: str) -> bool:
    COMPAT.place_sidecar(host.data_dir, wheel_name, wheel)
    status, body = host.upload(zip_bytes)
    checks.check(label, "plugin installed (201)", status == 201, status)
    urls = up.base_urls()
    status, _ = host_api(host, "PATCH", f"/api/plugins/{PLUGIN_ID}", {"config": {
        "sources": [{"id": s, "base_url": urls[s]} for s in ("fc2db_net", "javdb", "av123")],
        "source_deadline_seconds": 5}})
    checks.check(label, "plugin sources point at the P6 upstream fixture", status == 200, status)
    status, _ = host_api(host, "PATCH", "/api/config", {"scraping": {"content_routes": {"fc2": [PLUGIN_ID]},
                                                                      "download_resources": []},
                                                         "actor_scraping": {"auto_scrape": False}})
    _s, config = host_api(host, "GET", "/api/config")
    route = (((config or {}).get("scraping") or {}).get("content_routes") or {}).get("fc2")
    resources = ((config or {}).get("scraping") or {}).get("download_resources")
    auto = ((config or {}).get("actor_scraping") or {}).get("auto_scrape")
    return checks.check(label, "config read-back: exclusive FC2 route, no resource download, no actor auto-scrape",
                        status == 200 and route == [PLUGIN_ID] and resources == [] and auto is False,
                        {"route": route, "resources": resources, "auto_scrape": auto})


def host_tasks(host) -> list[dict]:
    """harness 自己的任务列表读取（生产 P6 不使用该端点）；两个版本的 ``limit`` 上限都是 200，分页读取。"""
    items: list[dict] = []
    offset = 0
    while True:
        status, body = host_api(host, "GET", f"/api/tasks?limit=200&offset={offset}")
        if status != 200 or not isinstance(body, dict):
            return items
        page = list(body.get("items", []))
        items.extend(page)
        offset += len(page)
        if not page or offset >= int(body.get("total", 0)):
            return items


def image_client():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=jpeg_bytes(str(request.url).encode()[-32:]))
    return HttpxImageClient(transport=httpx.MockTransport(handler))


def run_host(label: str, python: str, amane_root: str, up, artifacts, checks: Checks, work: Path) -> None:
    wheel_name, wheel, zip_bytes, _sha = artifacts
    spec = COMPAT.HostSpec(label=label, coordinate_id=label, form="source", tag=label, tag_object="", peeled_commit="",
                           release_version=label[1:], requires_python=">=3.14", plugin_api_version="",
                           python_version="", executable=python, install_dir=amane_root)
    tmp = Path(tempfile.mkdtemp(prefix=f"p6-host-{label}-", dir=work))
    host = COMPAT.HostProcess(spec, tmp / "data", tmp / "log", tmp / "work")
    host.start()
    try:
        if not prepare_host(host, up, wheel_name, wheel, zip_bytes, checks, label):
            return
        base = f"http://127.0.0.1:{host.port}"
        token = COMPAT.TOKEN
        asyncio.run(scenarios(label, host, base, token, up, checks, tmp))
    finally:
        host.stop()


def host_config(base, token, **overrides):
    values = dict(credential=AmaneHostCredential(token), request_timeout_seconds=15.0, poll_interval_seconds=0.2,
                  aggregate_deadline_seconds=120.0, cancel_budget_seconds=10.0, acknowledge_host_metadata_writes=True)
    values.update(overrides)
    return AmaneHostConfig(base, **values)


async def scenarios(label, host, base, token, up, checks: Checks, tmp: Path) -> None:
    media = tmp / "media"
    library = tmp / "library"
    media.mkdir()
    library.mkdir()
    batch = upstream_module.ALL_OK + upstream_module.DEGRADED + upstream_module.TOTAL_FAILURE
    for digits in batch:
        (media / f"FC2-PPV-{digits}.mp4").write_bytes(b"\0" * 64)
    images = image_client()
    orchestration = OrchestrationConfig(metadata=BatchConfig(max_in_flight_items=4))

    # ---- preflight
    bad = AmaneBatchIntegration(host_config(base, "wrong-token"), images, str(library), config=orchestration)
    reason = None
    try:
        await bad.preview([])
    except AmaneHostPreflightError as error:
        reason = error.reason
    await bad.aclose()
    checks.check(label, "preflight with a wrong token is AUTH_REJECTED", reason is HostPreflightReason.AUTH_REJECTED, str(reason))

    # ---- E6-11 / E6-12：纵向预览
    async with AmaneBatchIntegration(host_config(base, token), images, str(library), config=orchestration) as facade:
        started = time.monotonic()
        preview = await facade.preview_root(str(media))
        elapsed = time.monotonic() - started
        view = {item.canonical_number: item for _g, item in (preview.latest(i) for i in range(len(preview.items)))}
        ok_numbers = [f"FC2-{d}" for d in upstream_module.ALL_OK + upstream_module.DEGRADED]
        fail_numbers = [f"FC2-{d}" for d in upstream_module.TOTAL_FAILURE]
        ready = [n for n in ok_numbers if view[n].state is PreviewState.READY]
        checks.check(label, f"vertical preview: {len(ok_numbers)} items READY through the real host", ready == ok_numbers,
                     {"ready": len(ready), "elapsed_s": round(elapsed, 1)})
        unprepared = [n for n in fail_numbers if view[n].state is PreviewState.UNPREPARED
                      and view[n].issue.stage.value == "metadata"]
        checks.check(label, "total upstream failure is an isolated METADATA failure", unprepared == fail_numbers,
                     [view[n].issue for n in fail_numbers])
        snapshot = facade.audit_snapshot()
        checks.check(label, "concurrency: peak in-flight aggregates <= M (4)", snapshot.peak_in_flight <= 4,
                     snapshot.peak_in_flight)
        checks.check(label, "every aggregate completed with a legal record; nothing in flight",
                     snapshot.in_flight == 0 and snapshot.completed == len(batch), (snapshot.completed, snapshot.in_flight))
        # 独立 oracle：harness 自己读取宿主 Metadata 的 raw，重算标题
        oracle_ok = True
        records = {r.number: r for r in snapshot.records}
        for number in ok_numbers:
            record = records[number]
            status, body = host_api(host, "GET", f"/api/metadata/{record.metadata_id}")
            raw_title = (((body or {}).get("metadata") or {}).get("raw") or {}).get(PLUGIN_ID, {}).get("title")
            produced = view[number].metadata.aggregation_result.metadata.title
            oracle_ok = oracle_ok and status == 200 and raw_title == produced and bool(produced)
        checks.check(label, "independent oracle: every output title equals raw[plugin].title read back from the host",
                     oracle_ok)
        checks.check(label, "no display-title divergence on a clean host",
                     not any(records[n].display_title_diverged for n in ok_numbers))

        # ---- E6-15：确定性（输入顺序反转）
        reversed_items = list(reversed(preview.items))
        second = await facade.preview(reversed_items)
        first_projection = sorted((i.canonical_number, i.state.value, i.final_media_path) for _g, i in
                                  (preview.latest(k) for k in range(len(preview.items))))
        second_projection = sorted((i.canonical_number, i.state.value, i.final_media_path) for _g, i in
                                   (second.latest(k) for k in range(len(second.items))))
        checks.check(label, "determinism: reversed input order gives the same semantic projection",
                     first_projection == second_projection)

        # ---- E6-13：失败子集重试
        for digits in upstream_module.TOTAL_FAILURE:
            up.behaviour[digits] = "ok"
        retried = await facade.retry_failed(preview)
        last = retried.rounds[-1]
        checks.check(label, "retry_failed re-runs exactly the failed subset",
                     [preview.items[i].source_path for i in last.origin_indices]
                     == [str(media / f"FC2-PPV-{d}.mp4") for d in upstream_module.TOTAL_FAILURE])
        checks.check(label, "retried items are READY after the upstream recovers",
                     all(item.state is PreviewState.READY for item in last.preview.items))
        summary = retried.summary
        checks.check(label, "multi-round summary never claims cross-round verification",
                     summary.rounds == 2 and summary.cross_round_verified is False, (summary.rounds, summary.cross_round_verified))
        tasks = host_tasks(host)
        per_number: dict[str, int] = {}
        for task in tasks:
            number = (task.get("payload") or {}).get("number")
            if task.get("type") == "scrape" and number:
                per_number[number] = per_number.get(number, 0) + 1
        # 原合同 §9.2 第 6 条：任务数由调用脚本的实际历史 calls(N) 决定（本脚本：主轮 1 + 确定性轮 1 + 重试轮只含失败号 1）
        calls = {n: 2 for n in ok_numbers}
        calls.update({n: 3 for n in fail_numbers})
        checks.check(label, "host task ledger equals calls(N): retry adds a task only for failed numbers, never for successes",
                     {n: per_number.get(n) for n in calls} == calls, {k: v for k, v in sorted(per_number.items())})

    # ---- E6-14：取消（HOLD 上游；旁观任务不受影响）
    client = AmaneHostClient(host_config(base, token, cancel_budget_seconds=5.0))
    engine = AmaneAggregationEngine(client)
    status, bystander = host_api(host, "POST", "/api/tasks", {"type": "scrape", "number": f"FC2-{upstream_module.HOLD[1]}",
                                                              "content_type": "fc2", "use_cache": []})
    target = asyncio.ensure_future(engine.aggregate(f"FC2-{upstream_module.HOLD[0]}"))
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        await asyncio.sleep(0.2)
        snap = engine.audit_snapshot()
        if snap.in_flight_detail and snap.in_flight_detail[0][1].value == "confirmed":
            break
    await asyncio.sleep(1.0)
    target.cancel()
    cancelled = False
    try:
        await target
    except asyncio.CancelledError:
        cancelled = True
    record = engine.audit_snapshot().records[-1]
    checks.check(label, "caller cancellation propagates as CancelledError after bounded cleanup", cancelled)
    checks.check(label, "exact-id cancel was sent and its outcome is recorded (no 'stopped' claim)",
                 record.terminal is AggregateTerminal.CANCELLED and record.cancel_post_attempted,
                 {"cancel": record.cancel.value, "confirmed": record.cancel_request_confirmed})
    _s, bystander_after = host_api(host, "GET", f"/api/tasks/{bystander['id']}")
    checks.check(label, "bystander task was not cancelled", (bystander_after or {}).get("status") in ("queued", "running"),
                 (bystander_after or {}).get("status"))
    up.release.set()
    await client.aclose()

    # ---- E6-16 反事实：route 清空 ⇒ 不再有插件来源
    host_api(host, "PATCH", "/api/config", {"scraping": {"content_routes": {"fc2": []}}})
    client = AmaneHostClient(host_config(base, token, aggregate_deadline_seconds=60.0))
    engine = AmaneAggregationEngine(client)
    result = await engine.aggregate(f"FC2-{upstream_module.ALL_OK[0]}")
    await client.aclose()
    checks.check(label, "counterfactual: without the plugin route the item fails closed (never a foreign success)",
                 result.status is AggregateStatus.FAILED, result.source_results[0].error_detail)
    host_api(host, "PATCH", "/api/config", {"scraping": {"content_routes": {"fc2": [PLUGIN_ID]}}})

    # ---- 值级来源：用户手工编辑展示列后，输出仍取插件 raw
    client = AmaneHostClient(host_config(base, token))
    engine = AmaneAggregationEngine(client)
    number = f"FC2-{upstream_module.ALL_OK[1]}"
    first = await engine.aggregate(number)
    metadata_id = engine.audit_snapshot().records[-1].metadata_id
    host_api(host, "PATCH", f"/api/metadata/{metadata_id}", {"title": "B-MANUAL-EDIT"})
    second = await engine.aggregate(number)
    await client.aclose()
    checks.check(label, "value provenance: a manual display edit never becomes the output title",
                 second.status is AggregateStatus.SUCCESS and second.metadata.title == first.metadata.title
                 and second.metadata.title != "B-MANUAL-EDIT",
                 {"display_diverged": engine.audit_snapshot().records[-1].display_title_diverged})
    await images.aclose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", action="append", required=True, help="label=python executable")
    parser.add_argument("--amane-root", action="append", required=True, help="label=Amane source tree")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()) / "p6-host-gate")
    options = parser.parse_args()
    hosts = dict(item.split("=", 1) for item in options.host)
    roots = dict(item.split("=", 1) for item in options.amane_root)
    options.work.mkdir(parents=True, exist_ok=True)
    checks = Checks()
    artifacts = build_artifacts(options.work)
    ledger = json.loads((REPO / "adapters" / "amane" / "release" / "core_release_ledger.json").read_text(encoding="utf-8"))
    checks.check("artifacts", "E6-23: sidecar wheel sha256 equals the P5 release ledger pin",
                 artifacts[3] == ledger["versions"]["0.1.0"]["wheel_sha256"], artifacts[3])
    up = upstream_module.Upstream().start()
    try:
        pre = precheck_upstream(up)
        checks.check("upstream", "derived ALL_OK pages pass the real Core parsers",
                     all(pre[d] == ("success", True) for d in upstream_module.ALL_OK), pre)
        checks.check("upstream", "TOTAL_FAILURE pages produce no metadata",
                     all(pre[d][0] == "failed" for d in upstream_module.TOTAL_FAILURE), pre)
        for label in hosts:
            print(f"== host {label}", flush=True)
            up.behaviour.update({d: "fail" for d in upstream_module.TOTAL_FAILURE})
            up.release.clear()
            try:
                run_host(label, hosts[label], roots[label], up, artifacts, checks, options.work)
            except Exception as error:  # noqa: BLE001 - recorded as a gate failure
                checks.check(label, "host run completed without a harness exception", False,
                             f"{type(error).__name__}: {error}")
                traceback.print_exc()
    finally:
        up.stop()
    failed = [c for c in checks.items if c["status"] != "PASS"]
    document = {"kind": "P6-C1 V-HOST real host gate", "python": sys.version.split()[0],
                "hosts": sorted(hosts), "checks": checks.items,
                "summary": {"total": len(checks.items), "pass": len(checks.items) - len(failed), "fail": len(failed)}}
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps(document, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(document["summary"]))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
