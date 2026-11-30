"""独立可达性审计（测试 / 证据工具专用；生产代码不得使用 gc）。

遍历范围 = 原合同 §8.3.1 的保护面 G(E)：异常对象（含 C 级槽位，经 ``gc.get_referents``）、``__cause__`` / ``__context__`` /
``args`` / ``__notes__`` / ``__dict__``，以及 ``__traceback__`` 链上**每一个帧的局部变量**（含第三方帧——它们若持有带令牌的
Request 就是泄漏）。**不**进入：帧的 ``f_globals`` / ``f_builtins`` / ``f_back``（调用方栈）、模块字典、函数、代码、类、
所有权对象（credential / config / client / engine / facade / httpx.AsyncClient / 认证辅助类：调用方本来就持有认证状态）。
检测：任何带 ``Authorization`` 的 httpx / httpcore Request（与令牌值无关）、令牌文本、响应体 canary。
"""

from __future__ import annotations

import gc
import traceback
import types

import httpcore
import httpx

_OPAQUE = (type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType, types.CodeType, types.MethodType,
           types.MethodWrapperType, types.WrapperDescriptorType)


def owners():
    import fc2_amane_batch
    from fc2_amane_batch import host_client
    import asyncio
    # 事件循环由调用方创建并拥有（与 httpx.AsyncClient 同类的所有权对象）：经由它可以到达程序中所有挂起的任务，
    # 任何在循环回调中抛出的异常都会“到达”它们，这与本包是否泄漏无关（G1-04 追踪结论，见 ERROR_LEDGER EL-022）。
    return (fc2_amane_batch.AmaneHostClient, fc2_amane_batch.AmaneAggregationEngine, fc2_amane_batch.AmaneHostConfig,
            fc2_amane_batch.AmaneHostCredential, fc2_amane_batch.AmaneBatchIntegration, httpx.AsyncClient,
            host_client._BearerAuth, asyncio.AbstractEventLoop)


#: G1D-01：精确到标准库 asyncio 的文件与限定名（不再用裸名 ``run`` 加路径子串）
_LOOP_SCHEDULER_FRAMES = {("base_events.py", "BaseEventLoop.run_until_complete"),
                          ("base_events.py", "BaseEventLoop.run_forever"),
                          ("base_events.py", "BaseEventLoop._run_once"),
                          ("windows_events.py", "ProactorEventLoop.run_forever"),
                          ("runners.py", "Runner.run"),
                          ("runners.py", "run")}


def _is_scheduler_frame(frame) -> bool:
    import sys
    from pathlib import Path
    path = Path(frame.f_code.co_filename)
    stdlib_asyncio = Path(sys.base_prefix) / "Lib" / "asyncio"
    try:
        inside = path.resolve().parent == stdlib_asyncio.resolve()
    except OSError:
        return False
    return inside and (path.name, frame.f_code.co_qualname) in _LOOP_SCHEDULER_FRAMES


def _in_protected_surface(frame) -> bool:
    """P2：本包帧，以及第三方 / 标准库帧（它们若持有带令牌的 Request 即为泄漏）；调用方 / 测试 / 工具自己的帧不在保护面内。"""
    import sys
    from pathlib import Path

    filename = frame.f_code.co_filename
    if _is_scheduler_frame(frame):
        return False   # 调用方启动的事件循环调度器帧：局部 = 全程序的任务队列（调用方所有；G1-04 / EL-022）
    package = str(Path(__file__).resolve().parents[2] / "src" / "fc2_amane_batch")
    return (filename.startswith(package) or "site-packages" in filename
            or filename.startswith(str(Path(sys.base_prefix) / "Lib")))


def _is_module_dict(obj) -> bool:
    return isinstance(obj, dict) and "__name__" in obj and ("__loader__" in obj or "__builtins__" in obj)


def _has_authorization(request) -> bool:
    if isinstance(request, httpx.Request):
        return "authorization" in {k.lower() for k in request.headers.keys()}
    return any((k.decode("latin-1") if isinstance(k, bytes) else k).lower() == "authorization"
               for k, _v in request.headers)


def sensitive_paths(root, *, token: str, canaries: tuple[bytes, ...] = (b"CANARY-BODY",), skip_frames=(),
                    limit: int = 500000):
    found = []
    stack = [root]
    seen = set()
    skip = owners()
    while stack:
        obj = stack.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        if len(seen) > limit:
            found.append("AUDIT-INCOMPLETE: node limit reached")   # 截断 ≠ 通过
            break
        if isinstance(obj, skip) or isinstance(obj, _OPAQUE) or _is_module_dict(obj):
            continue
        if isinstance(obj, (httpx.Request, httpcore.Request)):
            if _has_authorization(obj):
                found.append(f"{type(obj).__module__}.Request with Authorization")
            continue
        if isinstance(obj, str):
            if token in obj:
                found.append("token text")
            continue
        if isinstance(obj, (bytes, bytearray, memoryview)):
            data = bytes(obj)
            if any(c in data for c in canaries) or token.encode() in data:
                found.append("canary bytes")
            continue
        if isinstance(obj, (int, float, bool, complex, type(None))):
            continue
        if isinstance(obj, types.TracebackType):
            stack.append(obj.tb_frame)
            if obj.tb_next is not None:
                stack.append(obj.tb_next)
            continue
        if isinstance(obj, types.FrameType):
            if obj.f_code in skip_frames or not _in_protected_surface(obj):
                continue
            stack.extend(obj.f_locals.values())
            continue
        stack.extend(gc.get_referents(obj))
    return found


def text_leaks(exception, *, token: str, extra: tuple[str, ...] = ()):
    texts = [str(exception), repr(exception), "".join(traceback.format_exception(exception))]
    needles = (token, "CANARY", "127.0.0.1", "Bearer", *extra)
    return [needle for needle in needles for text in texts if needle in text]
