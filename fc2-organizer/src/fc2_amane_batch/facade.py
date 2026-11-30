"""``AmaneBatchIntegration``（原合同 §9.5、§13.3、§20.4）：扫描 + 预览 + 失败子集重试 + 汇总 + 审计。

调用顺序（冻结）：本地输入校验 → 一次只读 worker preflight → P4 ``BatchOrchestrator.preview``。门面不直接调用
``engine.aggregate``、不并发、不加锁；P4 busy 拒绝原样传播。门面只拥有自己创建的 ``AmaneHostClient``；``image_client``
属于调用方。Phase 6 不执行任何文件整理（§19）。
"""

from fc2_organizer.discovery import DiscoveredMediaItem, DiscoveryPolicy, discover_media
from fc2_organizer.images import ImageAcquisitionPolicy
from fc2_organizer.orchestration import BatchOrchestrator, OrchestrationConfig
from fc2_organizer.planning import OutputPolicy

from fc2_amane_batch.audit import HostFailureKind
from fc2_amane_batch.config import MAX_RETRY_ROUNDS, AmaneHostConfig
from fc2_amane_batch.engine import AmaneAggregationEngine
from fc2_amane_batch.errors import (
    AmaneBatchConfigError,
    AmaneBatchContractError,
    AmaneBatchInputError,
    AmaneBatchRetryError,
    AmaneHostCallError,
    AmaneHostPreflightError,
    HostPreflightReason,
    RetryRefusal,
)
from fc2_amane_batch.host_client import AmaneHostClient
from fc2_amane_batch.models import AmaneBatchPreview, AmaneBatchRound

__all__ = ["AmaneBatchIntegration"]


def _preflight_reason(kind):
    if kind is HostFailureKind.HOST_AUTH_REJECTED:
        return HostPreflightReason.AUTH_REJECTED
    if kind in (HostFailureKind.HOST_TIMEOUT, HostFailureKind.HOST_CONNECTION, HostFailureKind.HOST_NETWORK):
        return HostPreflightReason.HOST_UNREACHABLE
    return HostPreflightReason.PROTOCOL_MISMATCH


class AmaneBatchIntegration:
    __slots__ = ("_client", "_engine", "_orchestrator", "_closed")

    def __init__(self, host, image_client, library_root, *, output_policy=None, image_policy=None, config=None):
        try:
            return self._init(host, image_client, library_root, output_policy=output_policy,
                              image_policy=image_policy, config=config)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def preview(self, items):
        try:
            return await self._preview(items)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def preview_root(self, media_root, policy=None):
        try:
            return await self._preview_root(media_root, policy)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def retry_failed(self, previous):
        try:
            return await self._retry_failed(previous)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    def audit_snapshot(self):
        try:
            return self._audit_snapshot()
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def aclose(self):
        try:
            return await self._aclose()
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def __aenter__(self):
        try:
            return await self._aenter()
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def __aexit__(self, exc_type, exc, tb):
        try:
            return await self._aexit(exc_type, exc, tb)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    # ------------------------------------------------------------------ implementation
    def _init(self, host, image_client, library_root, *, output_policy, image_policy, config):
        if type(host) is not AmaneHostConfig:
            raise AmaneBatchConfigError("host must be an AmaneHostConfig")
        if config is None:
            config = OrchestrationConfig()
        if output_policy is not None and type(output_policy) is not OutputPolicy:
            raise AmaneBatchConfigError("output_policy must be None or an OutputPolicy")
        if image_policy is not None and type(image_policy) is not ImageAcquisitionPolicy:
            raise AmaneBatchConfigError("image_policy must be None or an ImageAcquisitionPolicy")
        client = AmaneHostClient(host)
        engine = AmaneAggregationEngine(client)
        self._orchestrator = BatchOrchestrator(engine, image_client, library_root, output_policy=output_policy,
                                               image_policy=image_policy, config=config)
        self._client = client
        self._engine = engine
        self._closed = False

    def _check_open(self):
        if self._closed:
            raise AmaneBatchContractError("amane batch integration is closed")

    async def _preflight(self):
        state = None
        reason = None
        try:
            state = await self._client._probe_worker()
        except AmaneHostCallError as error:
            reason = _preflight_reason(error.kind)
        if reason is None and state.paused:
            reason = HostPreflightReason.WORKER_PAUSED
        if reason is not None:
            raise AmaneHostPreflightError(reason)

    @staticmethod
    def _check_items(items):
        if type(items) not in (list, tuple) or any(type(item) is not DiscoveredMediaItem for item in items):
            raise AmaneBatchInputError("items must be a list or tuple of DiscoveredMediaItem")
        return tuple(items)

    async def _preview(self, items):
        self._check_open()
        snapshot = self._check_items(items)
        await self._preflight()
        result = await self._orchestrator.preview(list(snapshot))
        return AmaneBatchPreview(snapshot, (), (AmaneBatchRound(0, tuple(range(len(snapshot))), result),))

    async def _preview_root(self, media_root, policy):
        self._check_open()
        if policy is not None and type(policy) is not DiscoveryPolicy:
            raise AmaneBatchInputError("policy must be None or a DiscoveryPolicy")
        if type(media_root) is not str or not media_root:
            raise AmaneBatchInputError("media_root must be a non-empty str")
        await self._preflight()
        discovery = discover_media(media_root, policy)
        snapshot = tuple(discovery.items)
        result = await self._orchestrator.preview(list(snapshot))
        return AmaneBatchPreview(snapshot, tuple(discovery.issues),
                                 (AmaneBatchRound(0, tuple(range(len(snapshot))), result),))

    async def _retry_failed(self, previous):
        self._check_open()
        refusal = None
        orchestrator = self._orchestrator
        if type(previous) is not AmaneBatchPreview:
            refusal = RetryRefusal.FOREIGN_PREVIEW
        else:
            latest = previous.rounds[-1].preview
            if (latest.library_root != orchestrator.library_root or latest.output_policy != orchestrator.output_policy
                    or latest.image_policy != orchestrator.image_policy):
                refusal = RetryRefusal.FOREIGN_PREVIEW
        subset = ()
        if refusal is None:
            subset = previous.retryable_indices
            if not subset:
                refusal = RetryRefusal.NO_RETRYABLE_ITEMS
            elif len(previous.rounds) + 1 > MAX_RETRY_ROUNDS:
                refusal = RetryRefusal.ROUND_LIMIT
        if refusal is not None:
            raise AmaneBatchRetryError(refusal)
        await self._preflight()
        result = await orchestrator.preview([previous.items[index] for index in subset])
        generation = len(previous.rounds)
        return AmaneBatchPreview(previous.items, previous.discovery_issues,
                                 previous.rounds + (AmaneBatchRound(generation, subset, result),))

    def _audit_snapshot(self):
        return self._engine.audit_snapshot()

    async def _aclose(self):
        self._closed = True
        await self._client.aclose()
        return None

    async def _aenter(self):
        self._check_open()
        return self

    async def _aexit(self, exc_type, exc, tb):
        await self._aclose()
        return None
