"""Host → Core 桥（原合同 §11 / §12；私有）。

前两段（``map_host_result`` 及其 ``is_clean_http_url`` / ``PLUGIN_SOURCE_ID``，以及 ``done_result_precheck``）逐字取自原合同的
gate 代码块；``tests/amane_batch/test_amane_batch_verbatim.py`` 以 AST 比对守卫逐字一致。两个函数对任何输入都不抛出异常。
"""

import datetime

from urllib.parse import urlsplit

PLUGIN_SOURCE_ID = "ffcc.fc2-metadata"


def is_clean_http_url(value):
    """P5 I22（adapters/amane/fc2_amane_adapter/_outcome.py）的同义判定：带 host 的绝对 http(s) URL；无控制字符、无首尾空白。只判定，不改写。"""
    if not isinstance(value, str) or not value or value != value.strip():
        return False
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        return False
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(host)


def map_host_result(task, metadata_response, canonical, normalize):
    """第 11.2 节的唯一映射入口。返回 ("OK", fields, dropped_url_count) 或 ("FAIL", HostFailureKind 名, 0)；任何输入都不得抛出异常。
    task：GET /api/tasks/{id} 的 JSON（已通过 HostTask 严格 reader，status 为 done）；
    metadata_response：GET /api/metadata/{id} 的 JSON `.metadata`（已通过 JSON 结构预扫描）；
    normalize(str) -> canonical | None（Core normalize_fc2_number 的包装；只对 str 调用）。"""
    def fail(kind):
        return ("FAIL", kind, 0)

    def is_int(x):                                   # int 且排除 bool
        return type(x) is int

    def is_str_list(x):
        return isinstance(x, list) and all(isinstance(i, str) for i in x)

    # 1. 任务终态与 result 有效性
    if not isinstance(task, dict):
        return fail("RESULT_INVALID")
    if task.get("status") == "failed":
        return fail("TASK_FAILED")
    result = task.get("result")
    if not (task.get("status") == "done" and isinstance(result, dict) and is_int(result.get("metadata_id")) and result["metadata_id"] >= 1
            and isinstance(result.get("field_sources"), dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in result["field_sources"].items())
            and isinstance(result.get("failed_sites"), list)):
        return fail("RESULT_INVALID")
    # 2. 任务侧归属（必要条件）
    fs = result["field_sources"]
    if not (fs and "title" in fs and all(v == PLUGIN_SOURCE_ID for v in fs.values())):
        return fail("ATTRIBUTION_FOREIGN")
    # 3. HostMetadata 外层结构（先于任何字段解引用）
    md = metadata_response
    if not (isinstance(md, dict) and is_int(md.get("id")) and isinstance(md.get("number"), str) and isinstance(md.get("raw"), dict)):
        return fail("SCHEMA_INVALID")
    raw = md["raw"]
    # 4. 严格 raw 来源键集合
    if set(raw.keys()) != {PLUGIN_SOURCE_ID}:
        return fail("ATTRIBUTION_FOREIGN")
    # 5. 严格 PluginRaw 结构（此后才允许读取其字段）
    pr = raw[PLUGIN_SOURCE_ID]
    if not isinstance(pr, dict):
        return fail("METADATA_CONTRACT")
    if not isinstance(pr.get("number"), str):
        return fail("METADATA_CONTRACT")
    for key in ("title", "studio", "publisher", "release", "plot"):
        if key not in pr or not (pr[key] is None or isinstance(pr[key], str)):
            return fail("METADATA_CONTRACT")
    if "runtime" not in pr or not (pr["runtime"] is None or (is_int(pr["runtime"]) and pr["runtime"] >= 0)):
        return fail("METADATA_CONTRACT")
    for key in ("tags", "poster_urls", "thumb_urls", "extrafanart"):
        if key not in pr or not is_str_list(pr[key]):
            return fail("METADATA_CONTRACT")
    actors = pr.get("actors")
    if not isinstance(actors, list):
        return fail("METADATA_CONTRACT")
    names = []
    for item in actors:
        name = item if isinstance(item, str) else (item.get("name") if isinstance(item, dict) else None)
        if not (isinstance(name, str) and name.strip()):
            return fail("METADATA_CONTRACT")
        names.append(name)
    # 6. 号等价：持久化号与 raw 内号都必须被识别且等于请求的 canonical（只对 str 调用 normalize）
    if normalize(md["number"]) != canonical or normalize(pr["number"]) != canonical:
        return fail("METADATA_NUMBER_MISMATCH")
    # 7. 确定性映射：URL 卫生（P5 I22）只删除不合规项，保序、不改写、不去重；被删数量精确计入 dropped_url_count
    dropped = 0
    cleaned = {}
    for key in ("poster_urls", "thumb_urls", "extrafanart"):
        kept = [u for u in pr[key] if is_clean_http_url(u)]
        dropped += len(pr[key]) - len(kept)
        cleaned[key] = kept
    fields = {"number": canonical, "title": pr["title"], "studio": pr["studio"], "publisher": pr["publisher"], "release": pr["release"],
              "plot": pr["plot"], "runtime": pr["runtime"], "actors": names, "tags": list(pr["tags"]),
              "poster_urls": cleaned["poster_urls"], "thumb_urls": cleaned["thumb_urls"], "extrafanart": cleaned["extrafanart"]}
    # 8. 最低成功
    if not (isinstance(fields["title"], str) and fields["title"].strip()):
        return fail("METADATA_BELOW_MINIMUM")
    return ("OK", fields, dropped)


def done_result_precheck(task):
    """第 9.4 节第 1、2 步（谓词与 map_host_result 第 1、2 步逐字相同；与 gate:map_host_result 在同一命名空间执行，共享 PLUGIN_SOURCE_ID）。
    -> ("OK", metadata_id) | ("FAIL", "RESULT_INVALID" | "ATTRIBUTION_FOREIGN" | "TASK_FAILED")。任何输入都不得抛出异常。
    Metadata 请求的路径只能由这里返回的 metadata_id 经固定模板构造。"""
    if not isinstance(task, dict):
        return ("FAIL", "RESULT_INVALID")
    if task.get("status") == "failed":
        return ("FAIL", "TASK_FAILED")
    result = task.get("result")
    if not (task.get("status") == "done" and isinstance(result, dict) and type(result.get("metadata_id")) is int and result["metadata_id"] >= 1
            and isinstance(result.get("field_sources"), dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in result["field_sources"].items())
            and isinstance(result.get("failed_sites"), list)):
        return ("FAIL", "RESULT_INVALID")
    fs = result["field_sources"]
    if not (fs and "title" in fs and all(v == PLUGIN_SOURCE_ID for v in fs.values())):
        return ("FAIL", "ATTRIBUTION_FOREIGN")
    return ("OK", result["metadata_id"])


# ======================================================================================================================
# 以上两段逐字取自原合同 §11.2 的 gate:map_host_result 与 §9.4 的 gate:done_result_precheck（唯一规范）。
# 以下为 §12.1 失败映射、Core 结果构造与 §11.3.4 的 timestamp_relation。
# ======================================================================================================================

from fc2_metadata_core.aggregation import AggregateStatus, AggregationResult  # noqa: E402
from fc2_metadata_core.models import NormalizedMetadata  # noqa: E402
from fc2_metadata_core.models.source_result import SourceErrorKind, SourceResult, SourceStatus  # noqa: E402
from fc2_metadata_core.normalize import normalize_fc2_number  # noqa: E402

from fc2_amane_batch.audit import HostFailureKind, TimestampRelation  # noqa: E402

_FAILURE_MAP = (
    (HostFailureKind.HOST_TIMEOUT, SourceStatus.NETWORK_ERROR, SourceErrorKind.TIMEOUT),
    (HostFailureKind.HOST_CONNECTION, SourceStatus.NETWORK_ERROR, SourceErrorKind.CONNECTION_ERROR),
    (HostFailureKind.HOST_NETWORK, SourceStatus.NETWORK_ERROR, SourceErrorKind.NETWORK_ERROR),
    (HostFailureKind.HOST_AUTH_REJECTED, SourceStatus.BLOCKED, SourceErrorKind.BLOCKED),
    (HostFailureKind.HOST_RATE_LIMITED, SourceStatus.RATE_LIMITED, SourceErrorKind.RATE_LIMITED),
    (HostFailureKind.HOST_SERVER_ERROR, SourceStatus.INVALID_RESPONSE, SourceErrorKind.HTTP_SERVER_ERROR),
    (HostFailureKind.HOST_HTTP_UNEXPECTED, SourceStatus.INVALID_RESPONSE, SourceErrorKind.INVALID_RESPONSE),
    (HostFailureKind.HOST_RESPONSE_TOO_LARGE, SourceStatus.INVALID_RESPONSE, SourceErrorKind.RESPONSE_TOO_LARGE),
    (HostFailureKind.HOST_RESPONSE_TOO_COMPLEX, SourceStatus.INVALID_RESPONSE, SourceErrorKind.INVALID_RESPONSE),
    (HostFailureKind.HOST_SCHEMA_INVALID, SourceStatus.INVALID_RESPONSE, SourceErrorKind.INVALID_RESPONSE),
    (HostFailureKind.HOST_TASK_VANISHED, SourceStatus.INVALID_RESPONSE, SourceErrorKind.INVALID_RESPONSE),
    (HostFailureKind.HOST_TASK_FAILED, SourceStatus.INVALID_RESPONSE, SourceErrorKind.ADAPTER_EXCEPTION),
    (HostFailureKind.HOST_DEADLINE, SourceStatus.NETWORK_ERROR, SourceErrorKind.SOURCE_DEADLINE),
    (HostFailureKind.HOST_RESULT_INVALID, SourceStatus.INVALID_RESPONSE, SourceErrorKind.RESULT_CONTRACT_MISMATCH),
    (HostFailureKind.HOST_ATTRIBUTION_FOREIGN, SourceStatus.INVALID_RESPONSE, SourceErrorKind.RESULT_CONTRACT_MISMATCH),
    (HostFailureKind.HOST_METADATA_MISSING, SourceStatus.INVALID_RESPONSE, SourceErrorKind.RESULT_CONTRACT_MISMATCH),
    (HostFailureKind.HOST_METADATA_NUMBER_MISMATCH, SourceStatus.INVALID_RESPONSE, SourceErrorKind.RESULT_CONTRACT_MISMATCH),
    (HostFailureKind.HOST_METADATA_CONTRACT, SourceStatus.INVALID_RESPONSE, SourceErrorKind.RESULT_CONTRACT_MISMATCH),
    (HostFailureKind.HOST_METADATA_BELOW_MINIMUM, SourceStatus.INVALID_RESPONSE, SourceErrorKind.RESULT_CONTRACT_MISMATCH),
)
_FIELD_ORDER = ("number", "title", "studio", "publisher", "release", "plot", "runtime", "actors", "tags",
                "poster_urls", "thumb_urls", "extrafanart")


def failure_pair(kind):
    for member, status, error_kind in _FAILURE_MAP:
        if member is kind:
            return status, error_kind
    return None


def kind_by_name(name):
    """map_host_result / done_result_precheck 的失败名（无 HOST_ 前缀）→ HostFailureKind。"""
    for member in HostFailureKind:
        if member.name == "HOST_" + name:
            return member
    return None


def normalize_text(text):
    return normalize_fc2_number(text).canonical


def failed_result(number, kind, elapsed_ms):
    status, error_kind = failure_pair(kind)
    source = SourceResult(source_id=PLUGIN_SOURCE_ID, status=status, metadata=None, elapsed_ms=elapsed_ms,
                          error_kind=error_kind, error_detail="amane host: " + kind.value)
    return AggregationResult(number=number, status=AggregateStatus.FAILED, metadata=None, source_results=(source,),
                             contributing_source_ids=(), conflicts=(), disabled_source_ids=(), elapsed_ms=elapsed_ms,
                             source_execution_traces=())


def build_metadata(fields):
    """``map_host_result`` 的 OK 字段 → ``NormalizedMetadata``（原合同 §11.4）；Core 拒绝 ⇒ ``None``。"""
    sources = {}
    for name in _FIELD_ORDER:
        value = fields[name]
        if value is not None and value != [] and value != "":
            sources[name] = (PLUGIN_SOURCE_ID,)
    metadata = None
    try:
        metadata = NormalizedMetadata(
            number=fields["number"], title=fields["title"], studio=fields["studio"], publisher=fields["publisher"],
            release=fields["release"], runtime=fields["runtime"], actors=tuple(fields["actors"]),
            tags=tuple(fields["tags"]), plot=fields["plot"], poster_urls=tuple(fields["poster_urls"]),
            thumb_urls=tuple(fields["thumb_urls"]), fanart_urls=(), extrafanart=tuple(fields["extrafanart"]),
            source_urls=(), external_ids={}, field_sources=sources)
    except (ValueError, TypeError):
        metadata = None
    return metadata


def success_result(number, metadata, elapsed_ms):
    source = SourceResult(source_id=PLUGIN_SOURCE_ID, status=SourceStatus.SUCCESS, metadata=metadata,
                          elapsed_ms=elapsed_ms)
    return AggregationResult(number=number, status=AggregateStatus.SUCCESS, metadata=metadata, source_results=(source,),
                             contributing_source_ids=(PLUGIN_SOURCE_ID,), conflicts=(), disabled_source_ids=(),
                             elapsed_ms=elapsed_ms, source_execution_traces=())


def _parse_timestamp(text):
    """``(datetime, 是否带时区, 小数位数)`` 或 ``None``。"""
    if type(text) is not str or not text:
        return None
    value = None
    try:
        value = datetime.datetime.fromisoformat(text)
    except ValueError:
        value = None
    if value is None:
        return None
    fraction = 0
    if "." in text:
        tail = text.split(".", 1)[1]
        while fraction < len(tail) and tail[fraction].isdigit():
            fraction += 1
    return value, value.tzinfo is not None, fraction


def timestamp_relation(finished_at, updated_at):
    """原合同 §11.3.4：只由两个时间戳字符串决定（CASE A–D）；不推断事件先后。"""
    finished = _parse_timestamp(finished_at)
    updated = _parse_timestamp(updated_at)
    if finished is None or updated is None or finished[1] != updated[1] or finished[2] != updated[2]:
        return TimestampRelation.INDETERMINATE
    if updated[0] > finished[0]:
        return TimestampRelation.UPDATED_AFTER_FINISHED
    return TimestampRelation.UPDATED_NOT_AFTER_FINISHED
