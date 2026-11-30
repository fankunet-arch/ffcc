"""FC2 Organizer —— Amane 真实批量集成（Phase 6 / P6-C1）。

依赖方向：``fc2_amane_batch → fc2_organizer → fc2_metadata_core``；不 import ``amane`` 或 ``fc2_amane_adapter``。
设计：``docs/specifications/PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT.md`` + Design-R6 / R6.1 / R6.2（Design Accepted Head 见
``docs/review/V1_GATE_RECORD.md``）。``__all__`` 是原合同 §20.1 的精确集合与顺序。
"""

from fc2_amane_batch.audit import (
    AggregateTerminal,
    AmaneHostAuditSnapshot,
    CancelOutcome,
    CleanupTrigger,
    HostAttemptRecord,
    HostFailureKind,
    SubmissionState,
    TimestampRelation,
)
from fc2_amane_batch.config import (
    DEFAULT_AGGREGATE_DEADLINE_SECONDS,
    DEFAULT_CANCEL_BUDGET_SECONDS,
    DEFAULT_MAX_CONSECUTIVE_POLL_ERRORS,
    DEFAULT_POLL_INTERVAL_SECONDS,
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    MAX_AUDIT_RECORDS,
    MAX_JSON_COLLECTION_ITEMS,
    MAX_JSON_DEPTH,
    MAX_JSON_NODES,
    MAX_RESPONSE_BYTES,
    MAX_RETRY_ROUNDS,
    PLUGIN_SOURCE_ID,
    AmaneHostConfig,
)
from fc2_amane_batch.credential import AmaneHostCredential
from fc2_amane_batch.engine import AmaneAggregationEngine
from fc2_amane_batch.errors import (
    AmaneBatchConfigError,
    AmaneBatchContractError,
    AmaneBatchError,
    AmaneBatchInputError,
    AmaneBatchRetryError,
    AmaneHostCallError,
    AmaneHostPreflightError,
    HostPreflightReason,
    RetryRefusal,
)
from fc2_amane_batch.facade import AmaneBatchIntegration
from fc2_amane_batch.host_client import AmaneHostClient
from fc2_amane_batch.models import AmaneBatchPreview, AmaneBatchRound, AmaneBatchSummary, AmaneRoundCounts

__all__ = [
    # 门面与引擎
    "AmaneBatchIntegration", "AmaneAggregationEngine", "AmaneHostClient",
    # 配置与凭据
    "AmaneHostConfig", "AmaneHostCredential",
    # 结果模型
    "AmaneBatchPreview", "AmaneBatchRound", "AmaneBatchSummary",
    # 运维审计模型
    "AmaneHostAuditSnapshot", "HostAttemptRecord", "HostFailureKind", "CancelOutcome", "SubmissionState", "HostPreflightReason", "RetryRefusal",
    "AmaneRoundCounts", "CleanupTrigger", "AggregateTerminal", "TimestampRelation",
    # 常量
    "PLUGIN_SOURCE_ID", "MAX_RESPONSE_BYTES", "MAX_JSON_DEPTH", "MAX_JSON_NODES", "MAX_JSON_COLLECTION_ITEMS",
    "MAX_AUDIT_RECORDS", "MAX_RETRY_ROUNDS",
    "DEFAULT_REQUEST_TIMEOUT_SECONDS", "DEFAULT_POLL_INTERVAL_SECONDS", "DEFAULT_AGGREGATE_DEADLINE_SECONDS",
    "DEFAULT_CANCEL_BUDGET_SECONDS", "DEFAULT_MAX_CONSECUTIVE_POLL_ERRORS",
    # 错误
    "AmaneBatchError", "AmaneBatchConfigError", "AmaneBatchInputError", "AmaneBatchContractError",
    "AmaneHostCallError", "AmaneHostPreflightError", "AmaneBatchRetryError",
]
