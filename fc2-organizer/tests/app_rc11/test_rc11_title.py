"""rc11（审核报告 B3）：常规来源只有英文标题（av123）时，用 JavArchive 的日文标题替换；失败 / 没有日文标题 → 保留英文标题。

用真实的 ``MultiSourceEngine`` + 脚本化的真实 ``SourceAdapter``（见 tests/support），结果要通过核心的严格校验。"""

from __future__ import annotations

import asyncio

from fc2_metadata_core.aggregation import AggregationConfig, MultiSourceEngine, RetryPolicy, SourceConfig
from fc2_metadata_core.models.source_result import SourceStatus
from fc2_metadata_core.sources.registry import SourceRegistry
from support.fake_http_client import FakeHttpClient
from support.scripted_adapters import failed, ok, scripted_adapter_class

from fc2_organizer_app.engines import FallbackEngine

NUMBER = "FC2-2409461"
EXTRA = {"studio": "S", "plot": "P", "release": "2024-01-01"}


def _engine(sources: dict[str, object]) -> MultiSourceEngine:
    registry = SourceRegistry()
    for source_id, make in sources.items():
        async def script(number, client, _id=source_id, _make=make):
            return _make(_id, number)
        registry.register(source_id, scripted_adapter_class(source_id, script))
    policy = RetryPolicy(initial_backoff_seconds=0.0, max_backoff_seconds=0.0)
    config = AggregationConfig(sources=tuple(SourceConfig(s) for s in sources), retry_policy=policy)
    return MultiSourceEngine(config, registry, FakeHttpClient())


def _english(source_id, number):
    return ok(source_id, number, "English Title", **EXTRA)


def _japanese(source_id, number):
    return ok(source_id, number, "日本語のタイトル", **EXTRA)


def test_an_english_only_title_is_replaced_by_the_japanese_one_and_stays_valid():
    engine = FallbackEngine(_engine({"av123": _english}), _engine({"javarchive": _japanese}))
    result = asyncio.run(engine.aggregate(NUMBER))
    assert result.metadata.title == "日本語のタイトル"
    assert result.metadata.field_sources["title"] == ("javarchive",)
    assert set(result.contributing_source_ids) == {"av123", "javarchive"}


def test_a_japanese_title_never_calls_the_fallback():
    fallback = _engine({"javarchive": lambda i, n: (_ for _ in ()).throw(AssertionError("fallback must not be called"))})
    result = asyncio.run(FallbackEngine(_engine({"fc2db_net": _japanese}), fallback).aggregate(NUMBER))
    assert result.metadata.title == "日本語のタイトル"


def test_a_failing_or_english_fallback_keeps_the_english_title():
    for rescue in (lambda i, n: failed(i, SourceStatus.NOT_FOUND), _english):
        result = asyncio.run(FallbackEngine(_engine({"av123": _english}), _engine({"javarchive": rescue})).aggregate(NUMBER))
        assert result.metadata.title == "English Title"
