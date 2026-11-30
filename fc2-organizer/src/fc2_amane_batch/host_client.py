"""``AmaneHostClient``（原合同 §7.2 表 H1、§8、§10.2 第 7 条）：Amane 宿主的外部 HTTP client。

* 唯一宿主表面：``POST /api/tasks``、``GET /api/tasks/{id}``、``POST /api/tasks/batch``（仅精确 id 取消）、
  ``GET /api/metadata/{id}``、``GET /api/tasks/worker``；路径只来自 ``_wire`` 的固定模板。
* 传输：显式 base URL / 凭据；``trust_env=False``；拒绝一切 cookie；不跟随重定向；TLS 缺省校验且无关闭开关；
  请求头只有 Accept / Content-Type（POST）/ User-Agent / Authorization（若有凭据）/ X-FFCC-Attempt（引擎调用时），
  另加协议必需的 Host / Content-Length。
* 每个请求有由事件循环定时器强制的总墙钟 deadline（§10.2 第 1–5 条）；``_transport`` 只返回纯数据、永不抛出本包异常，
  异常分类封闭完备（R5-12）；``_call`` 是拥有响应数据的边界帧，离开全部 ``except`` 之后才抛出 ``AmaneHostCallError``。
* 致命 ``BaseException``：边界帧按 R6.1 §1 的零检查点内联处理体脱离引用后裸 ``raise`` 同一对象；``_transport`` 无致命处理体。
"""

import asyncio
import http.cookiejar
import sys
import weakref

import httpx

from fc2_metadata_core.sources.base import require_canonical_number

from fc2_amane_batch import _wire
from fc2_amane_batch.audit import HostFailureKind
from fc2_amane_batch.config import MAX_RESPONSE_BYTES, AmaneHostConfig
from fc2_amane_batch.errors import AmaneBatchConfigError, AmaneBatchContractError, AmaneHostCallError

__all__ = ["AmaneHostClient"]

USER_AGENT = "fc2-amane-batch/0.1"
ATTEMPT_HEADER = "X-FFCC-Attempt"
_OP_SUBMIT = 0
_OP_OBSERVE = 1
_OP_CANCEL = 2
_OP_METADATA = 3
_OP_PROBE = 4
_EXPECTED_STATUS = (202, 200, 200, 200, 200)
_NOT_FOUND_KIND = (HostFailureKind.HOST_HTTP_UNEXPECTED, HostFailureKind.HOST_TASK_VANISHED,
                   HostFailureKind.HOST_HTTP_UNEXPECTED, HostFailureKind.HOST_METADATA_MISSING,
                   HostFailureKind.HOST_HTTP_UNEXPECTED)
_MAX_CONNECTIONS = 16


class _BearerAuth(httpx.Auth):
    """私有认证辅助类：只在 httpx 的认证流程内为本次请求附加 Authorization 头（R6.1 §4 第 2 条的显式能力例外）。"""

    __slots__ = ("_credential",)

    def __init__(self, credential):
        self._credential = credential

    def auth_flow(self, request):
        request.headers["Authorization"] = "Bearer " + self._credential._bearer()
        yield request


def _status_kind(op, status):
    if status == _EXPECTED_STATUS[op]:
        return None
    if status in (401, 403):
        return HostFailureKind.HOST_AUTH_REJECTED
    if status == 429:
        return HostFailureKind.HOST_RATE_LIMITED
    if 500 <= status <= 599:
        return HostFailureKind.HOST_SERVER_ERROR
    if status == 404:
        return _NOT_FOUND_KIND[op]
    return HostFailureKind.HOST_HTTP_UNEXPECTED


def _is_json_type(content_type):
    return content_type.split(";", 1)[0].strip().lower() == "application/json"


def _read(op, obj, expected_id):
    if op == _OP_SUBMIT:
        return _wire.read_task(obj, None)
    if op == _OP_OBSERVE:
        return _wire.read_task(obj, expected_id)
    if op == _OP_CANCEL:
        return _wire.read_cancel(obj)
    if op == _OP_METADATA:
        return _wire.read_metadata(obj, expected_id)
    return _wire.read_worker(obj)


class AmaneHostClient:
    __slots__ = ("_config", "_http", "_closed")

    def __init__(self, config):
        try:
            return self._init(config)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def submit_scrape(self, number):
        try:
            return await self._submit_scrape(number)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def observe_task(self, task_id):
        try:
            return await self._observe_task(task_id)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def cancel_task(self, task_id):
        try:
            return await self._cancel_task(task_id)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def fetch_metadata(self, metadata_id):
        try:
            return await self._fetch_metadata(metadata_id)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    async def probe_worker(self):
        try:
            return await self._probe_worker()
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

    # ------------------------------------------------------------------ implementation
    def _init(self, config):
        if sys.version_info[:2] != (3, 14):
            raise AmaneBatchConfigError("unsupported python runtime for fc2_amane_batch")
        if type(config) is not AmaneHostConfig:
            raise AmaneBatchConfigError("config must be an AmaneHostConfig")
        auth = None if config.credential is None else _BearerAuth(config.credential)
        self._config = config
        self._closed = False
        self._http = httpx.AsyncClient(
            base_url=config.base_url, auth=auth, trust_env=False, follow_redirects=False,
            cookies=http.cookiejar.CookieJar(policy=http.cookiejar.DefaultCookiePolicy(allowed_domains=[])),
            limits=httpx.Limits(max_connections=_MAX_CONNECTIONS, max_keepalive_connections=_MAX_CONNECTIONS))

    def _check_open(self):
        if self._closed:
            raise AmaneBatchContractError("amane host client is closed")

    def _timeout(self, timeout):
        return self._config.request_timeout_seconds if timeout is None else timeout

    async def _submit_scrape(self, number, attempt_id=None, timeout=None):
        self._check_open()
        canonical = require_canonical_number(number)
        payload = {"type": "scrape", "number": canonical, "content_type": "fc2", "use_cache": []}
        return await self._call(_OP_SUBMIT, "POST", _wire.TASKS_PATH, payload, self._timeout(timeout), attempt_id, None)

    async def _observe_task(self, task_id, attempt_id=None, timeout=None):
        self._check_open()
        path = _wire.task_path(task_id)
        if path is None:
            raise AmaneBatchContractError("invalid host task id")
        return await self._call(_OP_OBSERVE, "GET", path, None, self._timeout(timeout), attempt_id, task_id)

    async def _cancel_task(self, task_id, attempt_id=None, timeout=None):
        self._check_open()
        if _wire.task_path(task_id) is None:
            raise AmaneBatchContractError("invalid host task id")
        payload = {"action": "cancel", "task_ids": [task_id]}
        return await self._call(_OP_CANCEL, "POST", _wire.TASKS_BATCH_PATH, payload, self._timeout(timeout),
                                attempt_id, None)

    async def _fetch_metadata(self, metadata_id, attempt_id=None, timeout=None):
        self._check_open()
        path = _wire.metadata_path(metadata_id)
        if path is None:
            raise AmaneBatchContractError("invalid host metadata id")
        return await self._call(_OP_METADATA, "GET", path, None, self._timeout(timeout), attempt_id, metadata_id)

    async def _probe_worker(self):
        self._check_open()
        return await self._call(_OP_PROBE, "GET", _wire.TASKS_WORKER_PATH, None, self._timeout(None), None, None)

    async def _aclose(self):
        if self._closed:
            return None
        self._closed = True
        await self._http.aclose()
        return None

    async def _call(self, op, method, path, payload, timeout, attempt_id, expected_id):
        """拥有响应数据（``body`` / ``obj``）的边界帧：抛出任何本包异常之前先把它们重绑为 ``None``（C5b）。"""
        active = [False]
        body = None
        obj = None
        kind = None
        cancelled = False
        result = None
        try:
            kind, status, body, content_type, cancelled = await self._transport(method, path, payload, timeout, active,
                                                                                attempt_id)
            if not cancelled and kind is None:
                kind = _status_kind(op, status)
            if not cancelled and kind is None and content_type is not None and not _is_json_type(content_type):
                kind = HostFailureKind.HOST_SCHEMA_INVALID
            if not cancelled and kind is None:
                kind, obj = _wire.decode(body)
            body = None
            if not cancelled and kind is None:
                result = _read(op, obj, expected_id)
                if result is None:
                    kind = HostFailureKind.HOST_SCHEMA_INVALID
            obj = None
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            body = None
            obj = None
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise
        finally:
            active[0] = False
        body = None
        obj = None
        if cancelled:
            raise asyncio.CancelledError()
        if kind is not None:
            result = None
            raise AmaneHostCallError(kind)
        return result

    async def _transport(self, method, path, payload, timeout, active, attempt_id):
        """一次请求。返回纯数据 ``(kind, status, body, content_type, cancelled)``；永不抛出本包异常。"""
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        base = task.cancelling()
        deadline = loop.time() + timeout
        fired = [False]
        task_ref = weakref.ref(task)

        def _expire():
            # G1-04：定时器回调在所有致命处理体之外运行；闭包只持有任务的弱引用，回调帧不强引用在途请求所在的任务
            # 解引用的结果只留在求值栈上（异常展开时被弹出），不进入任何局部变量。_transport 挂起期间任务必然存活
            # （它正等待本请求），因此两次解引用得到同一个任务。
            if active[0]:
                fired[0] = task_ref() is not None
                if fired[0]:
                    task_ref().cancel()

        timer = None
        request = None
        response = None
        chunk = None
        body = None
        kind = None
        status = None
        content_type = None
        ce_seen = False
        cancelled = False
        try:
            timer = loop.call_at(deadline, _expire)
            active[0] = True
            try:
                quarter = max(0.01, timeout / 4)
                headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
                if attempt_id is not None:
                    headers[ATTEMPT_HEADER] = attempt_id
                request = self._http.build_request(
                    method, path, json=payload, headers=headers,
                    timeout=httpx.Timeout(quarter))
                for name in ("Accept-Encoding", "Connection"):
                    if name in request.headers:
                        del request.headers[name]
                response = await self._http.send(request, stream=True)
                status = response.status_code
                content_type = response.headers.get("content-type")
                body = bytearray()
                async for chunk in response.aiter_raw():
                    body += chunk
                    if len(body) > MAX_RESPONSE_BYTES:
                        kind = HostFailureKind.HOST_RESPONSE_TOO_LARGE
                        break
                    if loop.time() >= deadline:
                        kind = HostFailureKind.HOST_TIMEOUT
                        break
                chunk = None
            except asyncio.CancelledError:
                ce_seen = True
            except httpx.TimeoutException:
                kind = HostFailureKind.HOST_TIMEOUT
            except httpx.ConnectError:
                kind = HostFailureKind.HOST_CONNECTION
            except Exception:
                kind = HostFailureKind.HOST_NETWORK
            finally:
                active[0] = False
                if timer is not None:
                    timer.cancel()
        finally:
            active[0] = False
            if timer is not None:
                timer.cancel()
        timer = None
        # 唯一分类点（§10.2 第 3 条）
        if fired[0]:
            task.uncancel()
        if task.cancelling() > base or (ce_seen and not fired[0]):
            cancelled = True
            kind = None
        elif fired[0]:
            kind = HostFailureKind.HOST_TIMEOUT
        request = None
        if response is not None:
            try:
                await response.aclose()
            except asyncio.CancelledError:
                cancelled = True
            except Exception:
                pass
            response = None
            if task.cancelling() > base:
                cancelled = True
        if cancelled or kind is not None or status is None:
            body = None
            if not cancelled and kind is None:
                kind = HostFailureKind.HOST_NETWORK
            return kind, None, None, None, cancelled
        data = bytes(body)
        body = None
        return None, status, data, content_type, False
