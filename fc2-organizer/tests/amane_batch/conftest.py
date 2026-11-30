"""P6 测试包的全局状态卫生（EL-020）。

本包按冻结合同命名为 ``tests/amane_batch``，导入名为 ``amane_batch.*``。CLOSED 测试
``tests/contract/test_materialization_architecture.py`` 断言 ``sys.modules`` 中没有任何以 ``"amane"`` 开头的模块
（它守护的是生产代码不加载 Amane 宿主包），但只清理名为 ``amane`` 的模块；本包的测试辅助模块会因前缀相同而被误判。
本包的测试全部结束后，把 ``amane_batch`` 及其子模块移出 ``sys.modules``——只清理本包留下的测试模块，不影响被测代码，
也不放宽 CLOSED 测试的检查。
"""

from __future__ import annotations

import sys

import pytest


@pytest.fixture(scope="package", autouse=True)
def _release_test_package_modules():
    yield
    for name in [n for n in sys.modules if n == "amane_batch" or n.startswith("amane_batch.")]:
        del sys.modules[name]
