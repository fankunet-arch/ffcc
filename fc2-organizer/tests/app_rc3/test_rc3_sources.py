"""rc3 D02 / D01：来源实际可用性分类，以及“被阻塞的来源不被反复请求、不拖慢整批”（复用 Phase 3 资源控制 / 熔断）。"""

from __future__ import annotations

import asyncio
import time

from fc2_metadata_core.aggregation import AggregationConfig, MultiSourceEngine, RetryPolicy, SourceConfig
from fc2_metadata_core.batch import BatchConfig, BatchScheduler
from fc2_metadata_core.models.source_result import SourceErrorKind, SourceResult, SourceStatus
from fc2_metadata_core.resource_control import SourceResourceGovernor
from fc2_organizer_app.engines import classify_source_result, run_source_test
from fc2_organizer_app.settings import AppSettings

from phase4_acceptance._corpus import SOURCE_IDS, fail_outcome, success_film, with_outcomes
from phase4_acceptance._harness import ScriptedSources
from support.fake_http_client import FakeHttpClient


def _production_engine(sources: ScriptedSources) -> MultiSourceEngine:
    config = AggregationConfig(sources=tuple(SourceConfig(s) for s in SOURCE_IDS),
                               retry_policy=RetryPolicy(initial_backoff_seconds=0.0, max_backoff_seconds=0.0))
    return MultiSourceEngine(config, sources.registry, FakeHttpClient(), governor=SourceResourceGovernor())


def test_d02_a_permanently_blocked_source_is_cut_off_and_does_not_fail_the_batch():
    films = [with_outcomes(success_film(f"j{i}", f"FC2-PPV-{1900000 + i}.mp4", f"FC2-{1900000 + i}", images={}),
                           {"javdb": (fail_outcome("BLOCKED"),)}) for i in range(200)]
    sources = ScriptedSources(films)
    scheduler = BatchScheduler(_production_engine(sources), BatchConfig(max_in_flight_items=4))
    started = time.perf_counter()
    batch = asyncio.run(scheduler.run(tuple(f.number for f in films)))
    elapsed = time.perf_counter() - started
    javdb_calls = sum(count for (source, _n), count in sources.fetch_counts.items() if source == "javdb") \
        if sources.fetch_counts and isinstance(next(iter(sources.fetch_counts)), tuple) \
        else sum(1 for source, _n in sources.log if source == "javdb")
    assert all(item.aggregation_result is not None and item.aggregation_result.metadata is not None
               for item in batch.items)                                       # 其它来源照常提供元数据
    assert javdb_calls < 50, f"blocked javdb was requested {javdb_calls} times for 200 items"   # 熔断生效
    assert elapsed < 30


def _result(status, kind=None, metadata=None):
    from fc2_metadata_core.models.metadata import NormalizedMetadata
    if status is SourceStatus.SUCCESS:
        metadata = metadata or NormalizedMetadata(number="FC2-1042815", title="t", thumb_urls=("https://x/t.jpg",))
        return SourceResult(source_id="javdb", status=status, metadata=metadata, elapsed_ms=1.0)
    return SourceResult(source_id="javdb", status=status, metadata=None, elapsed_ms=1.0, error_kind=kind,
                        error_detail="x")


def test_d02_source_results_are_classified_into_user_categories():
    from fc2_metadata_core.models.metadata import NormalizedMetadata
    cases = [
        (_result(SourceStatus.SUCCESS), "ok"),
        (_result(SourceStatus.SUCCESS, metadata=NormalizedMetadata(number="FC2-1042815", title="t")), "incomplete"),
        (_result(SourceStatus.NOT_FOUND, SourceErrorKind.NOT_FOUND), "not_found"),
        (_result(SourceStatus.BLOCKED, SourceErrorKind.BLOCKED), "restricted"),
        (_result(SourceStatus.RATE_LIMITED, SourceErrorKind.RATE_LIMITED), "restricted"),
        (_result(SourceStatus.NETWORK_ERROR, SourceErrorKind.TIMEOUT), "timeout"),
        (_result(SourceStatus.NETWORK_ERROR, SourceErrorKind.CONNECTION_ERROR), "network"),
        (_result(SourceStatus.PARSE_ERROR, SourceErrorKind.PARSE_ERROR), "parse"),
        (_result(SourceStatus.INVALID_RESPONSE, SourceErrorKind.INVALID_RESPONSE), "invalid"),
    ]
    for source_result, expected in cases:
        assert classify_source_result(source_result)[0] == expected, (source_result.status, expected)


def test_d01_single_source_test_enables_only_that_source():
    seen = {}

    def factory(config):
        seen["enabled"] = [s.source_id for s in config.sources if s.enabled]
        sources = ScriptedSources([success_film("t", "FC2-PPV-1042815.mp4", "FC2-1042815")])
        return MultiSourceEngine(config, sources.registry, FakeHttpClient())

    result = asyncio.run(run_source_test(AppSettings(), "av123", engine_factory=factory))
    assert seen["enabled"] == ["av123"] and result.verdict in ("ok", "incomplete") and result.source_id == "av123"
