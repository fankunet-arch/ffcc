"""元数据引擎工厂：进程内 Core 多来源引擎（``builtin``）或 Amane 宿主引擎（``amane``，P6 ``AmaneAggregationEngine``）。

两者都满足 Phase 3 ``AggregationEngine`` 协议（``async aggregate(number) -> AggregationResult``），由同一个 P4
``BatchOrchestrator`` 调度；本模块不调度、不重试、不并发——这些只属于 P4 / Phase 3 ``BatchScheduler``。
``ProgressEngine`` 只做计数（供界面显示元数据阶段进度），不改变结果、异常或取消语义。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from fc2_metadata_core.aggregation import DEFAULT_MAX_CONCURRENCY, AggregationConfig, MultiSourceEngine, SourceConfig
from fc2_metadata_core.http.httpx_client import HttpxTransport
from fc2_metadata_core.resource_control import SourceResourceGovernor
from fc2_metadata_core.sources.adapters import build_default_registry

from fc2_organizer_app.settings import AppSettings, SettingsError, read_token

__all__ = ["EngineError", "ProgressEngine", "EngineBundle", "build_engine"]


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


@dataclass
class EngineBundle:
    engine: ProgressEngine
    mode: str
    _closers: tuple[Callable[[], Awaitable[object]], ...]
    preflight: Callable[[], Awaitable[None]] | None = None
    audit: Callable[[], object] | None = None

    async def aclose(self) -> None:
        for close in self._closers:
            await close()


def _builtin(settings: AppSettings) -> EngineBundle:
    config = AggregationConfig.create(
        sources=[
            SourceConfig(source_id=s.source_id, enabled=s.enabled, base_url=s.base_url,
                         deadline_seconds=settings.source_deadline_seconds)
            for s in settings.sources
        ],
        max_concurrency=DEFAULT_MAX_CONCURRENCY,
    )
    transport = HttpxTransport()
    engine = MultiSourceEngine(config, build_default_registry(), transport, governor=SourceResourceGovernor())
    return EngineBundle(engine=ProgressEngine(engine), mode="builtin", _closers=(transport.aclose,))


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
