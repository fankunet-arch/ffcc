"""V-STATIC / V-SURFACE / V-C9 / 逐字一致（R6.1 §1 / §3 / §4，R6.2 §1 / §4，R6.3）。"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import fc2_amane_batch
from amane_batch import static_gate as gate

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src" / "fc2_amane_batch"
CONTRACT = ROOT / "docs" / "specifications" / "PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT.md"


def _contract_blocks():
    text = CONTRACT.read_text(encoding="utf-8")
    return {m.group(1): m.group(2) for m in re.finditer(r"```python gate:([\w-]+)\n(.*?)```", text, re.S)}


def _defs(source: str) -> dict[str, str]:
    return {node.name: ast.dump(node) for node in ast.parse(source).body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Assign)) and hasattr(node, "name")}


@pytest.mark.parametrize("block, module", [
    ("record_is_legal", "audit.py"), ("host_attempt_record_types", "audit.py"),
    ("map_host_result", "_mapping.py"), ("done_result_precheck", "_mapping.py"),
])
def test_normative_gate_code_is_verbatim(block, module):
    contract = _defs(_contract_blocks()[block])
    contract.pop("AmaneBatchContractError", None)  # 块内存根由包错误层次取代（R6.1 §3 注明）
    implementation = _defs((PACKAGE / module).read_text(encoding="utf-8"))
    assert contract, block
    for name, dump in contract.items():
        assert implementation.get(name) == dump, f"{name} differs from the contract block {block}"


def test_public_api_is_exactly_the_frozen_list_in_order():
    assert fc2_amane_batch.__all__ == [
        "AmaneBatchIntegration", "AmaneAggregationEngine", "AmaneHostClient", "AmaneHostConfig", "AmaneHostCredential",
        "AmaneBatchPreview", "AmaneBatchRound", "AmaneBatchSummary", "AmaneHostAuditSnapshot", "HostAttemptRecord",
        "HostFailureKind", "CancelOutcome", "SubmissionState", "HostPreflightReason", "RetryRefusal", "AmaneRoundCounts",
        "CleanupTrigger", "AggregateTerminal", "TimestampRelation", "PLUGIN_SOURCE_ID", "MAX_RESPONSE_BYTES",
        "MAX_JSON_DEPTH", "MAX_JSON_NODES", "MAX_JSON_COLLECTION_ITEMS", "MAX_AUDIT_RECORDS", "MAX_RETRY_ROUNDS",
        "DEFAULT_REQUEST_TIMEOUT_SECONDS", "DEFAULT_POLL_INTERVAL_SECONDS", "DEFAULT_AGGREGATE_DEADLINE_SECONDS",
        "DEFAULT_CANCEL_BUDGET_SECONDS", "DEFAULT_MAX_CONSECUTIVE_POLL_ERRORS", "AmaneBatchError",
        "AmaneBatchConfigError", "AmaneBatchInputError", "AmaneBatchContractError", "AmaneHostCallError",
        "AmaneHostPreflightError", "AmaneBatchRetryError"]


@pytest.mark.parametrize("path", sorted(PACKAGE.glob("*.py")), ids=lambda p: p.name)
def test_static_policy_holds_for_every_module(path):
    assert gate.check_source(path.read_text(encoding="utf-8"), path.stem) == []


def test_entry_surface_equals_the_frozen_table():
    entries, classes, problems = gate.enumerate_surface()
    expected = {(c, m) for c, members in gate.ENTRY_TABLE.items() for m in members}
    assert problems == []
    assert entries == expected
    assert len(expected) == 38                                   # 原表 E 34 + R6.3 的 4 个
    expected_classes = set(gate.ENTRY_TABLE) | gate.EXPECTED_PRIVATE_CLASSES | gate.EXPECTED_DATA_CLASSES
    assert classes == expected_classes


def test_only_the_credential_constructor_takes_a_secret():
    assert gate.signature_problems() == []


@pytest.mark.parametrize("entry", [(c, m, t) for c, members in gate.ENTRY_TABLE.items() for m, t in members.items()],
                         ids=lambda e: f"{e[0]}.{e[1]}")
def test_every_entry_matches_its_template_ast(entry):
    cls_name, member, template = entry
    if cls_name == "HostAttemptRecord":
        return  # 逐字取自合同（D-VALIDATE 形态由逐字一致测试保证）
    assert gate.template_problem(gate._resolve(cls_name, member), template) is None


@pytest.mark.parametrize("entry", [(c, m) for c, members in gate.ENTRY_TABLE.items() for m, t in members.items()
                                   if t in ("T1", "T2")], ids=lambda e: f"{e[0]}.{e[1]}")
def test_trampoline_bytecode_has_no_checkpoint_in_the_handler_and_nothing_outside_the_protected_region(entry):
    import inspect
    function = gate._resolve(*entry)
    params = list(inspect.signature(function).parameters)
    assert gate.bytecode_problem(function, params) is None


@pytest.mark.parametrize("function", ["host_client.AmaneHostClient._call", "engine.AmaneAggregationEngine._aggregate"])
def test_owner_fatal_handlers_have_zero_checkpoints(function):
    import dis
    import importlib
    module_name, cls_name, member = function.split(".")
    code = getattr(getattr(importlib.import_module(f"fc2_amane_batch.{module_name}"), cls_name), member).__code__
    body = gate.fatal_clause_body(code)
    assert body, "fatal clause not found"
    # 致命子句（匹配序列 + 处理体，直到裸 raise）内零检查点
    for instruction in body:
        assert not gate.is_checkpoint(instruction), f"{instruction.opname}@{instruction.offset}"
    assert {i.opname for i in body} <= gate.HANDLER_ALLOWED


# ---------------------------------------------------------------- red twins（同一检查器必须判红且不崩溃）

RED_TWINS = {
    # G1D-01 / G1D-05：事件循环 API 封闭策略
    "loop.call_soon with a request": ("host_client", "def _leak(request):\n    loop = asyncio.get_running_loop()\n"
                                                     "    loop.call_soon(print, request)\n"),
    "second call_at": ("host_client", "def _leak():\n    loop = asyncio.get_running_loop()\n    loop.call_at(1.0, _expire)\n"),
    "call_at with extra args": ("engine", "def _leak(task):\n    loop = asyncio.get_running_loop()\n"
                                          "    loop.call_at(1.0, _expire, task)\n"),
    "_expire strong task reference": ("host_client", "def _outer(task):\n    def _expire():\n        task.cancel()\n"
                                                     "    return _expire\n"),
    # G1D2-01：审核者实测的 5 种绕过写法
    "chained get_running_loop().call_at": ("host_client", "def _leak(request):\n"
                                                          "    asyncio.get_running_loop().call_at(1.0, _expire, request)\n"),
    "aliased loop": ("host_client", "def _leak(request):\n    loop = asyncio.get_running_loop()\n    other = loop\n"
                                    "    other.call_at(1.0, _expire)\n"),
    "task.get_loop()": ("host_client", "def _leak(request):\n    asyncio.current_task().get_loop().time()\n"),
    "get_event_loop()": ("host_client", "def _leak(request):\n    asyncio.get_event_loop().time()\n"),
    "loop stored in a container": ("host_client", "def _leak(request):\n    loop = asyncio.get_running_loop()\n"
                                                  "    holder = [loop]\n    return holder\n"),
    # N / NX / NY：动态入口与命名空间
    "module __getattr__": ("engine", "def __getattr__(name):\n    return len\n"),
    "nested class": ("engine", "class Outer:\n    class Inner:\n        def go(self):\n            return 1\n"),
    "global binding": ("engine", "def f():\n    global X\n    X = len\n"),
    "metaclass": ("engine", "class M(type):\n    pass\nclass K(metaclass=M):\n    pass\n"),
    "types.ModuleType namespace": ("engine", "import types\nNS = types.ModuleType('ns')\n"),
    "module-level container": ("engine", "EXPOSED = {'f': len}\n"),
    # NZ1..NZ4 字面形态
    "NZ1 foreign base write": ("host_client", "def f():\n    httpx.Auth.extra = len\n"),
    "NZ2 foreign function attribute": ("host_client", "def f():\n    json.dumps.extra = len\n"),
    "NZ3 submodule attribute": ("host_client", "def f():\n    asyncio.events.extra = len\n"),
    "NZ4 builtins write": ("host_client", "def f():\n    __builtins__['x'] = len\n"),
    # 别名形态
    "alias builtins": ("host_client", "def f():\n    b = __builtins__\n    b['x'] = len\n"),
    "alias __dict__": ("host_client", "def f():\n    d = httpx.__dict__\n    d['x'] = len\n"),
    "alias object.__setattr__": ("host_client", "def f():\n    s = object.__setattr__\n    s(httpx.Auth, 'x', len)\n"),
    "literal getattr __setattr__": ("host_client", "def f():\n    getattr(type, '__setattr__')(httpx.Auth, 'x', len)\n"),
    "literal getattr __dict__": ("host_client", "def f():\n    getattr(httpx, '__dict__')['x'] = len\n"),
    "setattr call": ("host_client", "def f():\n    setattr(httpx.Auth, 'x', len)\n"),
    # 方法调用形态
    "method-call update on imported": ("host_client", "def f():\n    httpx.__dict__.update(x=len)\n"),
    "method-call append on module list": ("host_client", "def f():\n    _EXPECTED_STATUS.append(len)\n"),
    "method-call setdefault on parameter": ("facade", "def f(previous):\n    previous.rounds.append(len)\n"),
    # MR4：账本在其类之外被写
    "MR4 ledger write outside the ledger": ("_lifecycle", "def f(engine):\n    engine._ledger._completed = 0\n"),
    # 其它禁止形态
    "frame access": ("engine", "import sys\ndef f():\n    return sys._getframe()\n"),
    "gc import": ("engine", "import gc\n"),
    "raise from": ("engine", "def f():\n    raise ValueError('x') from None\n"),
    "raise inside except": ("engine", "def f():\n    try:\n        pass\n    except ValueError:\n        raise RuntimeError('x')\n"),
    "asyncio.shield": ("engine", "import asyncio\nasync def f(x):\n    return await asyncio.shield(x)\n"),
    "public self attribute": ("engine", "class K:\n    def f(self):\n        self.exposed = len\n"),
    "handler calls a scrub helper": ("engine", "def f():\n    try:\n        pass\n    except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:\n        _scrub(_fe)\n        raise\n"),
    "logging": ("engine", "import logging\n"),
}


def test_g1d_01_the_real_client_schedules_exactly_one_deadline_callback():
    import ast
    tree = ast.parse((PACKAGE / "host_client.py").read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "call_at"]
    assert len(calls) == 1 and len(calls[0].args) == 2 and not calls[0].keywords
    assert ast.unparse(calls[0].args[1]) == "_expire"


@pytest.mark.parametrize("name", sorted(RED_TWINS))
def test_red_twin_is_caught_by_the_static_gate(name):
    module, snippet = RED_TWINS[name]
    text = (PACKAGE / f"{module}.py").read_text(encoding="utf-8") + "\n\n" + snippet
    assert gate.check_source(text, module), f"{name} was not detected"


def test_green_twin_the_canonical_templates_pass():
    snippet = ("class AmaneHostClient2:\n"
               "    async def go(self, x):\n"
               "        try:\n            return await self._go(x)\n"
               "        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:\n"
               "            _fe.__traceback__ = None\n            _fe.__context__ = None\n            _fe.__cause__ = None\n"
               "            raise\n")
    assert gate.check_source(snippet, "host_client") == []
