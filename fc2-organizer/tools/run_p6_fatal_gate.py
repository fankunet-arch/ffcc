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
            out.append((instruction.offset, "RESUME", instruction.offset, "at"))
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

    def install(self, record_offsets):
        self.record_offsets = record_offsets
        sys.monitoring.use_tool_id(TOOL_ID, "v-fatal")
        sys.monitoring.register_callback(TOOL_ID, sys.monitoring.events.INSTRUCTION, self._on_instruction)
        for code in self.codes.values():
            sys.monitoring.set_local_events(TOOL_ID, code, sys.monitoring.events.INSTRUCTION)

    def uninstall(self):
        for code in self.codes.values():
            sys.monitoring.set_local_events(TOOL_ID, code, 0)
        sys.monitoring.register_callback(TOOL_ID, sys.monitoring.events.INSTRUCTION, None)
        sys.monitoring.free_tool_id(TOOL_ID)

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
                           skip_frames=(Injector._on_instruction.__code__,))


# ------------------------------------------------------------------------------------------ scenarios

def scenario_setup(name):
    host = FakeAmane(token=TOKEN)
    overrides = dict(request_timeout_seconds=2.0, poll_interval_seconds=0.05, aggregate_deadline_seconds=3.0,
                     cancel_budget_seconds=0.6)
    if name == "S1-success":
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
    client = AmaneHostClient(AmaneHostConfig(host.base_url, AmaneHostCredential(TOKEN), acknowledge_host_metadata_writes=True,
                                             **overrides))
    eng = AmaneAggregationEngine(client)
    injector.reset(target, exception)
    caught = None
    try:
        await eng.aggregate(NUMBER)
    except BaseException as error:  # noqa: BLE001
        caught = error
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
        result["problems"] = problems
    try:
        await client.aclose()
    except BaseException:  # noqa: BLE001 - OPTION A: the owner closes after a fatal
        pass
    await host.stop()
    return result


async def record(name, injector):
    await one_run(name, injector, None, None)
    return dict(injector.counts)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--occurrences", default="first,second,last")
    parser.add_argument("--scenarios", default="S1-success,S2-observation-failure-cleanup,S3-submit-failure,"
                                               "S4-deadline-cleanup,S5-done-precheck-failure")
    parser.add_argument("--mutant", choices=sorted(MUTANTS), help="红孪生：被测源码在导入时被改写（期望 violations > 0）")
    options = parser.parse_args()
    codes = p6_code_objects()
    plan = {id(c): checkpoints(c) for c in codes}
    record_offsets = {cid: {p[2] for p in points} for cid, points in plan.items()}
    denominator = [(c.co_qualname, p[0], p[1], p[3]) for c in codes for p in plan[id(c)]]
    injector = Injector(codes)
    injector.install(record_offsets)
    runs = []
    reached: set[tuple[str, int]] = set()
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
                    wanted = {"first": 1, "second": 2, "last": total}
                    occurrences = sorted({wanted[o] for o in options.occurrences.split(",") if wanted[o] <= total})
                    for occurrence in occurrences:
                        exception = KeyboardInterrupt("v-fatal")
                        outcome = asyncio.run(one_run(name, injector, (id(code), inject_at, occurrence), exception))
                        runs.append({"scenario": name, "code": code.co_qualname, "offset": offset, "kind": kind,
                                     "mode": mode, "occurrence": occurrence, "of": total, **outcome})
            print(f"{name}: {len(runs)} runs so far ({time.time() - started:.0f}s)", flush=True)
    finally:
        injector.uninstall()
    fired = [r for r in runs if r["fired"]]
    unfired = [r for r in runs if not r["fired"]]
    violations = [r for r in fired if r.get("problems")]
    unreached = sorted({(q, o) for q, o, _k, _m in denominator} - reached)
    document = {
        "kind": "P6-C1 V-FATAL (k=1, checkpoint model, real implementation)", "mutant": options.mutant,
        "python": sys.version.split()[0], "selfcheck_wrong_target_fired": selfcheck["fired"],
        "denominator_points": len(denominator), "reached_points": len(reached), "unreached_points": len(unreached),
        "injection_runs": len(runs), "fired": len(fired), "unfired": len(unfired), "violations": len(violations),
        "modes": {m: sum(1 for r in runs if r["mode"] == m) for m in ("at", "after-call", "pre-call-substitute")},
        "violation_details": violations[:200], "unfired_details": unfired[:200],
        "unreached": [{"code": q, "offset": o} for q, o in unreached],
        "elapsed_s": round(time.time() - started, 1),
    }
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps(document, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: document[k] for k in ("denominator_points", "reached_points", "unreached_points", "injection_runs",
                                                "fired", "unfired", "violations", "modes", "selfcheck_wrong_target_fired",
                                                "elapsed_s")}))
    if options.mutant:
        return 0 if violations else 1      # 红孪生：必须变红
    return 0 if not violations and not selfcheck["fired"] else 1


if __name__ == "__main__":
    sys.exit(main())
