"""启动时的运行时与依赖矩阵检查（R6.1 §8 / R6.2 §2：V-DEPS 移到应用层）。

正式支持运行时 = CPython 3.14.x（安装包随附 3.14.10）；传输依赖必须等于已验证矩阵（P6 的致命异常 / 取消 / 资源结论只对这些版本成立）。
不一致时拒绝启动并给出明确提示，而不是静默降级。
"""

from __future__ import annotations

import sys
from importlib import metadata

__all__ = ["VERIFIED_MATRIX", "VERIFIED_PYTHON", "RUNTIME_ROOTS", "runtime_problems"]

VERIFIED_PYTHON = (3, 14, 10)   # G3-10：与兼容矩阵一致，精确到补丁版本
VERIFIED_MATRIX = {"httpx": "0.27.2", "httpcore": "1.0.9", "anyio": "4.15.1", "h11": "0.16.0", "sniffio": "1.3.1"}
# rc4（EL-057）：应用直接使用的第三方分发包（根依赖）。安装包随附的是它们按 Requires-Dist（含环境标记）计算出的**完整依赖闭包**，
# 由构建器自动计算，不再手写清单（rc2 / rc3 的手写清单漏掉了 anyio 在 Python < 3.15 上需要的 typing_extensions）。
# pillow：rc4 §5 的 PNG / WebP → JPEG 转换（MIT-CMU 许可）。
RUNTIME_ROOTS = ("httpx", "pillow")


def runtime_problems() -> list[str]:
    problems = []
    if sys.implementation.name != "cpython" or sys.version_info[:3] != VERIFIED_PYTHON:
        problems.append(f"Python 版本为 {sys.version.split()[0]}，本软件只在 CPython 3.14.10 上经过验证（请使用安装包随附的解释器）")
    for name, wanted in VERIFIED_MATRIX.items():
        try:
            found = metadata.version(name)
        except metadata.PackageNotFoundError:
            problems.append(f"缺少依赖 {name}（应为 {wanted}）")
            continue
        if found != wanted:
            problems.append(f"依赖 {name} 的版本为 {found}，已验证版本为 {wanted}（请重新安装本软件）")
    return problems
