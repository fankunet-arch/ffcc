"""V-STATIC / V-SURFACE / V-C9 的检查器（R6.1 §1 / §4、R6.2 §1 / §4、R6.3）。纯标准库；对源码文本或已加载的包工作。

``check_source(text, module_name)`` 返回违例列表（空 = 通过）；红孪生测试把同一函数用于被植入变异的源码副本。
"""

from __future__ import annotations

import ast
import dis
import importlib
import inspect
import pkgutil
import types

CANONICAL_HANDLER = ast.dump(ast.parse(
    "try:\n    pass\n"
    "except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:\n"
    "    _fe.__traceback__ = None\n    _fe.__context__ = None\n    _fe.__cause__ = None\n    raise\n").body[0].handlers[0])

ALLOWED_IMPORT_ROOTS = {
    "asyncio", "dataclasses", "datetime", "enum", "ipaddress", "json", "math", "types", "re", "collections", "typing",
    "urllib.parse", "http.cookiejar", "httpx", "sys", "itertools", "__future__",
    "fc2_metadata_core.aggregation", "fc2_metadata_core.models", "fc2_metadata_core.models.source_result",
    "fc2_metadata_core.normalize", "fc2_metadata_core.batch", "fc2_metadata_core.sources.base", "fc2_metadata_core.errors",
    "fc2_organizer.discovery", "fc2_organizer.orchestration", "fc2_organizer.images", "fc2_organizer.planning",
}
#: 裸名字（Name 节点）禁止
FORBIDDEN_NAMES = {
    "gc", "inspect", "logging", "os", "pathlib", "shutil", "tempfile", "subprocess", "sqlite3", "pickle", "marshal",
    "shelve", "socket", "ssl", "aiohttp", "threading", "setattr", "delattr", "globals", "vars", "locals", "exec",
    "eval", "compile", "__import__", "importlib", "builtins", "__builtins__", "ModuleType", "TRACE",
}
#: 属性名（Attribute 节点）禁止：帧 / 内省 / 动态命名空间
FORBIDDEN_ATTRS = {
    "_getframe", "_current_frames", "currentframe", "f_locals", "f_globals", "f_back", "tb_frame", "cr_frame", "gi_frame",
    "ag_frame", "get_referrers", "get_referents", "get_objects", "ModuleType", "__builtins__",
}
FORBIDDEN_ASYNCIO = {"shield", "timeout", "timeout_at", "wait_for", "create_task", "ensure_future", "gather", "TaskGroup",
                     "to_thread", "run_in_executor"}
MUTATING_METHODS = {"append", "extend", "insert", "update", "setdefault", "pop", "popitem", "clear", "remove", "discard",
                    "add", "sort", "reverse"}
#: R6.3 显式例外：合同规定的能力（逐处列出）
WRITABLE_PARAMETERS = {("_lifecycle", "st"), ("host_client", "request"), ("host_client", "active"), ("engine", "st")}
WRITABLE_CLOSURE = {("host_client", "fired"), ("host_client", "active")}
FATAL_SLOTS = {"__traceback__", "__context__", "__cause__"}
VERBATIM_FUNCTIONS = {("audit", "record_is_legal"), ("_mapping", "map_host_result"), ("_mapping", "done_result_precheck"),
                      ("_mapping", "is_clean_http_url")}


def _is_dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__")


class _Checker(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.violations: list[str] = []
        self.module_names: set[str] = set()
        self.imported: set[str] = set()
        self.function_stack: list[ast.AST] = []
        self.locals_stack: list[set[str]] = []
        self.params_stack: list[set[str]] = []
        self.class_stack: list[str] = []

    def bad(self, node, message):
        self.violations.append(f"{self.module}:{getattr(node, 'lineno', 0)}: {message}")

    # ---- module level
    def run(self, tree: ast.Module) -> list[str]:
        for statement in tree.body:
            for target in getattr(statement, "targets", []) + ([statement.target] if isinstance(statement, ast.AnnAssign) else []):
                if isinstance(target, ast.Name):
                    self.module_names.add(target.id)
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.module_names.add(statement.name)
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                self._module_assignment(statement)
        self.visit(tree)
        return self.violations

    def _module_assignment(self, statement):
        value = statement.value
        names = [t.id for t in getattr(statement, "targets", [statement.target] if isinstance(statement, ast.AnnAssign) else [])
                 if isinstance(t, ast.Name)]
        if names == ["__all__"]:
            return
        if names == ["_ENGINE_INDEX"] and self.module == "engine" and isinstance(value, ast.Call) \
                and ast.unparse(value.func) == "itertools.count":
            return
        if isinstance(value, ast.Call) and ast.unparse(value.func) == "re.compile":
            return
        mutable = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)
        if isinstance(value, mutable) or (isinstance(value, ast.Call) and not isinstance(value.func, ast.Name)):
            self.bad(statement, "module-level mutable object")
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in ("list", "dict", "set", "bytearray"):
            self.bad(statement, "module-level mutable object")

    # ---- imports
    def visit_Import(self, node):
        for alias in node.names:
            self._import(node, alias.name)
            self.imported.add((alias.asname or alias.name).split(".")[0])

    def visit_ImportFrom(self, node):
        module = node.module or ""
        if node.level == 0 and not module.startswith("fc2_amane_batch"):
            self._import(node, module)
        for alias in node.names:
            self.imported.add(alias.asname or alias.name)

    def _import(self, node, name):
        if name.startswith("fc2_amane_batch"):
            return
        if name == "weakref":
            # R6.4 §1（G1-04）：只允许 host_client 用 weakref.ref 让 deadline 定时器回调不强引用任务；不用于资源清理
            if self.module != "host_client":
                self.bad(node, "import not allowed: weakref (only host_client, R6.4)")
            return
        if name not in ALLOWED_IMPORT_ROOTS:
            self.bad(node, f"import not allowed: {name}")

    # ---- names / attributes
    def visit_Name(self, node):
        if node.id in FORBIDDEN_NAMES:
            self.bad(node, f"forbidden name: {node.id}")
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if node.attr in FORBIDDEN_ATTRS:
            self.bad(node, f"forbidden attribute: {node.attr}")
        root = ast.unparse(node.value)
        if root == "weakref" and node.attr != "ref":
            self.bad(node, f"weakref.{node.attr} not allowed (only weakref.ref, R6.4)")
        if root == "asyncio" and node.attr in FORBIDDEN_ASYNCIO:
            self.bad(node, f"forbidden asyncio API: {node.attr}")
        if root == "sys" and node.attr != "version_info":
            self.bad(node, "sys access other than version_info")
        if root == "itertools" and node.attr != "count":
            self.bad(node, "itertools access other than count")
        if _is_dunder(node.attr) and not self._dunder_allowed(node):
            self.bad(node, f"dunder attribute access: {node.attr}")
        self.generic_visit(node)

    def _dunder_allowed(self, node):
        if node.attr in FATAL_SLOTS and isinstance(node.value, ast.Name) and node.value.id == "_fe":
            return True
        if node.attr == "__init__" and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == "super":
            return True
        if node.attr == "__setattr__" and ast.unparse(node.value) == "object" and self.module == "config":
            return True
        function = self.function_stack[-1] if self.function_stack else None
        if node.attr == "__dataclass_fields__" and function is not None and (self.module, function.name) in VERBATIM_FUNCTIONS:
            return True
        return False

    def visit_Global(self, node):
        self.bad(node, "global statement")

    def visit_Nonlocal(self, node):
        self.bad(node, "nonlocal statement")

    # ---- functions
    def _visit_function(self, node):
        self.function_stack.append(node)
        params = {a.arg for a in node.args.args + node.args.kwonlyargs + node.args.posonlyargs}
        assigned = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                assigned.add(child.id)
            if isinstance(child, ast.ExceptHandler) and child.name:
                assigned.add(child.name)
        self.params_stack.append(params)
        self.locals_stack.append(assigned - params)
        if node.name == "__getattr__" or (node.name in ("__dir__", "__getattribute__", "__setattr__", "__delattr__",
                                                         "__init_subclass__", "__set_name__", "__class_getitem__")):
            self.bad(node, f"dynamic dunder definition: {node.name}")
        self.generic_visit(node)
        self.params_stack.pop()
        self.locals_stack.pop()
        self.function_stack.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def visit_ClassDef(self, node):
        for keyword in node.keywords:
            self.bad(node, "class keyword (metaclass) not allowed")
        for decorator in node.decorator_list:
            if ast.unparse(decorator) not in ("dataclasses.dataclass(frozen=True, slots=True)",):
                self.bad(node, "class decorator not allowed")
        if self.class_stack or self.function_stack:
            self.bad(node, "nested class definition")
        self.class_stack.append(node.name)
        self.generic_visit(node)
        self.class_stack.pop()

    # ---- calls
    def visit_Call(self, node):
        name = ast.unparse(node.func)
        if name in ("getattr", "hasattr"):
            function = self.function_stack[-1] if self.function_stack else None
            verbatim = function is not None and (self.module, function.name) in VERBATIM_FUNCTIONS
            if not verbatim and not (len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
                                     and isinstance(node.args[1].value, str) and not _is_dunder(node.args[1].value)):
                self.bad(node, f"{name} with a non-literal or dunder attribute name")
        if name.endswith("__setattr__") and not (self.module == "config" and name == "object.__setattr__"):
            self.bad(node, "direct __setattr__ call")
        if isinstance(node.func, ast.Attribute) and node.func.attr in MUTATING_METHODS:
            self._check_target(node.func.value, node)
        self.generic_visit(node)

    # ---- stores
    def visit_Assign(self, node):
        for target in node.targets:
            self._check_store(target, node)
        self.generic_visit(node)

    def visit_AugAssign(self, node):
        self._check_store(node.target, node)
        self.generic_visit(node)

    def visit_Delete(self, node):
        for target in node.targets:
            self._check_store(target, node)
        self.generic_visit(node)

    def _check_store(self, target, node):
        if isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                self._check_store(element, node)
            return
        if isinstance(target, ast.Attribute):
            if isinstance(target.value, ast.Name) and target.value.id == "self" and not target.attr.startswith("_"):
                function = self.function_stack[-1] if self.function_stack else None
                in_e_init = function is not None and function.name == "__init__" and self.module == "errors"
                in_private_class = bool(self.class_stack) and self.class_stack[-1].startswith("_")  # R6.3：私有状态类
                if not in_e_init and not in_private_class:
                    self.bad(node, f"assignment to public self attribute: {target.attr}")
            self._check_target(target.value, node)
        elif isinstance(target, ast.Subscript):
            self._check_target(target.value, node)

    def _check_target(self, base, node):
        root = base
        while isinstance(root, (ast.Attribute, ast.Subscript)):
            if isinstance(root, ast.Attribute) and _is_dunder(root.attr) and not (root.attr in FATAL_SLOTS):
                self.bad(node, "write through a dunder attribute")
                return
            root = root.value
        if not isinstance(root, ast.Name):
            self.bad(node, "write to a non-name target")
            return
        name = root.id
        if not self.function_stack:
            self.bad(node, "module-level write")
            return
        if name in ("self", "_fe"):
            return
        if name in self.locals_stack[-1]:
            if name in self.module_names or name in self.imported:
                self.bad(node, f"write to a shadowed module / imported name: {name}")
            return
        if name in self.params_stack[-1] and (self.module, name) in WRITABLE_PARAMETERS:
            return
        if (self.module, name) in WRITABLE_CLOSURE:
            return
        self.bad(node, f"write to a non-owned object: {name}")

    # ---- C1
    def visit_Raise(self, node):
        if node.cause is not None:
            self.bad(node, "raise ... from ...")
        self.generic_visit(node)

    def visit_Try(self, node):
        for handler in node.handlers:
            canonical = ast.dump(handler) == CANONICAL_HANDLER or _is_owner_handler(handler)
            for child in ast.walk(handler):
                if isinstance(child, ast.Raise) and not canonical:
                    self.bad(child, "raise inside an except handler (C1)")
                if isinstance(child, ast.Raise) and canonical and child.exc is not None:
                    self.bad(child, "non-bare raise in the fatal handler")
        self.generic_visit(node)

    visit_TryStar = visit_Try


def check_source(text: str, module: str) -> list[str]:
    tree = ast.parse(text)
    violations = _Checker(module).run(tree)
    # 致命处理体只允许规范形式；任何捕获致命类型的处理体都必须逐字等于规范处理体
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is not None:
            caught = ast.unparse(node.type)
            if any(name in caught for name in ("KeyboardInterrupt", "SystemExit", "GeneratorExit", "BaseException")):
                if ast.dump(node) != CANONICAL_HANDLER and not _is_owner_handler(node):
                    violations.append(f"{module}:{node.lineno}: non-canonical fatal handler")
    violations.extend(event_loop_policy(tree, module))
    return violations


def event_loop_policy(tree, module: str) -> list[str]:
    """G1D-01 / G1D-05：事件循环 API 的封闭策略。审计器把事件循环对象视为调用方所有，因此本包放进事件循环的任何东西
    都在动态审计之外——静态上只允许：``asyncio.get_running_loop()`` 得到的循环对象上的 ``time()``，以及恰好一次
    ``call_at(<时刻>, _expire)``（无额外参数）；``_expire`` 的自由变量只能是 ``active`` / ``fired`` / ``task_ref``。"""
    out = []
    loop_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) \
                and ast.unparse(node.value.func) == "asyncio.get_running_loop":
            loop_names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    call_at = 0
    # G1D2-01：与接收者无关——不再只追踪 ``x = asyncio.get_running_loop()`` 的局部变量写法
    loop_sources = ("get_event_loop", "get_loop", "_get_running_loop", "new_event_loop", "set_event_loop")
    allowed_uses = set()    # 允许的 loop 名字出现位置：``loop.time`` / ``loop.call_at`` 的接收者、赋值目标
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in loop_names \
                and node.attr in ("time", "call_at"):
            allowed_uses.add(id(node.value))
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) \
                and ast.unparse(node.value.func) == "asyncio.get_running_loop":
            allowed_uses.update(id(t) for t in node.targets)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in loop_sources:
            out.append(f"{module}:{node.lineno}: event loop accessor not allowed: {node.attr}")
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Call) \
                and ast.unparse(node.value.func) == "asyncio.get_running_loop" and node.attr != "time":
            # 只读时钟 ``asyncio.get_running_loop().time()`` 不向事件循环交出任何东西，允许；其它链式用法一律禁止
            out.append(f"{module}:{node.lineno}: chained use of asyncio.get_running_loop() not allowed: {node.attr}")
        if isinstance(node, ast.Name) and node.id in loop_names and id(node) not in allowed_uses:
            out.append(f"{module}:{node.lineno}: the event loop object may only be used as loop.time() / loop.call_at() "
                       f"(no aliasing, passing or storing)")
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in loop_names:
            if node.attr not in ("time", "call_at"):
                out.append(f"{module}:{node.lineno}: event loop API not allowed: {node.attr}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "call_at":
            receiver_ok = isinstance(node.func.value, ast.Name) and node.func.value.id in loop_names
            call_at += 1
            if not receiver_ok or len(node.args) != 2 or node.keywords \
                    or not (isinstance(node.args[1], ast.Name) and node.args[1].id == "_expire"):
                out.append(f"{module}:{node.lineno}: call_at must be loop.call_at(<deadline>, _expire) on the "
                           f"get_running_loop() object, with no extra arguments")
        if isinstance(node, ast.Attribute) and node.attr in ("call_soon", "call_later", "call_soon_threadsafe",
                                                             "run_in_executor", "create_task", "add_reader",
                                                             "add_writer", "set_exception_handler"):
            out.append(f"{module}:{node.lineno}: event loop scheduling API not allowed: {node.attr}")
    if module == "host_client" and call_at > 1:
        out.append(f"{module}: at most one call_at allowed, found {call_at}")
    if module != "host_client" and call_at:
        out.append(f"{module}: call_at only allowed in host_client")
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_expire":
            assigned = {t.id for n in ast.walk(node) if isinstance(n, ast.Assign) for t in n.targets
                        if isinstance(t, ast.Name)}
            used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} - assigned
            if used - {"active", "fired", "task_ref"} or assigned:
                out.append(f"{module}:{node.lineno}: _expire may only read active / fired / task_ref and bind no locals "
                           f"(found reads {sorted(used)}, binds {sorted(assigned)})")
    return out


def _is_owner_handler(node) -> bool:
    """边界拥有者（``_call`` / ``_aggregate``）的处理体：规范处理体之前只允许 ``<局部> = None`` 或 ``self._poisoned = True``。"""
    body = list(node.body)
    head = body[:-4]
    tail = ast.Module(body=body[-4:], type_ignores=[])
    canonical_tail = ast.parse("_fe.__traceback__ = None\n_fe.__context__ = None\n_fe.__cause__ = None\nraise")
    if ast.dump(tail) != ast.dump(canonical_tail) or ast.unparse(node.type) != "(KeyboardInterrupt, SystemExit, GeneratorExit)" \
            or node.name != "_fe":
        return False
    for statement in head:
        if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.value, ast.Constant)):
            return False
        target = statement.targets[0]
        if isinstance(target, ast.Name) and statement.value.value is None:
            continue
        if ast.unparse(target) == "self._poisoned" and statement.value.value is True:
            continue
        return False
    return True


# ---------------------------------------------------------------------------------------------- V-SURFACE

ENTRY_TABLE = {
    "AmaneHostClient": {"__init__": "T2", "submit_scrape": "T1", "observe_task": "T1", "cancel_task": "T1",
                        "fetch_metadata": "T1", "probe_worker": "T1", "aclose": "T1"},
    "AmaneAggregationEngine": {"__init__": "T2", "aggregate": "T1", "audit_snapshot": "T2"},
    "AmaneBatchIntegration": {"__init__": "T2", "preview": "T1", "preview_root": "T1", "retry_failed": "T1",
                              "audit_snapshot": "T2", "aclose": "T1", "__aenter__": "T1", "__aexit__": "T1"},
    "AmaneHostConfig": {"__post_init__": "T2"},
    "AmaneHostCredential": {"__init__": "T2", "__repr__": "L-REDACT", "__str__": "L-REDACT", "__format__": "L-REDACT",
                            "__reduce__": "L-REFUSE", "__reduce_ex__": "L-REFUSE", "__getstate__": "L-REFUSE",
                            "__copy__": "L-REFUSE", "__deepcopy__": "L-REFUSE", "__eq__": "L-IDENTITY",
                            "__hash__": "L-IDENTITY"},
    "HostAttemptRecord": {"__post_init__": "D-VALIDATE"},
    "AmaneHostCallError": {"__init__": "E-INIT"},
    "AmaneHostPreflightError": {"__init__": "E-INIT"},
    "AmaneBatchRetryError": {"__init__": "E-INIT"},
    # R6.3（原合同 §20.4 与表 E 的 AUTHORITY CONFLICT 的显式处置）
    "AmaneBatchPreview": {"__post_init__": "D-VALIDATE", "latest": "T2", "retryable_indices": "T2",
                          "summary": "T2"},
}
SECRET_PARAMETER_NAMES = {"token", "secret", "password", "credential", "api_key", "bearer"}
EXPECTED_PRIVATE_CLASSES = {"_BearerAuth", "_AuditLedger", "_Attempt"}
EXPECTED_DATA_CLASSES = {
    "HostFailureKind", "SubmissionState", "CleanupTrigger", "CancelOutcome", "AggregateTerminal", "TimestampRelation",
    "InFlightPhase", "AmaneHostAuditSnapshot", "HostPreflightReason", "RetryRefusal", "AmaneBatchError",
    "AmaneBatchConfigError", "AmaneBatchInputError", "AmaneBatchContractError", "AmaneBatchRound", "AmaneBatchSummary",
    "AmaneRoundCounts", "HostTask", "HostBatchCancelResult", "HostMetadata", "HostWorkerState",
}
ALLOWED_BASES = {object, BaseException, Exception, ValueError, RuntimeError, TypeError}


def package_modules():
    package = importlib.import_module("fc2_amane_batch")
    yield package
    for info in pkgutil.iter_modules(package.__path__):
        yield importlib.import_module(f"fc2_amane_batch.{info.name}")


#: 编译器簿记（原 [M] 分类 ③）：Python 3.14 PEP 649 为带注解的类生成的注解函数
COMPILER_BOOKKEEPING = {"__annotate_func__", "__annotate__", "__annotations_cache__"}


def _generated(function) -> bool:
    code = getattr(function, "__code__", None)
    wrapped = getattr(function, "__wrapped__", None)
    if wrapped is not None:
        code = getattr(wrapped, "__code__", code)
    return code is not None and (code.co_filename == "<string>"
                                 or code.co_filename.endswith(("dataclasses.py", "enum.py", "reprlib.py")))


def enumerate_surface():
    """返回 ``(entries, classes, problems)``：entries = {(类名, 成员名)}；按 R6.1 §4 / R6.3 的范围枚举。"""
    import enum

    entries: set[tuple[str, str]] = set()
    classes: set[str] = set()
    problems: list[str] = []
    seen = set()
    for module in package_modules():
        short = module.__name__.split(".")[-1]
        for name, value in vars(module).items():
            if _is_dunder(name):
                continue  # 模块簿记（__builtins__ / __path__ / __spec__ …）；__all__ 另由 API 测试精确断言
            if isinstance(value, types.FunctionType) and value.__module__ == module.__name__:
                if value.__dict__:
                    problems.append(f"function attributes on {short}.{name}")
                if not name.startswith("_") and not short.startswith("_") and short != "fc2_amane_batch" \
                        and (short, name) not in VERBATIM_FUNCTIONS:
                    problems.append(f"public module-level function in a public module: {short}.{name}")
            if isinstance(value, (list, dict, set)) and name != "__all__":
                problems.append(f"module-level container {short}.{name}")
            if isinstance(value, type) and value.__module__.startswith("fc2_amane_batch") and id(value) not in seen:
                seen.add(id(value))
                _enumerate_class(value, entries, classes, problems, enum)
    return entries, classes, problems


def _enumerate_class(cls, entries, classes, problems, enum_module):
    classes.add(cls.__name__)
    if type(cls) not in (type, enum_module.EnumType):
        problems.append(f"custom metaclass on {cls.__name__}")
    for base in cls.__mro__[1:]:
        if base.__module__.startswith("fc2_amane_batch") or base in ALLOWED_BASES or base is enum_module.Enum:
            continue
        import httpx
        if base is httpx.Auth and cls.__name__ == "_BearerAuth":
            continue  # 模块显式白名单：私有认证辅助类继承 httpx.Auth（原 [M] 基类白名单）
        problems.append(f"foreign base {base.__name__} on {cls.__name__}")
    private = cls.__name__.startswith("_")
    is_enum = isinstance(cls, enum_module.EnumType)
    for name, raw in vars(cls).items():
        if name in COMPILER_BOOKKEEPING:
            continue
        if is_enum and name.startswith("_") and (name.endswith("_") or _is_dunder(name)):
            continue  # EnumType 安装的簿记（_new_member_ / _member_type_ / _value2member_map_ …）
        if isinstance(raw, type):
            if raw.__module__.startswith("fc2_amane_batch"):
                problems.append(f"nested class {cls.__name__}.{name}")
            continue
        function = None
        if isinstance(raw, (staticmethod, classmethod)):
            function = raw.__func__
        elif isinstance(raw, property):
            function = raw.fget
        elif isinstance(raw, types.FunctionType):
            function = raw
        elif callable(raw) and not isinstance(raw, (enum_module.Enum,)):
            problems.append(f"non-function callable {cls.__name__}.{name}")
            continue
        elif isinstance(raw, (tuple, frozenset, dict, list)) and not name.startswith("__"):
            if any(callable(x) for x in (raw.values() if isinstance(raw, dict) else raw)):
                problems.append(f"callable in a container {cls.__name__}.{name}")
            continue
        if function is None:
            continue
        if _generated(function) or private:
            continue
        if function.__dict__:
            problems.append(f"function attributes on {cls.__name__}.{name}")
        if not function.__module__.startswith("fc2_amane_batch"):
            problems.append(f"foreign function {cls.__name__}.{name}")
            continue
        if name.startswith("_") and not _is_dunder(name):
            continue
        entries.add((cls.__name__, name))


def signature_problems():
    out = []
    for (cls_name, member), _template in _iter_table():
        function = _resolve(cls_name, member)
        names = set(inspect.signature(function).parameters)
        if (cls_name, member) != ("AmaneHostCredential", "__init__") and names & SECRET_PARAMETER_NAMES:
            out.append(f"{cls_name}.{member} takes a secret-named parameter")
    return out


def _iter_table():
    for cls_name, members in ENTRY_TABLE.items():
        for member, template in members.items():
            yield (cls_name, member), template


def _resolve(cls_name, member):
    import fc2_amane_batch
    from fc2_amane_batch import audit, models
    cls = getattr(fc2_amane_batch, cls_name, None) or getattr(audit, cls_name, None) or getattr(models, cls_name)
    raw = vars(cls)[member]
    return raw.fget if isinstance(raw, property) else raw


# ---------------------------------------------------------------------------------------------- V-C9 [A] / [B]

def _strip_docstring(body):
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        return body[1:]
    return body


def template_problem(function, template) -> str | None:
    source = inspect.getsource(function)
    node = ast.parse(textwrap_dedent(source)).body[0]
    body = _strip_docstring(node.body)
    args = node.args
    if args.vararg or args.kwarg:
        return "varargs not allowed"
    for default in args.defaults + [d for d in args.kw_defaults if d is not None]:
        try:
            ast.literal_eval(default)
        except ValueError:
            return "non-literal default"
    if template == "T1" or template == "T2":
        decorators = [ast.unparse(d) for d in node.decorator_list]
        if decorators not in ([], ["property"]):
            return "decorator not allowed"
        if len(body) != 1 or not isinstance(body[0], ast.Try):
            return "body is not exactly one try"
        attempt = body[0]
        if attempt.orelse or attempt.finalbody or len(attempt.handlers) != 1:
            return "try has else / finally / several handlers"
        if ast.dump(attempt.handlers[0]) != CANONICAL_HANDLER:
            return "handler differs from the canonical fatal handler"
        if len(attempt.body) != 1 or not isinstance(attempt.body[0], ast.Return):
            return "try body is not a single return"
        value = attempt.body[0].value
        if template == "T1":
            if not isinstance(value, ast.Await):
                return "T1 must await"
            value = value.value
        if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                and isinstance(value.func.value, ast.Name) and value.func.value.id == "self"
                and value.func.attr.startswith("_") and not _is_dunder(value.func.attr)):
            return "callee is not a private self method"
        positional = [a.arg for a in args.posonlyargs + args.args][1:]
        if [ast.unparse(a) for a in value.args] != positional:
            return "positional arguments differ from the entry parameters"
        keywords = [(k.arg, ast.unparse(k.value)) for k in value.keywords]
        if keywords != [(a.arg, a.arg) for a in args.kwonlyargs]:
            return "keyword arguments differ from the entry parameters"
        return None
    if template == "E-INIT":
        if not (body and isinstance(body[0], ast.Expr) and ast.unparse(body[0].value.func) == "super().__init__"
                and len(body[0].value.args) == 1 and isinstance(body[0].value.args[0], ast.Constant)):
            return "E-INIT must start with super().__init__(<literal>)"
        params = {a.arg for a in args.args[1:]}
        for statement in body[1:]:
            if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                    and ast.unparse(statement.targets[0]).startswith("self.")
                    and isinstance(statement.value, ast.Name) and statement.value.id in params):
                return "E-INIT may only assign parameters to self attributes"
        return None
    if template == "L-REDACT":
        return None if len(body) == 1 and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.Constant) else "L-REDACT"
    if template == "L-REFUSE":
        ok = (len(body) == 1 and isinstance(body[0], ast.Raise) and ast.unparse(body[0].exc.func) == "TypeError"
              and isinstance(body[0].exc.args[0], ast.Constant))
        return None if ok else "L-REFUSE"
    if template == "L-IDENTITY":
        text = ast.unparse(body[0]) if len(body) == 1 else ""
        return None if text in ("return self is other", "return id(self)") else "L-IDENTITY"
    if template == "D-VALIDATE":
        ok = (len(body) == 1 and isinstance(body[0], ast.If) and isinstance(body[0].test, ast.UnaryOp)
              and isinstance(body[0].test.op, ast.Not) and isinstance(body[0].test.operand, ast.Call)
              and [ast.unparse(a) for a in body[0].test.operand.args] == ["self"] and not body[0].orelse
              and len(body[0].body) == 1 and isinstance(body[0].body[0], ast.Raise)
              and isinstance(body[0].body[0].exc.args[0], ast.Constant))
        return None if ok else "D-VALIDATE"
    return f"unknown template {template}"


def textwrap_dedent(source: str) -> str:
    import textwrap
    return textwrap.dedent(source)


CHECKPOINT_PREFIXES = ("CALL",)
CHECKPOINT_EXACT = {"RESUME", "JUMP_BACKWARD", "SEND", "YIELD_VALUE", "CALL_FUNCTION_EX"}
HANDLER_ALLOWED = {"PUSH_EXC_INFO", "CHECK_EXC_MATCH", "POP_JUMP_IF_FALSE", "POP_JUMP_IF_TRUE", "STORE_FAST", "LOAD_FAST",
                   "LOAD_FAST_BORROW", "LOAD_FAST_LOAD_FAST", "LOAD_FAST_BORROW_LOAD_FAST_BORROW", "LOAD_CONST",
                   "LOAD_SMALL_INT", "STORE_ATTR", "COPY", "SWAP", "POP_TOP", "RERAISE", "RAISE_VARARGS", "POP_EXCEPT",
                   "NOP", "CACHE", "EXTENDED_ARG", "NOT_TAKEN", "LOAD_GLOBAL", "BUILD_TUPLE", "DELETE_FAST",
                   "JUMP_FORWARD", "LOAD_COMMON_CONSTANT", "STORE_FAST_STORE_FAST", "STORE_FAST_LOAD_FAST"}
OUTSIDE_ALLOWED = {"RESUME", "NOP", "RETURN_GENERATOR", "POP_TOP", "CACHE", "EXTENDED_ARG", "NOT_TAKEN", "RETURN_VALUE",
                   "RETURN_CONST",
                   # CPython 3.14 的 await 收尾：CLEANUP_THROW 之后的回跳不在任何异常表项内；它不检查 eval breaker、
                   # 不存储局部，因此不构成 [B] 要排除的“受保护区外的检查点或局部存储”（原 [B] 白名单早于 3.14 的布局）
                   "JUMP_BACKWARD_NO_INTERRUPT"}


def is_checkpoint(instruction) -> bool:
    name = instruction.opname
    if name == "RESUME":
        return (instruction.arg or 0) & 3 < 2
    if name.startswith("CALL_INTRINSIC"):
        return False
    return name in CHECKPOINT_EXACT or name.startswith(CHECKPOINT_PREFIXES)


def fatal_handler_ranges(code):
    """返回 ``(protected, handler_start)``：受保护区（偏移集合）与规范致命处理体的起点。"""
    instructions = list(dis.get_instructions(code))
    by_offset = {i.offset: i for i in instructions}
    entries = dis.Bytecode(code).exception_entries
    handler_start = None
    for entry in entries:
        target = by_offset.get(entry.target)
        if target is None or target.opname != "PUSH_EXC_INFO":
            continue
        following = [i for i in instructions if i.offset > entry.target][:6]
        names = {i.argval for i in following if i.opname == "LOAD_GLOBAL"}
        if {"KeyboardInterrupt", "SystemExit", "GeneratorExit"} <= {str(n).replace("NULL + ", "") for n in names}:
            handler_start = entry.target
            break
    if handler_start is None:
        return None, None
    # 受保护区 = 以规范致命处理体为目标的表项，加上“处理体自身位于受保护区内”的表项（await 的 CLEANUP_THROW）的闭包
    protected = set()
    for entry in entries:
        if entry.target == handler_start:
            protected.update(range(entry.start, entry.end))
    changed = True
    while changed:
        changed = False
        for entry in entries:
            if entry.target in protected and not set(range(entry.start, entry.end)) <= protected:
                protected.update(range(entry.start, entry.end))
                changed = True
    return protected, handler_start


def fatal_clause_body(code):
    """拥有者处理体（同一 try 上可能有多个 except 子句）：返回致命子句从 ``LOAD_GLOBAL KeyboardInterrupt`` 到
    ``RAISE_VARARGS 0`` 的指令列表；找不到则 ``None``。"""
    instructions = list(dis.get_instructions(code))
    for index, instruction in enumerate(instructions):
        if instruction.opname == "LOAD_GLOBAL" and str(instruction.argval).endswith("KeyboardInterrupt"):
            body = []
            for following in instructions[index:]:
                body.append(following)
                if following.opname == "RAISE_VARARGS" and following.arg == 0:
                    return body
            return None
    return None


def bytecode_problem(function, params) -> str | None:
    code = function.__code__
    if set(code.co_varnames) != set(params) | {"_fe"}:
        return f"co_varnames {code.co_varnames} != parameters + _fe"
    if code.co_cellvars or code.co_freevars:
        return "cell / free variables"
    protected, handler_start = fatal_handler_ranges(code)
    if handler_start is None:
        return "no canonical fatal handler found in the exception table"
    for instruction in dis.get_instructions(code):
        offset = instruction.offset
        if offset >= handler_start:
            if is_checkpoint(instruction) or instruction.opname not in HANDLER_ALLOWED | {"CALL_INTRINSIC_1", "RERAISE",
                                                                                           "LOAD_COMMON_CONSTANT"}:
                if is_checkpoint(instruction):
                    return f"checkpoint {instruction.opname}@{offset} in the fatal handler region"
            continue
        if offset in protected:
            continue
        if instruction.opname not in OUTSIDE_ALLOWED:
            return f"{instruction.opname}@{offset} outside the protected region"
    return None
