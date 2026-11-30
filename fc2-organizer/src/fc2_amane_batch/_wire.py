"""宿主响应的有界严格解析（原合同 §8.4 / §8.5）与固定路径模板（§9.4）。私有模块；全部函数为纯函数，不抛异常（返回封闭结果）。

* ``prescan(data)``：迭代式 JSON 结构预扫描（深度 / 节点 / 单集合项数三个上限），O(B) 时间、O(MAX_JSON_DEPTH) 栈，不递归、
  不物化子串；对非法 JSON 只保证在 O(B) 内终止，随后由 ``json.loads`` 拒绝。
* ``decode(data)``：预扫描通过后严格解析（拒绝 NaN / Infinity）。``JSONDecodeError`` 只在本函数内被捕获并分类，
  不离开本函数（C5b）。
* 严格 reader：字段分为“必需非空 / 必需可空 / 可选”，用 ``in`` 判断键存在，不把缺失与 null 合并（R5-R3-04）；
  只返回下游需要的最小字段集合（展示列、``files`` 等宿主路径一律不保留）。
"""

import dataclasses
import json
import re

from fc2_amane_batch.audit import HostFailureKind
from fc2_amane_batch.config import MAX_JSON_COLLECTION_ITEMS, MAX_JSON_DEPTH, MAX_JSON_NODES

TASKS_PATH = "/api/tasks"
TASKS_BATCH_PATH = "/api/tasks/batch"
TASKS_WORKER_PATH = "/api/tasks/worker"
TASK_STATUSES = ("queued", "running", "done", "failed")

_TOKEN = re.compile(rb'[ \t\r\n]*+(?:(?P<s>[{}\[\],:])|(?P<q>"(?:[^"\\]++|\\.)*+")|(?P<v>[^ \t\r\n{}\[\],:"]++))', re.S)


@dataclasses.dataclass(frozen=True, slots=True)
class HostTask:
    id: int
    type: str
    status: str
    payload: dict
    result: "dict | None"
    finished_at: "str | None"


@dataclasses.dataclass(frozen=True, slots=True)
class HostBatchCancelResult:
    affected: int
    skipped: int
    missing: int


@dataclasses.dataclass(frozen=True, slots=True)
class HostMetadata:
    id: int
    number: str
    raw: dict
    title: "str | None"
    title_present: bool
    updated_at: "str | None"


@dataclasses.dataclass(frozen=True, slots=True)
class HostWorkerState:
    paused: bool


def _positive_int(value):
    return type(value) is int and value >= 1


def task_path(task_id):
    """``/api/tasks/<已验证的 int>``；非法 id ⇒ ``None``（调用方不构造请求）。"""
    if not _positive_int(task_id):
        return None
    return "/api/tasks/%d" % task_id


def metadata_path(metadata_id):
    if not _positive_int(metadata_id):
        return None
    return "/api/metadata/%d" % metadata_id


def prescan(data):
    """True = 结构在上限之内（或语法非法、交给 json.loads 拒绝）；False = 超过任一结构上限。"""
    stack = []       # 每层：[是否对象, 已计项数, 期待键]
    nodes = 0
    position = 0
    size = len(data)
    match = _TOKEN.match
    while position < size:
        found = match(data, position)
        if found is None:
            return True
        position = found.end()
        symbol = found.group("s")
        if symbol is not None:
            if symbol in (b"{", b"["):
                if stack and not stack[-1][0]:
                    stack[-1][1] += 1
                    if stack[-1][1] > MAX_JSON_COLLECTION_ITEMS:
                        return False
                nodes += 1
                if nodes > MAX_JSON_NODES or len(stack) + 1 > MAX_JSON_DEPTH:
                    return False
                stack.append([symbol == b"{", 0, symbol == b"{"])
            elif symbol in (b"}", b"]"):
                if stack:
                    stack.pop()
            elif symbol == b"," and stack and stack[-1][0]:
                stack[-1][2] = True
            continue
        nodes += 1
        if nodes > MAX_JSON_NODES:
            return False
        if stack:
            top = stack[-1]
            if top[0]:
                if top[2] and found.group("q") is not None:
                    top[1] += 1
                    top[2] = False
            else:
                top[1] += 1
            if top[1] > MAX_JSON_COLLECTION_ITEMS:
                return False
        elif found.group("v") is None and found.group("q") is None:
            return True
    return True


def _reject_constant(_name):
    raise ValueError("non-finite JSON constant")


def decode(data):
    """``(None, obj)`` 或 ``(HostFailureKind, None)``。结构超限在 ``json.loads`` 之前拒绝。"""
    # G1-02：json.loads(bytes) 会自动识别 UTF-16 / UTF-32，使按 UTF-8 字节做的结构预扫描失效。先严格按 UTF-8 解码，
    # 预扫描与解析作用于同一份 UTF-8 内容（字节与其解码文本一一对应）。
    text = None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None:
        return HostFailureKind.HOST_SCHEMA_INVALID, None
    if not prescan(data):
        return HostFailureKind.HOST_RESPONSE_TOO_COMPLEX, None
    kind = None
    obj = None
    try:
        obj = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError, UnicodeError):
        kind = HostFailureKind.HOST_SCHEMA_INVALID
    if kind is not None:
        return kind, None
    return None, obj


def read_task(obj, expected_id):
    """严格 ``HostTask``；``expected_id`` 为 ``None``（提交）或被请求的 id（观察）。非法 ⇒ ``None``。"""
    if not isinstance(obj, dict):
        return None
    for key in ("id", "type", "status", "payload", "result"):
        if key not in obj:
            return None
    task_id, kind, status, payload, result = obj["id"], obj["type"], obj["status"], obj["payload"], obj["result"]
    if not (_positive_int(task_id) and type(kind) is str and status in TASK_STATUSES and type(status) is str
            and isinstance(payload, dict) and (result is None or isinstance(result, dict))):
        return None
    if expected_id is not None and task_id != expected_id:
        return None
    if "error" in obj and not (obj["error"] is None or type(obj["error"]) is str):
        return None
    finished_at = obj.get("finished_at") if "finished_at" in obj else None
    if not (finished_at is None or type(finished_at) is str):
        finished_at = None
    return HostTask(task_id, kind, status, payload, result, finished_at)


def read_cancel(obj):
    if not isinstance(obj, dict):
        return None
    values = []
    for key in ("affected", "skipped", "missing"):
        value = obj.get(key) if key in obj else None
        if not (type(value) is int and value >= 0):
            return None
        values.append(value)
    return HostBatchCancelResult(values[0], values[1], values[2])


def read_metadata(obj, expected_id):
    """``MetadataDetailResponse`` → 最小 ``HostMetadata``（只保留 id / number / raw / title / updated_at）。"""
    if not isinstance(obj, dict) or "metadata" not in obj or not isinstance(obj["metadata"], dict):
        return None
    md = obj["metadata"]
    for key in ("id", "number", "raw"):
        if key not in md:
            return None
    if not (_positive_int(md["id"]) and md["id"] == expected_id and type(md["number"]) is str and isinstance(md["raw"], dict)):
        return None
    title_present = "title" in md
    title = md["title"] if title_present else None
    if not (title is None or type(title) is str):
        return None
    updated_at = md["updated_at"] if "updated_at" in md else None
    if not (updated_at is None or type(updated_at) is str):
        return None
    return HostMetadata(md["id"], md["number"], md["raw"], title, title_present, updated_at)


def read_worker(obj):
    if not isinstance(obj, dict) or "paused" not in obj or type(obj["paused"]) is not bool:
        return None
    return HostWorkerState(obj["paused"])
