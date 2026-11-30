"""G1-04：在 deadline 定时器回调 ``_transport.<locals>._expire`` 的每一个指令位置注入 KeyboardInterrupt（该回调在所有
致命处理体之外由事件循环直接调用），审计逃出事件循环的异常。子进程运行；``strong-ref`` 变异 = 闭包强引用任务（红孪生）。

    python expire_probe.py <none|strong-ref>   → 一行 JSON：{"offsets", "fired", "violations", "findings"}
"""

import asyncio
import dis
import importlib.abc
import importlib.machinery
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
WEAK = "                    task_ref().cancel()\n"
# 红孪生 = 修复前的形状：回调直接引用自由变量 task（闭包单元出现在回调帧的局部中）
MUTATIONS = {"none": lambda text: text,
             "strong-ref": lambda text: text.replace(WEAK, "                    task.cancel()\n")}
MUTATION = sys.argv[1]


class _Loader(importlib.machinery.SourceFileLoader):
    def get_code(self, fullname):
        source = self.get_data(self.path).decode("utf-8").replace("\r\n", "\n")   # 检出可能是 CRLF
        mutated = MUTATIONS[MUTATION](source)
        if self.path.endswith("host_client.py") and MUTATION != "none" and mutated == source:
            raise SystemExit("mutation did not apply")
        return compile(mutated, self.path, "exec", dont_inherit=True)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if not name.startswith("fc2_amane_batch"):
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is not None and spec.origin and spec.origin.endswith(".py"):
            spec.loader = _Loader(name, spec.origin)
        return spec


sys.meta_path.insert(0, _Finder())
sys.dont_write_bytecode = True

from fc2_amane_batch import AmaneHostClient, AmaneHostConfig, AmaneHostCredential, host_client  # noqa: E402
from amane_batch.audit_support import sensitive_paths  # noqa: E402
from amane_batch.faultnet import FakeAmane, Fault  # noqa: E402

TOKEN = "expire-probe-token-" + "Q" * 16
EXPIRE = next(c for c in host_client.AmaneHostClient._transport.__code__.co_consts
              if isinstance(c, types.CodeType) and c.co_name == "_expire")
OFFSETS = [i.offset for i in dis.get_instructions(EXPIRE)]
state = {"target": None, "fired": False}


def on_instruction(code, offset):
    if code is EXPIRE and offset == state["target"] and not state["fired"]:
        state["fired"] = True
        raise KeyboardInterrupt("expire-probe")
    return None


RESUME_OFFSET = next(i.offset for i in dis.get_instructions(EXPIRE) if i.opname == "RESUME")


def on_start(code, _offset):
    # G1D-05：INSTRUCTION 事件不报告 RESUME；函数入口的 RESUME 用 PY_START 注入（与 V-FATAL 工具同一方法）
    if code is EXPIRE and state["target"] == RESUME_OFFSET and not state["fired"]:
        state["fired"] = True
        raise KeyboardInterrupt("expire-probe")
    return None


sys.monitoring.use_tool_id(5, "expire-probe")
sys.monitoring.register_callback(5, sys.monitoring.events.INSTRUCTION, on_instruction)
sys.monitoring.register_callback(5, sys.monitoring.events.PY_START, on_start)
sys.monitoring.set_local_events(5, EXPIRE, sys.monitoring.events.INSTRUCTION | sys.monitoring.events.PY_START)


async def scenario():
    host = FakeAmane(token=TOKEN)
    host.faults.append(Fault("GET", "/api/tasks/worker", "dribble", arg=0.05))   # 由 P6 的请求 deadline 触发 _expire
    await host.start()
    client = AmaneHostClient(AmaneHostConfig(host.base_url, AmaneHostCredential(TOKEN), request_timeout_seconds=0.4,
                                             acknowledge_host_metadata_writes=True))
    try:
        await client.probe_worker()
    except Exception:
        pass


result = {"mutation": MUTATION, "offsets": len(OFFSETS), "fired": 0, "violations": 0, "findings": [],
          "resume_fired": False}
for offset in OFFSETS:
    state.update(target=offset, fired=False)
    loop = asyncio.new_event_loop()
    caught = None
    try:
        loop.run_until_complete(scenario())
    except KeyboardInterrupt as exc:
        caught = exc
    if state["fired"]:
        result["fired"] += 1
        if offset == RESUME_OFFSET:
            result["resume_fired"] = True
    if caught is not None:
        found = sensitive_paths(caught, token=TOKEN, skip_frames=(on_instruction.__code__, on_start.__code__))
        if found:
            result["violations"] += 1
            result["findings"].append([offset, sorted(set(found))])
    caught = None
    for task in asyncio.all_tasks(loop):
        task.cancel()
    try:
        loop.run_until_complete(asyncio.sleep(0.05))
    except BaseException:
        pass
    loop.close()
print(json.dumps(result))
