"""元数据引擎工厂：进程内 Core 多来源引擎（``builtin``）或 Amane 宿主引擎（``amane``，P6 ``AmaneAggregationEngine``）。

两者都满足 Phase 3 ``AggregationEngine`` 协议（``async aggregate(number) -> AggregationResult``），由同一个 P4
``BatchOrchestrator`` 调度；本模块不调度、不重试、不并发——这些只属于 P4 / Phase 3 ``BatchScheduler``。
``ProgressEngine`` 只做计数（供界面显示元数据阶段进度），不改变结果、异常或取消语义。
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Awaitable, Callable

from fc2_metadata_core.aggregation import DEFAULT_MAX_CONCURRENCY, AggregationConfig, MultiSourceEngine, SourceConfig
from fc2_metadata_core.http.httpx_client import HttpxTransport
from fc2_metadata_core.resource_control import SourceResourceGovernor
from fc2_metadata_core.sources.adapters import build_default_registry

from fc2_organizer_app.challenge import ChallengeAwareTransport
from fc2_organizer_app.settings import AppSettings, SettingsError, read_token, title_priority
from fc2_organizer_app.sources import FALLBACK_ONLY_SOURCES, build_registry

__all__ = ["EngineError", "ProgressEngine", "RetryingEngine", "RETRY_DELAY_SECONDS", "EngineBundle", "build_engine", "SourceTestResult", "classify_source_result",
           "run_source_test", "load_source_tests", "record_source_test", "seconds_until_retest", "default_source_url",
           "SOURCE_TEST_NUMBER", "SOURCE_TEST_MIN_INTERVAL", "VERDICT_TEXT"]


class EngineError(RuntimeError):
    """无法建立元数据引擎（配置 / 宿主前置条件）；消息固定、中文、不含凭据。"""


class ProgressEngine:
    """计数包装：``started`` / ``finished`` 只在本包装里递增；其余行为完全透传。"""

    __slots__ = ("_inner", "started", "finished")

    def __init__(self, inner: object) -> None:
        self._inner = inner
        self.started = 0
        self.finished = 0

    async def aggregate(self, number: str):
        self.started += 1
        try:
            return await self._inner.aggregate(number)
        finally:
            self.finished += 1


RETRY_DELAY_SECONDS = 15.0


def _transient_failure(result) -> bool:
    """所有来源都没有取得元数据，并且至少有一个来源是网络错误 / 限流 / 访问受限 / 响应异常（不是单纯“没有这部片”）。"""
    from fc2_metadata_core.models.source_result import SourceStatus
    if result is None or result.metadata is not None:
        return False
    transient = {SourceStatus.NETWORK_ERROR, SourceStatus.RATE_LIMITED, SourceStatus.BLOCKED, SourceStatus.INVALID_RESPONSE}
    return any(r.status in transient for r in result.source_results)


class RetryingEngine:
    """rc12（rc11 审计 P3，F10）：所有来源都没有取得元数据、且原因像是网络 / 限流波动时，等 ``delay`` 秒（这期间同一批的
    其它条目照常进行）再重试**一次**。``retried``：番号 → 重试后是否取得元数据（报告里写明“重试后成功”）。"""

    def __init__(self, inner: object, *, delay: float = RETRY_DELAY_SECONDS, sleep=asyncio.sleep) -> None:
        self._inner = inner
        self._delay = delay
        self._sleep = sleep
        self.retried: dict[str, bool] = {}

    async def aggregate(self, number: str):
        result = await self._inner.aggregate(number)
        if not _transient_failure(result):
            return result
        await self._sleep(self._delay)
        try:
            again = await self._inner.aggregate(number)
        except Exception:       # noqa: BLE001 - 重试失败时保留第一次的结果（与不重试时完全一样）
            self.retried[number] = False
            return result
        ok = again is not None and again.metadata is not None
        self.retried[number] = ok
        return again if ok else result


@dataclass
class EngineBundle:
    engine: ProgressEngine
    mode: str
    _closers: tuple[Callable[[], Awaitable[object]], ...]
    preflight: Callable[[], Awaitable[None]] | None = None
    audit: Callable[[], object] | None = None
    retries: dict | None = None          # rc12 F10：RetryingEngine.retried（番号 → 重试后是否成功）

    async def aclose(self) -> None:
        for close in self._closers:
            await close()


def _has_cjk(text: str | None) -> bool:
    """标题里有没有日文假名或汉字（没有 = 英文 / 拉丁字母标题，例如 av123 给的英文标题）。"""
    return bool(text) and any(0x3040 <= ord(ch) <= 0x30FF or 0x3400 <= ord(ch) <= 0x9FFF for ch in text)   # 假名 / 汉字


def _with_japanese_title(result, rescue):
    """rc11（审核报告 B3）：把兜底来源的日文标题换进常规结果。拼出的 ``AggregationResult`` 要通过核心的严格校验
    （贡献来源必须恰好等于成功来源……）；任何校验失败都返回 ``None``，调用方保留原结果——标题升级绝不影响整理。"""
    from dataclasses import replace
    from fc2_metadata_core.models.source_result import SourceStatus
    try:
        metadata = rescue.metadata
        if metadata is None or not _has_cjk(metadata.title):
            return None
        known = {r.source_id for r in result.source_results}
        extra = tuple(r for r in rescue.source_results if r.source_id not in known)
        sources = result.source_results + extra
        added = {r.source_id for r in extra}
        new_meta = replace(result.metadata, title=metadata.title,
                           field_sources={**result.metadata.field_sources,
                                          "title": tuple(metadata.field_sources.get("title") or (extra[0].source_id,))})
        return replace(
            result, metadata=new_meta, source_results=sources,
            contributing_source_ids=tuple(r.source_id for r in sources if r.status is SourceStatus.SUCCESS),
            disabled_source_ids=tuple(s for s in result.disabled_source_ids if s not in added),
            elapsed_ms=result.elapsed_ms + rescue.elapsed_ms,
            source_execution_traces=result.source_execution_traces + rescue.source_execution_traces)
    except Exception:       # noqa: BLE001 - 核心的契约校验（AggregationContractError / ValueError / TypeError）都意味着“不升级”
        return None


class FallbackEngine:
    """rc5：常规来源聚合没有取得元数据时，才查询“最后兜底”来源（JavArchive）。
    rc11（审核报告 B3）：常规来源取得了元数据、但标题不是日文（例如只有 av123 的英文标题）时，也查询兜底来源取日文标题并替换；
    标题已经是日文时从不访问兜底来源。兜底来源失败 / 没有日文标题 → 保留常规结果。"""

    def __init__(self, main, fallback) -> None:
        self._main = main
        self._fallback = fallback

    async def aggregate(self, number: str):
        result = await self._main.aggregate(number)
        if self._fallback is None:
            return result
        if result.metadata is None:
            rescue = await self._fallback.aggregate(number)
            return rescue if rescue.metadata is not None else result
        if _has_cjk(result.metadata.title):
            return result
        try:
            rescue = await self._fallback.aggregate(number)
        except Exception:       # noqa: BLE001 - 兜底来源异常不能让已经取得的常规结果丢失
            return result
        return _with_japanese_title(result, rescue) or result


def _config(settings: AppSettings, enabled_ids: set[str]) -> AggregationConfig:
    return AggregationConfig.create(
        sources=[SourceConfig(source_id=s.source_id, enabled=s.enabled and s.source_id in enabled_ids,
                              base_url=s.base_url, deadline_seconds=settings.source_deadline_seconds)
                 for s in settings.sources],
        max_concurrency=DEFAULT_MAX_CONCURRENCY,
        # rc4 §6 / rc5：标题优先卖家日文原文（fc2db_net、ppvdatabank）；av123 的英文标题只在其它来源都没有标题时使用
        field_priority={"title": title_priority(s.source_id for s in settings.sources)},
    )


def _builtin(settings: AppSettings) -> EngineBundle:
    transport = ChallengeAwareTransport(HttpxTransport())   # rc5：Cloudflare 验证页 → 访问受限（不绕过）
    enabled = {s.source_id for s in settings.sources if s.enabled}
    regular = enabled - set(FALLBACK_ONLY_SOURCES)
    rescue = enabled & set(FALLBACK_ONLY_SOURCES)
    registry = build_registry()
    main = MultiSourceEngine(_config(settings, regular or rescue), registry, transport,
                             governor=SourceResourceGovernor())
    fallback = MultiSourceEngine(_config(settings, rescue), registry, transport, governor=SourceResourceGovernor()) \
        if regular and rescue else None
    retrying = RetryingEngine(FallbackEngine(main, fallback))
    return EngineBundle(engine=ProgressEngine(retrying), mode="builtin",
                        _closers=(transport.aclose,), retries=retrying.retried)


def _amane(settings: AppSettings, home: Path | None) -> EngineBundle:
    try:
        from fc2_amane_batch import (
            AmaneAggregationEngine,
            AmaneBatchConfigError,
            AmaneHostCallError,
            AmaneHostClient,
            AmaneHostConfig,
            AmaneHostCredential,
        )
    except ImportError:  # pragma: no cover - packaging defect
        raise EngineError("Amane 集成组件缺失，请重新安装 FC2 Organizer") from None
    try:
        token = read_token(home)
    except SettingsError:
        raise EngineError("Amane token 文件格式非法，请用“配置 Amane”重新保存 token") from None
    config_error = False
    try:
        credential = None if token is None else AmaneHostCredential(token)
        token = None
        host_config = AmaneHostConfig(
            base_url=settings.amane_base_url, credential=credential,
            acknowledge_host_metadata_writes=settings.amane_acknowledge_metadata_writes)
    except AmaneBatchConfigError:
        config_error = True
    token = None
    if config_error:
        raise EngineError("Amane 宿主配置非法：请检查地址（非本机地址必须 https）、token 格式，"
                          "并确认已同意“刮削会写入 Amane 元数据库”")
    client = AmaneHostClient(host_config)
    engine = AmaneAggregationEngine(client)

    async def preflight() -> None:
        reason = None
        try:
            state = await client.probe_worker()
        except AmaneHostCallError as exc:
            reason = exc.kind.value
            state = None
        if reason is not None:
            raise EngineError(f"无法连接 Amane 宿主或认证失败（{reason}）")
        if state.paused:
            raise EngineError("Amane 任务 worker 已暂停：请在 Amane 中恢复任务后重试")

    return EngineBundle(engine=ProgressEngine(engine), mode="amane", _closers=(client.aclose,),
                        preflight=preflight, audit=engine.audit_snapshot)


def build_engine(settings: AppSettings, home: Path | None = None) -> EngineBundle:
    settings.validated()
    if settings.metadata_mode == "amane":
        return _amane(settings, home)
    return _builtin(settings)


# ---------------------------------------------------------------- rc3 D01 / D02：来源可用性测试（单来源、低频）

SOURCE_TEST_NUMBER = "FC2-1042815"     # Phase 2 冻结探针集 / 50-ID 回归集中的第一个番号
SOURCE_TEST_MIN_INTERVAL = 60.0        # 同一来源两次测试之间的最短间隔（秒）：不做高频无意义探测
SOURCE_TESTS_FILE = "source_tests.json"

VERDICT_TEXT = {
    "ok": "可正常访问",
    "incomplete": "可访问，但返回数据不完整（缺标题或图片）",
    "not_found": "可访问，但没有该测试作品",
    "restricted": "访问受限（要求浏览器验证 / 被拦截 / 限流 / 熔断；FFCC 不绕过，可换网络或稍后重试）",
    "timeout": "超时",
    "network": "无法连接（网络 / DNS / TLS / 服务器错误）",
    "parse": "解析失败（网站结构可能已变化）",
    "invalid": "返回数据不符合要求",
    "error": "测试未能完成",
}


@dataclass(frozen=True)
class SourceTestResult:
    source_id: str
    verdict: str            # VERDICT_TEXT 的键
    detail: str             # 结构化原因（状态 / 错误类别），不含响应正文
    tested_at: float
    elapsed_ms: float

    @property
    def text(self) -> str:
        return VERDICT_TEXT.get(self.verdict, self.verdict)


def classify_source_result(source_result) -> tuple[str, str]:
    """把一个 ``SourceResult`` 归入用户可读的类别。只看结构化的状态 / 错误类别，不看任何文本。"""
    status = source_result.status.value
    kind = source_result.error_kind.value if source_result.error_kind is not None else ""
    detail = status + (f"/{kind}" if kind else "")
    if status == "success":
        meta = source_result.metadata
        # R5-08：javarchive 按设计从不提供图片（只取番号与标题），有标题即为正常
        no_images_by_design = source_result.source_id in FALLBACK_ONLY_SOURCES
        complete = bool(getattr(meta, "title", None)) and (no_images_by_design or bool(
            getattr(meta, "poster_urls", ()) or getattr(meta, "thumb_urls", ()) or getattr(meta, "fanart_urls", ())))
        return ("ok" if complete else "incomplete"), detail
    if status == "not_found":
        return "not_found", detail
    if status in ("blocked", "rate_limited") or kind == "circuit_open":
        return "restricted", detail
    if kind in ("timeout", "source_deadline"):
        return "timeout", detail
    if status == "network_error":
        return "network", detail
    if status == "parse_error" or kind == "decode_error":
        return "parse", detail
    return "invalid", detail


def default_source_url(source_id: str) -> str:
    try:
        adapter = build_registry().create(source_id)
        return str(getattr(adapter, "default_base_url", "") or getattr(adapter, "base_url", "") or "")
    except Exception:  # noqa: BLE001 - 只用于界面显示
        return ""


async def run_source_test(settings: AppSettings, source_id: str, *, number: str = SOURCE_TEST_NUMBER,
                          engine_factory=None) -> SourceTestResult:
    """只启用 ``source_id`` 一个来源，用现有 Core 引擎（含资源控制 / 熔断 / 超时）查询一个已知番号。"""
    started = time.monotonic()
    by_id = {s.source_id: s for s in settings.sources}
    if source_id not in by_id:
        return SourceTestResult(source_id, "error", "unknown_source", time.time(), 0.0)
    config = AggregationConfig.create(
        sources=[SourceConfig(source_id=s.source_id, enabled=(s.source_id == source_id), base_url=s.base_url,
                              deadline_seconds=settings.source_deadline_seconds) for s in settings.sources],
        max_concurrency=DEFAULT_MAX_CONCURRENCY)
    transport = None
    try:
        if engine_factory is not None:
            engine = engine_factory(config)
        else:
            transport = ChallengeAwareTransport(HttpxTransport())
            engine = MultiSourceEngine(config, build_registry(), transport, governor=SourceResourceGovernor())
        result = await engine.aggregate(number)
        match = next((r for r in result.source_results if r.source_id == source_id), None)
        if match is None:
            verdict, detail = "error", "no_source_result"
        else:
            verdict, detail = classify_source_result(match)
    except Exception as exc:  # noqa: BLE001 - 测试失败只影响本次测试，只记录类名
        verdict, detail = "error", type(exc).__name__
    finally:
        if transport is not None:
            await transport.aclose()
    return SourceTestResult(source_id, verdict, detail, time.time(), (time.monotonic() - started) * 1000)


def load_source_tests(home: Path) -> dict[str, SourceTestResult]:
    try:
        data = json.loads((home / SOURCE_TESTS_FILE).read_text(encoding="utf-8"))
        return {k: SourceTestResult(**v) for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError, TypeError):
        return {}


def record_source_test(home: Path, result: SourceTestResult) -> None:
    tests = load_source_tests(home)
    tests[result.source_id] = result
    home.mkdir(parents=True, exist_ok=True)
    path = home / SOURCE_TESTS_FILE
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({k: asdict(v) for k, v in tests.items()}, ensure_ascii=False, indent=1),
                         encoding="utf-8")
    os.replace(temporary, path)


def seconds_until_retest(home: Path, source_id: str, now: float | None = None) -> float:
    last = load_source_tests(home).get(source_id)
    if last is None:
        return 0.0
    remaining = SOURCE_TEST_MIN_INTERVAL - ((now if now is not None else time.time()) - last.tested_at)
    return max(0.0, remaining)
