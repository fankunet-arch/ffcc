"""错误层次（原合同 §20.2）。全部消息为固定字面量：不含 URL、宿主文本、令牌或任务 id。

构造器遵循入口模板 E-INIT（原合同 §10.5）：``super().__init__(<字面量>)``，其后只允许 ``self.<属性> = <形参>``。
"""

import enum

__all__ = [
    "AmaneBatchError",
    "AmaneBatchConfigError",
    "AmaneBatchInputError",
    "AmaneBatchContractError",
    "AmaneHostCallError",
    "AmaneHostPreflightError",
    "AmaneBatchRetryError",
    "HostPreflightReason",
    "RetryRefusal",
]


class HostPreflightReason(enum.Enum):
    AUTH_REJECTED = "auth_rejected"
    HOST_UNREACHABLE = "host_unreachable"
    WORKER_PAUSED = "worker_paused"
    PROTOCOL_MISMATCH = "protocol_mismatch"


class RetryRefusal(enum.Enum):
    FOREIGN_PREVIEW = "foreign_preview"
    NO_RETRYABLE_ITEMS = "no_retryable_items"
    ROUND_LIMIT = "round_limit"


class AmaneBatchError(Exception):
    """P6 包的错误基类。"""


class AmaneBatchConfigError(AmaneBatchError, ValueError):
    """构造参数非法（base_url / 数值范围 / 凭据格式 / 未确认写入 / 运行时版本）。"""


class AmaneBatchInputError(AmaneBatchError, ValueError):
    """门面输入类型非法。"""


class AmaneBatchContractError(AmaneBatchError, RuntimeError):
    """P6 内部不变量被破坏（缺陷，不是外部失败）。"""


class AmaneHostCallError(AmaneBatchError):
    """client 单次调用失败；只有结构化属性 ``.kind``（``HostFailureKind``）。"""

    def __init__(self, kind):
        super().__init__("amane host call failed")
        self.kind = kind


class AmaneHostPreflightError(AmaneBatchError):
    """整批前置条件失败；只有结构化属性 ``.reason``（``HostPreflightReason``）。"""

    def __init__(self, reason):
        super().__init__("amane host preflight failed")
        self.reason = reason


class AmaneBatchRetryError(AmaneBatchError, ValueError):
    """``retry_failed`` 被拒绝；只有结构化属性 ``.reason``（``RetryRefusal``）。"""

    def __init__(self, reason):
        super().__init__("amane batch retry refused")
        self.reason = reason
