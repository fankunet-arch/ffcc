"""``AmaneAggregationEngine``（原合同 §20.3）：Amane-backed Phase 3 ``AggregationEngine``，注入 P4 ``BatchOrchestrator``。

``aggregate`` 的契约：成功 → SUCCESS；宿主侧失败 → 返回 FAILED（不抛）；非规范号 → ``InvalidCanonicalNumberInputError``（零网络、
无记录）；P6 缺陷 → 有界清理后 ``AmaneBatchContractError``；``CancelledError`` → 有界清理后抛出同类型新实例（C5c）；
致命 ``BaseException`` → 零 I/O、不写记录、置 ``poisoned``、原对象原样传播（R6.1 §6）。engine 不关闭传入的 client。
"""

import asyncio
import itertools

from fc2_metadata_core.sources.base import require_canonical_number

from fc2_amane_batch import _lifecycle
from fc2_amane_batch.audit import AggregateTerminal, CancelOutcome, CleanupTrigger, _AuditLedger
from fc2_amane_batch.errors import AmaneBatchConfigError, AmaneBatchContractError
from fc2_amane_batch.host_client import AmaneHostClient

__all__ = ["AmaneAggregationEngine"]

# R6.2 §3（G0D-03）：包内唯一的模块级可变对象；只在 _init 中以 next() 读取一次。
_ENGINE_INDEX = itertools.count(1)


class AmaneAggregationEngine:
    __slots__ = ("_client", "_config", "_ledger", "_poisoned")

    def __init__(self, client):
        try:
            return self._init(client)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def aggregate(self, number):
        try:
            return await self._aggregate(number)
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

    # ------------------------------------------------------------------ implementation
    def _init(self, client):
        if type(client) is not AmaneHostClient:
            raise AmaneBatchConfigError("client must be an AmaneHostClient")
        self._client = client
        self._config = client._config
        self._ledger = _AuditLedger(next(_ENGINE_INDEX))
        self._poisoned = False

    def _audit_snapshot(self):
        return self._ledger.snapshot(self._poisoned)

    async def _aggregate(self, number):
        if self._poisoned:
            raise AmaneBatchContractError("amane aggregation engine is unusable after a fatal exception")
        canonical = require_canonical_number(number)
        seq, attempt_id, begin_event = self._ledger.begin()
        st = _lifecycle._Attempt(seq, attempt_id, begin_event, canonical, asyncio.get_running_loop().time())
        result = None
        cancelled = False
        internal = False
        try:
            result = await _lifecycle.run(self, st)
        except asyncio.CancelledError:
            cancelled = True
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            self._poisoned = True
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise
        except Exception:
            internal = True
        if cancelled:
            if not st.done:
                cancel, _interrupted = await _lifecycle.cleanup(self, st)
                _lifecycle.finish(self, st, CleanupTrigger.CALLER_CANCEL, cancel, AggregateTerminal.CANCELLED, None)
            raise asyncio.CancelledError()
        if internal:
            if not st.done:
                cancel, interrupted = await _lifecycle.cleanup(self, st)
                if interrupted:
                    _lifecycle.finish(self, st, CleanupTrigger.CALLER_CANCEL, CancelOutcome.UNCERTAIN_CLEANUP_INTERRUPTED,
                                      AggregateTerminal.CANCELLED, None)
                    raise asyncio.CancelledError()
                _lifecycle.finish(self, st, CleanupTrigger.INTERNAL_ERROR, cancel, AggregateTerminal.RAISED, None)
            raise AmaneBatchContractError("internal error in amane aggregation engine")
        return result
