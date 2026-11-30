"""F08 / F09 / F10（Amane 模式）：500 项批次，注入宿主与条目失败后仍完整结束；失败隔离；只重试符合条件的失败项。

真实产品链路：设置 + token 文件 → ``build_engine("amane")`` → P6 ``AmaneHostClient`` / ``AmaneAggregationEngine`` →
P4 ``BatchOrchestrator`` 预览 → P4 执行器（``tmp_path`` 中的合成文件）→ 应用层报告 / 重试 / 合并。
宿主为本机回环上的受控故障宿主（``tests/amane_batch/faultnet.py``）；不访问任何外部网站（合同：500 项压力测试在受控宿主下完成）。

注入（互不重叠的号段）：
* 40 项：宿主任务终态 ``failed``（来源无结果）；
* 10 项：提交请求返回 HTTP 500（只在第一次出现，重试时恢复）；
* 10 项：任务停在 ``running``，由每项总 deadline 终止（宿主超时；取消并记入台账）；
* 25 项：元数据成功但封面图片地址返回 HTTP 500（图片失败只影响该条目）。
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import httpx

from fc2_organizer.images.transport import HttpxImageClient
from fc2_organizer.orchestration import ExecutionDisposition, PreviewState
from fc2_organizer_app.settings import AppSettings, write_token
from fc2_organizer_app.workflow import OrganizerSession

from amane_batch.faultnet import PLUGIN, Behaviour, FakeAmane, Fault, plugin_raw

TOKEN = "scale-token-0123456789abcdef"
N = 500
BASE = 7_000_000


def number(i: int) -> str:
    return f"FC2-{BASE + i}"


FAILED = set(range(0, 40))
SUBMIT_500 = set(range(40, 50))
HOLD = set(range(50, 60))
BROKEN_IMAGE = set(range(60, 85))


def image_handler(request: httpx.Request) -> httpx.Response:
    if "/broken/" in request.url.path:
        return httpx.Response(500)
    return httpx.Response(404)


def test_500_items_with_injected_host_and_item_failures_complete_isolated_and_retry_only_eligible(tmp_path, monkeypatch):
    # 产品默认每项总 deadline 300 s、轮询 0.5 s；测试只缩短时间参数（停滞条目仍由同一 deadline 机制终止）
    import functools

    import fc2_amane_batch
    monkeypatch.setattr(fc2_amane_batch, "AmaneHostConfig", functools.partial(
        fc2_amane_batch.AmaneHostConfig, aggregate_deadline_seconds=3.0, poll_interval_seconds=0.05,
        cancel_budget_seconds=1.0))
    src, library, home = tmp_path / "src", tmp_path / "library", tmp_path / "home"
    for path in (src, library, home):
        path.mkdir()
    for i in range(N):
        (src / f"dl{i % 7}").mkdir(exist_ok=True)
        (src / f"dl{i % 7}" / f"FC2-PPV-{BASE + i}.mp4").write_bytes(b"v" * (16 + i))

    host = FakeAmane(token=TOKEN)
    for i in range(N):
        poster = ("https://img.example/broken/p.jpg",) if i in BROKEN_IMAGE else ()
        raw = {PLUGIN: plugin_raw(number(i), title=f"Title {i}", poster=poster, thumb=())}
        if i in FAILED:
            host.behaviours[number(i)] = Behaviour(final="failed")
        elif i in HOLD:
            host.behaviours[number(i)] = Behaviour(final="hold")
        else:
            host.behaviours[number(i)] = Behaviour(raw=raw, field_sources={"title": PLUGIN, "poster_urls": PLUGIN})

    after_round1: dict[str, bool] = {}

    async def scenario():
        await host.start()
        # 提交 HTTP 500：每个故障命中第 k 个 POST /api/tasks（故障计数在所有匹配请求上推进）；只命中第一轮
        host.faults.extend(Fault("POST", r"^/api/tasks$", "status:500", nth=k) for k in range(41, 51))
        settings = AppSettings(metadata_mode="amane", amane_base_url=host.base_url,
                               amane_acknowledge_metadata_writes=True, max_in_flight_items=8)
        write_token(TOKEN, home)
        client = HttpxImageClient(transport=httpx.MockTransport(image_handler))
        session = OrganizerSession(settings, str(library), home=home, image_client=client)
        try:
            await session.open()
            from fc2_organizer_app import engines  # noqa: F401  (产品路径：build_engine 已由 open() 调用)
            discovery = session.scan(str(src))
            round1 = await session.preview(discovery.items, discovery=discovery)
            run1 = await session.execute(round1)
            after_round1.update({item.canonical_number: Path(item.source_path).exists() for item in run1.result.items})
            retry_round = await session.preview_retry(run1)
            run2 = await session.execute(retry_round) if retry_round.preview.items else None
            merged = session.merge(run1, run2) if run2 is not None else run1
            return discovery, round1, run1, retry_round, merged, session.audit_snapshot()
        finally:
            await session.aclose()
            await client.aclose()
            await host.stop()

    discovery, round1, run1, retry_round, merged, audit = asyncio.run(asyncio.wait_for(scenario(), 600))

    # 批次完整结束：500 个条目全部有且只有一个终态
    assert len(discovery.items) == N and len(round1.preview.items) == N
    summary = run1.result.summary
    assert summary.total == N
    assert len(run1.result.items) == N

    by_number = {item.canonical_number: item for item in run1.result.items}
    states = {item.canonical_number: item.state for item in round1.preview.items}
    for i in FAILED | HOLD:
        assert states[number(i)] is not PreviewState.READY, i
    # 提交 HTTP 500 命中的是“第 41..50 个到达的 POST”（并发下与号段无关）：从宿主账本取实际被拒的番号
    first_posts = [p for p in host.ledger if p["method"] == "POST" and p["path"] == "/api/tasks"][:N]
    rejected = {p["body"].get("number") if isinstance(p.get("body"), dict) else None
                for p in first_posts if p.get("status") == 500}
    assert len(rejected) == 10 and None not in rejected, rejected
    submit_500 = {int(n.split("-")[1]) - BASE for n in rejected}

    # F09 异常隔离（第一轮结束时的磁盘状态）：成功条目源已移走、目标大小正确；其余条目源原样保留
    executed_ok = set()
    for i in range(N):
        item = by_number[number(i)]
        if not after_round1[number(i)]:
            assert item.disposition is ExecutionDisposition.EXECUTED, (i, item.disposition)
            assert Path(item.final_media_path).stat().st_size == 16 + i
            executed_ok.add(i)
    clean = set(range(N)) - FAILED - submit_500 - HOLD - BROKEN_IMAGE
    assert clean <= executed_ok, sorted(clean - executed_ok)[:10]
    assert not (executed_ok & (FAILED | HOLD | submit_500))

    # 台账：没有在途尝试；每个提交都有终态记录
    assert audit is not None and audit.in_flight == 0
    assert len(audit.records) >= N

    # F10：重试轮只包含第一轮未成功的条目
    retried = {item.canonical_number for item in retry_round.preview.items}
    assert retried <= {number(i) for i in range(N) if i not in executed_ok}
    # 提交 HTTP 500 是可重试的瞬时失败：重试后全部整理成功
    for i in submit_500:
        assert number(i) in retried, i
        assert not (src / f"dl{i % 7}" / f"FC2-PPV-{BASE + i}.mp4").exists(), i
    assert merged.result.summary.total == N
    # 宿主侧：每个任务的提交恰好一次 / 每次尝试（POST 数 = 第一轮 500 + 重试轮条目数）
    posts = host.requests("POST", "/api/tasks")
    submit_posts = [p for p in posts if p["path"] == "/api/tasks"]
    assert len(submit_posts) == N + len(retried)
