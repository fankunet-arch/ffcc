"""在子进程中以“源码改写”的方式运行 fc2_amane_batch 的取消归属场景（红孪生用；被测包在导入时被改写，绕过 pyc 缓存）。

    python mutant_run.py <mutation|none> <scenario>   → 打印一行 JSON 结果
"""

import asyncio
import importlib.abc
import importlib.machinery
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

CLASSIFY = "        if task.cancelling() > base or (ce_seen and not fired[0]):"
MUTATIONS = {
    "none": lambda text: text,
    # 只按 fired 判定超时：外部取消与 deadline 同时存在时被转换成 HOST_TIMEOUT
    "fired-only": lambda text: text.replace(CLASSIFY, "        if ce_seen and not fired[0]:"),
    # 不撤销自己的取消请求：取消计数泄漏
    "no-uncancel": lambda text: text.replace("        if fired[0]:\n            task.uncancel()\n", ""),
    # 无条件撤销：抹掉调用方的取消
    "always-uncancel": lambda text: text.replace("        if fired[0]:\n            task.uncancel()\n",
                                                 "        task.uncancel()\n"),
}
MUTATE = MUTATIONS[sys.argv[1]]


class _Loader(importlib.machinery.SourceFileLoader):
    def get_code(self, fullname):
        source = self.get_data(self.path).decode("utf-8").replace("\r\n", "\n")   # 检出可能是 CRLF
        mutated = MUTATE(source)
        if self.path.endswith("host_client.py") and sys.argv[1] != "none" and mutated == source:
            raise SystemExit("mutation did not apply")  # 红孪生必须证明改写确实发生（EL-016）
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

from fc2_amane_batch import AmaneHostClient, AmaneHostConfig, AmaneHostCallError, AmaneHostCredential  # noqa: E402
from amane_batch.faultnet import FakeAmane, Fault  # noqa: E402


async def scenario(name):
    host = FakeAmane(token="t" * 20)
    if name in ("deadline-only", "deadline-and-caller"):
        # 必须由 P6 的总 deadline（而不是 httpx 的每阶段超时 t/4）终止：滴灌响应头，每 0.05 s 一个字节（< 0.1 s）
        host.faults.append(Fault("GET", "/api/tasks/worker", "dribble", arg=0.05))
    else:
        host.faults.append(Fault("GET", "/api/tasks/worker", "stall", arg=30))
    await host.start()
    timeout = 0.4 if name in ("deadline-only", "deadline-and-caller") else 10.0
    client = AmaneHostClient(AmaneHostConfig(host.base_url, AmaneHostCredential("t" * 20), request_timeout_seconds=timeout,
                                             acknowledge_host_metadata_writes=True))
    out = {}
    try:
        if name == "deadline-only":
            try:
                await client.probe_worker()
                out["result"] = "returned"
            except AmaneHostCallError as error:
                out["result"] = error.kind.value
            except asyncio.CancelledError:
                out["result"] = "cancelled"   # 纯 deadline 被变成了取消（O3 违例；no-uncancel 红孪生的表现）
                asyncio.current_task().uncancel()
            out["cancelling_after"] = asyncio.current_task().cancelling()
            try:
                await asyncio.sleep(0)
                out["later_await"] = "ok"
            except asyncio.CancelledError:
                out["later_await"] = "cancelled"
        elif name == "deadline-and-caller":
            # 调用方取消与 deadline 定时器在**同一事件循环轮次**到达（RC10a）：读取已武装的 _expire 句柄的到期时刻
            async def call():
                try:
                    await client.probe_worker()
                    return "returned"
                except AmaneHostCallError as error:
                    return error.kind.value

            loop = asyncio.get_running_loop()
            child = asyncio.ensure_future(call())
            await asyncio.sleep(0.1)
            timers = [h for h in loop._scheduled if getattr(h._callback, "__qualname__", "").endswith("_expire")]
            out["timer_found"] = len(timers) == 1
            loop.call_at(timers[0].when(), child.cancel)
            try:
                out["result"] = await child
            except asyncio.CancelledError:
                out["result"] = "cancelled"
        elif name == "caller-cancel-count":
            # 调用方取消之后，调用方自己的代码仍须看到 cancelling() == 1（不得被本包抹掉）
            seen = {}

            async def call():
                try:
                    await client.probe_worker()
                except asyncio.CancelledError:
                    seen["cancelling"] = asyncio.current_task().cancelling()
                    raise

            child = asyncio.ensure_future(call())
            await asyncio.sleep(0.2)
            child.cancel()
            try:
                await child
            except asyncio.CancelledError:
                pass
            out["result"] = seen.get("cancelling")
        elif name == "caller-timeout":
            try:
                async with asyncio.timeout(0.3):
                    await client.probe_worker()
                out["result"] = "returned"
            except TimeoutError:
                out["result"] = "caller-timeout"
            except AmaneHostCallError as error:
                out["result"] = error.kind.value
    finally:
        await client.aclose()
        await host.stop()
    return out


if __name__ == "__main__":
    print(json.dumps(asyncio.run(scenario(sys.argv[2]))))
