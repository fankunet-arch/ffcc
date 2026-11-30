"""``AmaneHostConfig``（原合同 §8.2）与包常量。不可变、构造即校验、零 I/O。

入口模板：``__post_init__`` = T2（构造校验入口）。没有 verify_tls / proxy / follow_redirects / retries / cookies / headers 旋钮。
"""

import dataclasses
import ipaddress
import math
from urllib.parse import urlsplit

from fc2_metadata_core.aggregation import AggregationConfigError, validate_base_url

from fc2_amane_batch.credential import AmaneHostCredential
from fc2_amane_batch.errors import AmaneBatchConfigError

__all__ = [
    "AmaneHostConfig",
    "PLUGIN_SOURCE_ID",
    "MAX_RESPONSE_BYTES",
    "MAX_JSON_DEPTH",
    "MAX_JSON_NODES",
    "MAX_JSON_COLLECTION_ITEMS",
    "MAX_AUDIT_RECORDS",
    "MAX_RETRY_ROUNDS",
    "DEFAULT_REQUEST_TIMEOUT_SECONDS",
    "DEFAULT_POLL_INTERVAL_SECONDS",
    "DEFAULT_AGGREGATE_DEADLINE_SECONDS",
    "DEFAULT_CANCEL_BUDGET_SECONDS",
    "DEFAULT_MAX_CONSECUTIVE_POLL_ERRORS",
]

PLUGIN_SOURCE_ID = "ffcc.fc2-metadata"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_JSON_DEPTH = 32
MAX_JSON_NODES = 200_000
MAX_JSON_COLLECTION_ITEMS = 20_000
MAX_AUDIT_RECORDS = 20_000
MAX_RETRY_ROUNDS = 16
DEFAULT_REQUEST_TIMEOUT_SECONDS = 15.0
DEFAULT_POLL_INTERVAL_SECONDS = 0.5
DEFAULT_AGGREGATE_DEADLINE_SECONDS = 300.0
DEFAULT_CANCEL_BUDGET_SECONDS = 10.0
DEFAULT_MAX_CONSECUTIVE_POLL_ERRORS = 3

_LOOPBACK_NAMES = ("localhost",)
_RANGES = (
    ("request_timeout_seconds", 0.0, False, 120.0),
    ("poll_interval_seconds", 0.05, True, 10.0),
    ("aggregate_deadline_seconds", 1.0, True, 3600.0),
    ("cancel_budget_seconds", 0.5, True, 60.0),
)


def _is_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _is_loopback(host):
    if host in _LOOPBACK_NAMES:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback


@dataclasses.dataclass(frozen=True, slots=True)
class AmaneHostConfig:
    base_url: str
    credential: "AmaneHostCredential | None"
    request_timeout_seconds: float = DEFAULT_REQUEST_TIMEOUT_SECONDS
    poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS
    aggregate_deadline_seconds: float = DEFAULT_AGGREGATE_DEADLINE_SECONDS
    cancel_budget_seconds: float = DEFAULT_CANCEL_BUDGET_SECONDS
    max_consecutive_poll_errors: int = DEFAULT_MAX_CONSECUTIVE_POLL_ERRORS
    acknowledge_host_metadata_writes: bool = False

    def __post_init__(self):
        try:
            return self._validate()
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    def _validate(self):
        problem = _problem(self)
        if problem:
            raise AmaneBatchConfigError("invalid amane host configuration")
        base = self.base_url
        if base.endswith("/"):
            base = base[:-1]
        object.__setattr__(self, "base_url", base)


def _problem(config):
    """纯谓词：返回 True 表示配置非法。不在异常文本中回显任何值。"""
    if type(config.base_url) is not str or not config.base_url:
        return True
    url_bad = False
    try:
        validate_base_url(config.base_url)
    except AggregationConfigError:
        url_bad = True
    if url_bad:
        return True
    parts = urlsplit(config.base_url)
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username or parts.password:
        return True
    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    if scheme == "http":
        if not _is_loopback(host):
            return True
    elif scheme != "https":
        return True
    if not (config.credential is None or (type(config.credential) is AmaneHostCredential and config.credential._usable())):
        return True  # 非法令牌产生的空凭据在这里被拒绝（R6.3 §6）
    values = (config.request_timeout_seconds, config.poll_interval_seconds, config.aggregate_deadline_seconds,
              config.cancel_budget_seconds)
    for value, (_name, low, inclusive, high) in zip(values, _RANGES):
        if not _is_number(value) or value > high or value < low or (not inclusive and value == low):
            return True
    if type(config.max_consecutive_poll_errors) is not int or not 1 <= config.max_consecutive_poll_errors <= 10:
        return True
    if config.acknowledge_host_metadata_writes is not True:
        return True
    return False
