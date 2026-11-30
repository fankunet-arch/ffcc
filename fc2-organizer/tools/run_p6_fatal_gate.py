#!/usr/bin/env python3
"""V-FATAL（R6.1 §2；R5-R5-03 的 k = 1 穷举检查点注入，对真实实现执行）。

    python tools/run_p6_fatal_gate.py --out <evidence.json> [--occurrences first,second,last] [--scenarios S1,S2,...]

分母：``fc2_amane_batch`` 全部代码对象上由 ``dis`` 静态求得的检查点（RESUME oparg&3<2、JUMP_BACKWARD、CALL 族）。
每个场景先做一次记录运行（统计每个点的出现次数），再对每个（点, 出现序号）各做一次注入运行：
* RESUME / JUMP_BACKWARD：在该指令执行之前抛出（与真实投递位置相同）；
* CALL：被调完成之后、在下一条指令处抛出（“返回后、归属 CALL”）——仅当下一条指令与 CALL 落在同一异常表处理区；
  否则在 CALL 之前、以 CALL 的偏移抛出并标注 ``pre-call-substitute``（不制造真实信号不可能产生的暴露）。
每次注入运行断言：① 同一实例且 type / args 不变；② 异常图不可达带 Authorization 的 Request、令牌（相等但身份不同的探针）
或响应体 canary；③ 注入之后该 attempt 的 HTTP 请求数 = 0；④ 无仍处于活动状态的 deadline 定时器、无多余 task。
未被执行到的点逐点列为 NOT_VERIFIED（R6.1 §2.5）；工具自检：错目标必须全部 UNREACHED。
"""

from __future__ import annotations

import argparse
import asyncio
import dis
import gc
import json
import sys
import time
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "tests")]

# 红孪生：在导入被测包之前安装一个只改写 fc2_amane_batch 源码的加载器（证明 V-FATAL 能够变红）
MUTANTS = {
    "no-scrub": lambda text: text.replace("_fe.__traceback__ = None", "pass"),
    # S12 的红孪生：Facade 的 __aexit__ 不履行关闭责任（RC-R55-04 第 3 条）
    "facade-exit-no-close": lambda text: text.replace(
        "    async def _aexit(self, exc_type, exc, tb):\n        await self._aclose()",
        "    async def _aexit(self, exc_type, exc, tb):\n        pass"),
    # G1D2-02 的红孪生：门面置 _closed 但不关闭它拥有的 client
    "facade-aclose-keeps-client": lambda text: text.replace(
        "        self._closed = True\n        await self._client.aclose()\n",
        "        self._closed = True\n"),
}
if "--mutant" in sys.argv:
    import importlib.abc
    import importlib.machinery

    _mutate = MUTANTS[sys.argv[sys.argv.index("--mutant") + 1]]

    class _MutatingLoader(importlib.machinery.SourceFileLoader):
        def get_code(self, fullname):  # 绕过 __pycache__：每次都从改写后的源码编译
            return compile(_mutate(self.get_data(self.path).decode("utf-8").replace("\r\n", "\n")), self.path, "exec",
                           dont_inherit=True)

    class _MutatingFinder(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if not name.startswith("fc2_amane_batch"):
                return None
            spec = importlib.machinery.PathFinder.find_spec(name, path)
            if spec is not None and spec.origin and spec.origin.endswith(".py"):
                spec.loader = _MutatingLoader(name, spec.origin)
            return spec

    sys.meta_path.insert(0, _MutatingFinder())
    sys.dont_write_bytecode = True

import httpx  # noqa: E402
import httpcore  # noqa: E402

import fc2_amane_batch  # noqa: E402
from fc2_amane_batch import (  # noqa: E402
    AmaneAggregationEngine,
    AmaneHostClient,
    AmaneHostConfig,
    AmaneHostCredential,
)
from fc2_amane_batch import _lifecycle, _mapping, _wire, audit, config, credential, engine, errors, facade, host_client, models  # noqa: E402

from amane_batch.faultnet import Behaviour, FakeAmane, Fault  # noqa: E402

TOOL_ID = 4
TOKEN = "fatal-gate-token-" + "Q" * 20
BODY_CANARY = b"CANARY-BODY"
NUMBER = "FC2-1234567"
MODULES = (fc2_amane_batch, _lifecycle, _mapping, _wire, audit, config, credential, engine, errors, facade, host_client, models)


# ------------------------------------------------------------------------------------------ static denominator

def p6_code_objects():
    seen = {}

    def walk(code):
        if id(code) in seen:
            return
        seen[id(code)] = code
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                walk(const)

    for module in MODULES:
        for value in vars(module).values():
            candidates = []
            if isinstance(value, types.FunctionType) and value.__module__.startswith("fc2_amane_batch"):
                candidates.append(value)
            if isinstance(value, type) and value.__module__.startswith("fc2_amane_batch"):
                for raw in vars(value).values():
                    if isinstance(raw, (staticmethod, classmethod)):
                        raw = raw.__func__
                    if isinstance(raw, property):
                        raw = raw.fget
                    if isinstance(raw, types.FunctionType) and raw.__module__.startswith("fc2_amane_batch"):
                        candidates.append(raw)
            for function in candidates:
                walk(function.__code__)
    return [c for c in seen.values() if c.co_filename.startswith(str(REPO / "src" / "fc2_amane_batch"))]


def handler_of(code, offset):
    for entry in dis.Bytecode(code).exception_entries:
        if entry.start <= offset < entry.end:
            return entry.target
    return None


def checkpoints(code):
    """返回 [(offset, kind, inject_offset, mode)]。"""
    instructions = list(dis.get_instructions(code))
    out = []
    for index, instruction in enumerate(instructions):
        name = instruction.opname
        if name == "RESUME" and (instruction.arg or 0) & 3 < 2:
            # G1-03：3.14 的 INSTRUCTION 事件不报告 RESUME。函数入口（oparg 0）= PY_START 事件；yield 之后（oparg 1，
            # 只出现在生成器代码对象中）= PY_RESUME 事件。在这两个事件的回调中抛出 = 在该 RESUME 处、任何代码执行之前投递。
            mode = "py-start" if (instruction.arg or 0) & 3 == 0 else "py-resume"
            out.append((instruction.offset, "RESUME", instruction.offset, mode))
        elif name == "JUMP_BACKWARD":
            out.append((instruction.offset, "JUMP_BACKWARD", instruction.offset, "at"))
        elif (name.startswith("CALL") and not name.startswith("CALL_INTRINSIC")) or name == "CALL_FUNCTION_EX":
            following = instructions[index + 1] if index + 1 < len(instructions) else None
            if following is not None and handler_of(code, following.offset) == handler_of(code, instruction.offset):
                out.append((instruction.offset, "CALL", following.offset, "after-call"))
            else:
                out.append((instruction.offset, "CALL", instruction.offset, "pre-call-substitute"))
    return out


# ------------------------------------------------------------------------------------------ monitoring

class Injector:
    def __init__(self, codes):
        self.codes = {id(c): c for c in codes}
        self.counts: dict[tuple[int, int], int] = {}
        self.target = None          # (code id, offset, occurrence)
        self.fired = None
        self.exception = None
        self.record_offsets: dict[int, set[int]] = {}

    def install(self, record_offsets, resume_offsets):
        self.record_offsets = record_offsets
        self.resume_offsets = resume_offsets          # code id -> (入口 RESUME 偏移 | None, yield 后 RESUME 偏移集合)
        events = sys.monitoring.events
        sys.monitoring.use_tool_id(TOOL_ID, "v-fatal")
        sys.monitoring.register_callback(TOOL_ID, events.INSTRUCTION, self._on_instruction)
        sys.monitoring.register_callback(TOOL_ID, events.PY_START, self._on_start)
        sys.monitoring.register_callback(TOOL_ID, events.PY_RESUME, self._on_resume)
        for code in self.codes.values():
            mask = events.INSTRUCTION
            entry, after_yield = resume_offsets.get(id(code), (None, ()))
            if entry is not None:
                mask |= events.PY_START
            if after_yield:
                mask |= events.PY_RESUME
            sys.monitoring.set_local_events(TOOL_ID, code, mask)

    def uninstall(self):
        events = sys.monitoring.events
        for code in self.codes.values():
            sys.monitoring.set_local_events(TOOL_ID, code, 0)
        for event in (events.INSTRUCTION, events.PY_START, events.PY_RESUME):
            sys.monitoring.register_callback(TOOL_ID, event, None)
        sys.monitoring.free_tool_id(TOOL_ID)

    def _on_start(self, code, _offset):
        entry = self.resume_offsets.get(id(code), (None, ()))[0]
        if entry is None:
            return None
        return self._hit(code, entry)

    def _on_resume(self, code, _offset):
        after_yield = self.resume_offsets.get(id(code), (None, ()))[1]
        if len(after_yield) != 1:
            return None   # 多个 yield 点无法从 PY_RESUME 区分（计为未到达，而不是猜测）
        return self._hit(code, next(iter(after_yield)))

    def _hit(self, code, offset):
        key = (id(code), offset)
        count = self.counts.get(key, 0) + 1
        self.counts[key] = count
        target = self.target
        if target is not None and self.fired is None and target[0] == id(code) and target[1] == offset and target[2] == count:
            self.fired = (code.co_qualname, offset, count, time.monotonic())
            exception = self.exception
            code = offset = target = None
            raise exception
        return None

    def reset(self, target=None, exception=None):
        self.counts = {}
        self.target = target
        self.fired = None
        self.exception = exception

    def disarm(self):
        """运行结束：只解除目标，保留出现次数（记录运行要读取它们）。"""
        self.target = None
        self.exception = None

    def _on_instruction(self, code, offset):
        wanted = self.record_offsets.get(id(code))
        if wanted is None or offset not in wanted:
            return sys.monitoring.DISABLE
        key = (id(code), offset)
        count = self.counts.get(key, 0) + 1
        self.counts[key] = count
        target = self.target
        if target is not None and self.fired is None and target[0] == id(code) and target[1] == offset and target[2] == count:
            self.fired = (code.co_qualname, offset, count, time.monotonic())
            exception = self.exception
            code = offset = target = None
            raise exception
        return None


# ------------------------------------------------------------------------------------------ audit

def _owners():
    return (AmaneHostClient, AmaneAggregationEngine, AmaneHostConfig, AmaneHostCredential, httpx.AsyncClient,
            host_client._BearerAuth, fc2_amane_batch.AmaneBatchIntegration)


def reachable_sensitive(exception, token_probe: str):
    """与测试共用同一个审计器（``tests/amane_batch/audit_support.py``）：遍历范围恰为保护面 G(E)——异常（含 C 级槽位）、
    链、args、notes、``__dict__`` 与 traceback 链上本包 / 第三方 / 标准库帧的局部；不进入全局、调用方帧与所有权对象；
    跳过注入器自身的回调帧；截断会被报告为 ``AUDIT-INCOMPLETE``（不是通过）。"""
    from amane_batch.audit_support import sensitive_paths
    return sensitive_paths(exception, token=token_probe, canaries=(BODY_CANARY,),
                           skip_frames=tuple(f.__code__ for f in (Injector._on_instruction, Injector._on_start,
                                                                  Injector._on_resume, Injector._hit)))


# ------------------------------------------------------------------------------------------ scenarios

#: G1-04：定时器回调 _expire 在所有致命处理体之外由事件循环调用，注入其中的异常逃出事件循环；它由
#: tests/amane_batch/expire_probe.py 在每个偏移上单独验证（含红孪生），本工具不对它注入（逐点列为 DELEGATED）。
DELEGATED = {"AmaneHostClient._transport.<locals>._expire": "tests/amane_batch/expire_probe.py (G1-04)"}
#: 已登记的局限（原合同 L6-31 / GOV-R5R3-CRED；Owner 事项 OD-1 待签署，阻断发布）：致命异常落在
#: AmaneHostCredential.__init__ 入口 RESUME 时，跳板帧的形参 token 在 traceback 中可达。只在“该点 + 只有令牌文本”时归入此类，
#: 单独计数与报告，不计为通过。
KNOWN_LIMITATIONS = {("AmaneHostCredential.__init__", 0): "L6-31 / GOV-R5R3-CRED (OD-1 pending)"}
CANCEL_MODE = {"S6-caller-cancel"}
FACADE_MODE = {"S11-facade-preview", "S12-facade-async-with"}
#: 原合同 RC-R55-04 第 3 条：Facade ``async with`` 的致命退出必须经 __aexit__ / aclose 关闭，且原异常实例传到外层
FACADE_CM = {"S12-facade-async-with"}
#: 关闭路径本身：致命异常落在这里时，关闭被该致命异常打断——合同同一条的末句：“关闭本身遇到新的 Fatal 时，遵守既有 F3 的
#: 新 Fatal 传播规则”。这些注入仍然检查同一实例 / 不可达 / 无后续 I/O，只是不要求“已关闭”；单独计数（close_path_fatal）。
CLOSE_PATH = {"AmaneBatchIntegration.__aexit__", "AmaneBatchIntegration._aexit", "AmaneBatchIntegration._aclose",
              "AmaneBatchIntegration.aclose", "AmaneHostClient.aclose", "AmaneHostClient._aclose"}


def scenario_setup(name):
    host = FakeAmane(token=TOKEN)
    overrides = dict(request_timeout_seconds=2.0, poll_interval_seconds=0.05, aggregate_deadline_seconds=3.0,
                     cancel_budget_seconds=0.6)
    canary = (500, {"detail": "CANARY-BODY"})
    if name == "S6-caller-cancel":
        host.behaviours[NUMBER] = Behaviour(final="hold")
    elif name == "S7-metadata-failure":
        host.behaviours[NUMBER] = Behaviour(polls=1)
        host.faults.append(Fault("GET", r"/api/metadata/\d+", "body", arg=canary))
    elif name == "S8-cancel-post-failure":
        host.behaviours[NUMBER] = Behaviour(final="hold")
        overrides["aggregate_deadline_seconds"] = 1.0
        host.faults.append(Fault("POST", "/api/tasks/batch", "body", arg=canary))
    elif name == "S9-task-vanished":
        host.behaviours[NUMBER] = Behaviour(final="vanish")
    elif name == "S10-request-deadline":
        host.behaviours[NUMBER] = Behaviour(polls=2)
        overrides["request_timeout_seconds"] = 0.4
        host.faults.append(Fault("GET", r"/api/tasks/\d+", "dribble", arg=0.05))
    elif name in ("S11-facade-preview", "S12-facade-async-with"):
        host.behaviours[NUMBER] = Behaviour(polls=1)
    elif name == "S1-success":
        host.behaviours[NUMBER] = Behaviour(polls=2)
    elif name == "S2-observation-failure-cleanup":
        host.behaviours[NUMBER] = Behaviour(final="hold")
        for nth in (1, 2, 3):
            host.faults.append(Fault("GET", r"/api/tasks/\d+", "body", nth=nth, arg=(503, {"detail": "CANARY-BODY"})))
    elif name == "S3-submit-failure":
        host.faults.append(Fault("POST", "/api/tasks", "body", arg=(500, {"detail": "CANARY-BODY"})))
    elif name == "S4-deadline-cleanup":
        host.behaviours[NUMBER] = Behaviour(final="hold")
        overrides["aggregate_deadline_seconds"] = 1.0
    elif name == "S5-done-precheck-failure":
        host.behaviours[NUMBER] = Behaviour(field_sources={"title": "javdb"})
    return host, overrides


async def one_run(name, injector, target, exception):
    host, overrides = scenario_setup(name)
    await host.start()
    loop = asyncio.get_running_loop()
    before_tasks = set(asyncio.all_tasks())
    client = owner = None
    caught = None
    cancel_handle = None
    workdir = None
    entered_cm = False
    # G1-03：计数与注入从构造之前开始（凭据 / 配置 / client / engine / 门面的构造都在注入窗口内）
    injector.reset(target, exception)
    try:
        if name in FACADE_MODE:
            import tempfile
            from fc2_organizer.images.transport import HttpxImageClient
            workdir = Path(tempfile.mkdtemp(prefix="vfatal-"))
            (workdir / "src").mkdir()
            (workdir / "lib").mkdir()
            (workdir / "src" / "FC2-PPV-1234567.mp4").write_bytes(b"v" * 64)
            images = HttpxImageClient(transport=httpx.MockTransport(lambda request: httpx.Response(404)))
            owner = fc2_amane_batch.AmaneBatchIntegration(
                AmaneHostConfig(host.base_url, AmaneHostCredential(TOKEN), acknowledge_host_metadata_writes=True,
                                **overrides), images, str(workdir / "lib"))
            if name in FACADE_CM:
                async with owner as entered:
                    entered_cm = True
                    await entered.preview_root(str(workdir / "src"))
            else:
                await owner.preview_root(str(workdir / "src"))
        else:
            client = AmaneHostClient(AmaneHostConfig(host.base_url, AmaneHostCredential(TOKEN),
                                                     acknowledge_host_metadata_writes=True, **overrides))
            eng = AmaneAggregationEngine(client)
            if name in CANCEL_MODE:
                cancel_handle = loop.call_later(0.3, asyncio.current_task().cancel)
            await eng.aggregate(NUMBER)
    except BaseException as error:  # noqa: BLE001
        caught = error
    if cancel_handle is not None:
        cancel_handle.cancel()
    while asyncio.current_task().cancelling():
        asyncio.current_task().uncancel()
    if name in CANCEL_MODE and isinstance(caught, asyncio.CancelledError):
        caught = None      # 调用方自己的取消：正常结果
    injector.disarm()
    fired = injector.fired
    result = {"fired": fired is not None}
    if target is not None and fired is not None:
        problems = []
        if caught is not exception:
            problems.append(f"different exception reached the caller: {type(caught).__name__}")
        elif type(caught) is not type(exception) or caught.args != ("v-fatal",):
            problems.append("type / args changed")
        probe = "".join(TOKEN)  # equal but distinct
        findings = reachable_sensitive(caught, probe) if caught is exception else []
        problems.extend(findings)
        after = [r for r in host.ledger if r["t"] > fired[3]]
        if after:
            problems.append(f"{len(after)} HTTP request(s) after the fatal exception")
        handles = [h for h in getattr(loop, "_scheduled", []) if not h.cancelled()
                   and getattr(h._callback, "__qualname__", "").endswith("_expire")
                   and h._callback.__closure__ and any(isinstance(c.cell_contents, list) and c.cell_contents == [True]
                                                       for c in h._callback.__closure__)]
        if handles:
            problems.append(f"{len(handles)} active deadline timer(s) left")
        # 只计 P6 代码创建 / 运行的 task（故障宿主自己的连接处理 task 不属于被测对象）
        package = str(REPO / "src" / "fc2_amane_batch")
        extra = [t for t in set(asyncio.all_tasks()) - before_tasks - {asyncio.current_task()}
                 if getattr(getattr(t.get_coro(), "cr_code", None), "co_filename", "").startswith(package)]
        if extra:
            problems.append(f"{len(extra)} extra P6 task(s)")
        if name in FACADE_CM and entered_cm and owner is not None:
            if fired[0] in CLOSE_PATH:
                result["close_path_fatal"] = True
            elif not owner._closed:
                problems.append("facade async-with fatal exit did not close the facade")
            elif not (owner._client._closed and owner._client._http.is_closed):
                # G1D2-02：门面标志之外，再确认它拥有的 client 与底层 httpx.AsyncClient 确实已关闭
                problems.append("facade async-with fatal exit did not close the owned client / transport")
        result["problems"] = problems
    for closable in (client, owner):
        if closable is not None:
            try:
                await closable.aclose()
            except BaseException:  # noqa: BLE001 - OPTION A: the owner closes after a fatal
                pass
    await host.stop()
    if workdir is not None:
        import shutil
        shutil.rmtree(workdir, ignore_errors=True)
    return result


async def record(name, injector):
    await one_run(name, injector, None, None)
    return dict(injector.counts)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--occurrences", default="first,second,last")
    parser.add_argument("--scenarios", default="S1-success,S2-observation-failure-cleanup,S3-submit-failure,"
                                               "S4-deadline-cleanup,S5-done-precheck-failure,S6-caller-cancel,"
                                               "S7-metadata-failure,S8-cancel-post-failure,S9-task-vanished,"
                                               "S10-request-deadline,S11-facade-preview,S12-facade-async-with")
    parser.add_argument("--mutant", choices=sorted(MUTANTS), help="红孪生：被测源码在导入时被改写（期望 violations > 0）")
    options = parser.parse_args()
    codes = p6_code_objects()
    plan = {id(c): checkpoints(c) for c in codes}
    record_offsets = {cid: {p[2] for p in points if p[3] not in ("py-start", "py-resume")} for cid, points in plan.items()}
    resume_offsets = {cid: (next((p[0] for p in points if p[3] == "py-start"), None),
                            {p[0] for p in points if p[3] == "py-resume"}) for cid, points in plan.items()}
    denominator = [(c.co_qualname, p[0], p[1], p[3]) for c in codes for p in plan[id(c)]]
    injector = Injector(codes)
    injector.install(record_offsets, resume_offsets)
    runs = []
    reached: set[tuple[str, int]] = set()
    delegated: set[tuple[str, int]] = set()
    started = time.time()
    try:
        # 工具自检：错目标必须 UNREACHED
        selfcheck = asyncio.run(one_run("S1-success", injector, (0, -1, 1), KeyboardInterrupt("v-fatal")))
        for name in options.scenarios.split(","):
            counts = asyncio.run(record(name, injector))
            for code in codes:
                for offset, kind, inject_at, mode in plan[id(code)]:
                    total = counts.get((id(code), inject_at), 0)
                    if not total:
                        continue
                    reached.add((code.co_qualname, offset))
                    if code.co_qualname in DELEGATED:
                        delegated.add((code.co_qualname, offset))
                        continue
                    wanted = {"first": 1, "second": 2, "last": total}
                    occurrences = sorted({wanted[o] for o in options.occurrences.split(",") if wanted[o] <= total})
                    for occurrence in occurrences:
                        exception = KeyboardInterrupt("v-fatal")
                        try:
                            outcome = asyncio.run(one_run(name, injector, (id(code), inject_at, occurrence), exception))
                        except BaseException as escaped:  # noqa: BLE001 - 逃出事件循环 = 违例（未被本包的处理体接住）
                            injector.disarm()
                            outcome = {"fired": injector.fired is not None,
                                       "problems": [f"escaped the event loop: {type(escaped).__name__}"]}
                        runs.append({"scenario": name, "code": code.co_qualname, "offset": offset, "kind": kind,
                                     "mode": mode, "occurrence": occurrence, "of": total, **outcome})
            print(f"{name}: {len(runs)} runs so far ({time.time() - started:.0f}s)", flush=True)
    finally:
        injector.uninstall()
    fired = [r for r in runs if r["fired"]]
    unfired = [r for r in runs if not r["fired"]]
    known = [r for r in fired if r.get("problems") and (r["code"], r["offset"]) in KNOWN_LIMITATIONS
             and set(r["problems"]) == {"token text"}]
    violations = [r for r in fired if r.get("problems") and r not in known]
    unreached = sorted({(q, o) for q, o, _k, _m in denominator} - reached)
    all_modes = ("py-start", "py-resume", "at", "after-call", "pre-call-substitute")
    # 正向对照（G1-03）：分母中出现的每一种注入模式，至少一次真实触发
    fired_by_mode = {m: sum(1 for r in fired if r["mode"] == m) for m in all_modes}
    denominator_by_mode = {m: sum(1 for p in denominator if p[3] == m) for m in all_modes}
    reached_by_mode = {m: sum(1 for q, o, _k, md in denominator if md == m and (q, o) in reached) for m in all_modes}
    # G1D-03：分母中存在的模式必须至少真实触发一次（整类未到达也算失败，不能空过）
    positive_control_failures = [m for m in all_modes if denominator_by_mode[m] and not fired_by_mode[m]]
    import subprocess
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--", "src/fc2_amane_batch"],
                                capture_output=True, text=True).stdout.strip())
    document = {
        "kind": "P6-C1 V-FATAL (k=1, checkpoint model, real implementation)", "mutant": options.mutant,
        "code_head": head, "package_dirty": dirty,   # G1-08：证据绑定代码版本
        "python": sys.version.split()[0], "selfcheck_wrong_target_fired": selfcheck["fired"],
        "scenarios": options.scenarios.split(","),
        "denominator_points": len(denominator), "reached_points": len(reached), "unreached_points": len(unreached),
        "delegated_points": len(delegated), "delegated_to": DELEGATED,
        "injection_runs": len(runs), "fired": len(fired), "unfired": len(unfired), "violations": len(violations),
        "known_limitation_hits": len(known),
        "close_path_fatal_runs": sum(1 for r in fired if r.get("close_path_fatal")),
        "close_path_rule": "RC-R55-04 item 3: a fatal raised by the close itself propagates under F3; "
                           "such runs are still checked for identity / reachability / later I/O", "known_limitations": {f"{q}@{o}": why for (q, o), why in KNOWN_LIMITATIONS.items()},
        "known_limitation_details": known,
        "denominator_by_mode": denominator_by_mode, "reached_by_mode": reached_by_mode, "fired_by_mode": fired_by_mode,
        "positive_control_failures": positive_control_failures,
        "modes": {m: sum(1 for r in runs if r["mode"] == m) for m in all_modes},
        "violation_details": violations[:200], "unfired_details": unfired[:200],
        "unreached": [{"code": q, "offset": o} for q, o in unreached],
        "elapsed_s": round(time.time() - started, 1),
    }
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps(document, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: document[k] for k in ("denominator_points", "reached_points", "unreached_points",
                                                "delegated_points", "injection_runs", "fired", "unfired", "violations",
                                                "known_limitation_hits",
                                                "fired_by_mode", "positive_control_failures",
                                                "selfcheck_wrong_target_fired", "elapsed_s")}))
    if options.mutant:
        return 0 if violations else 1      # 红孪生：必须变红
    return 0 if not violations and not selfcheck["fired"] and not positive_control_failures else 1


if __name__ == "__main__":
    sys.exit(main())
