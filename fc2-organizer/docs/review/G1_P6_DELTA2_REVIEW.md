# G1 第二轮 delta 复核：G1 delta 条件（G1D-01..05）与剩余项

```text
结论        : PASS WITH CONDITIONS（技术上没有未关闭的 P0 / P1 / P2；条件只剩 Owner 签署与一个不阻断的加固建议）
审核者      : independent review agent (G1)，没有参与任何代码的编写（与首轮、delta 为同一独立审核者）
被审提交    : 34d11bc02ec6238afbdef3c2e45a3afaed95a93d（开始与结束时一致）
证据代码头  : 867fe9c（git diff 867fe9c..34d11bc -- src/fc2_amane_batch 为空）
前序报告    : G1_P6_INDEPENDENT_REVIEW.md（FAIL）→ G1_P6_DELTA_REVIEW.md（PASS WITH CONDITIONS）
运行环境    : CPython 3.14.10 / Windows x64，PYTHONUTF8=1；只使用 faultnet 本机回环故障宿主
仓库改动    : 除本报告外没有修改任何仓库文件，也没有提交；探针只放在 C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g1\
```

## 1. 执行与结果（FACT）

| 命令 / 探针 | 结果 |
|---|---|
| `PYTHONUTF8=1 python -m pytest -q -p no:cacheprovider tests/amane_batch` | **268 passed**（100.8 s；包含 4 个新的事件循环红孪生、“真实 client 只有一个 `call_at`”测试，以及断言 `resume_fired` 的 `expire_probe`） |
| CLOSED 包相对冻结基线 `4189b955` 的 diff | **空：零 diff** |
| 自 a527ae5（上一轮复核）以来 `src/fc2_amane_batch` 的改动 | **无**（本轮只改了测试、工具、证据与文档） |
| `probe_expire_paths.py`（重跑，使用收紧后的审计器） | `_expire` 共 29 次注入（含 PY_START = RESUME），当前审计器 **0** 违例；按首轮规则命中的路径仍然只经过 `run_until_complete` 的调用方主任务（即 L6-40 所描述的路径） |
| `probe_loop_policy.py`（新）：对 `static_gate.check_source` 尝试绕过 | 对照（通过局部变量 `loop` 调用 `call_soon`）被判红；**以下 5 种写法整个静态门 0 违例**：链式 `asyncio.get_running_loop().call_at(t, _expire, request)`、局部变量 `loop` 的别名再 `call_at(..., request)`、`asyncio.current_task().get_loop().call_at(...)`、`asyncio.get_event_loop().call_at(...)`，以及经容器下标对事件循环别名做属性写入（见 G1D2-01） |
| 当前源码中的事件循环用法（Grep `src/fc2_amane_batch`） | 只有 `get_running_loop()` 加 `.time()`，以及 `host_client.py:282` 的 `loop.call_at(deadline, _expire)`；**没有** `get_loop` / `get_event_loop` / 其它 `call_*` |

## 2. 证据核对（FACT，来自 JSON）

| 运行 | code_head / dirty | 分母 / 到达 / 未到达 / 委托 | 注入 / 触发 / 未触发 | 违例 | known（L6-31） | close_path | 正向对照失败 |
|---|---|---|---|---|---|---|---|
| 绿 | 867fe9c / false | 830 / 547 / 275 / 4 | 6391 / 6332 / 59 | **0** | 12（每个场景恰好 1 次，全部为 `AmaneHostCredential.__init__@0`，问题 = `token text`） | 10 | `[]`（每种模式都触发：py-start 1189、py-resume 95、at 674、after-call 4324、pre-call-substitute 50） |
| 红孪生 no-scrub | 867fe9c / false | 同上 | 3876 / 3826 / 50 | **373** | 12 | 10 | `[]` |
| 红孪生 facade-exit-no-close | 867fe9c / false | 829 / 478 / 343 / 0 | 481 / 473 / 8 | **408**（问题全部是 “facade async-with fatal exit did not close the facade”，场景全部是 S12） | 1 | 3 | `[]` |

59 次未触发全部可以解释：一类是 harness 在 `disarm` 之后才执行的第二次及之后的 `aclose` / `_aclose`；另一类是单次的 `_transport` / `_call` / `_observe_task` / `prescan`，这些点在注入前运行就已结束。没有一次被计为通过。`__aenter__` / `__aexit__` / `_aenter` / `_aexit` 已经从未到达清单中移除（283 → 275）。

## 3. 关闭路径分类是否忠实于 RC-R55-04 第 3 条（重点）

**合同原文**（原合同第 1814 行）：门面 `async with` 的 Fatal 退出必须经既有 `__aexit__` / `aclose()` 履行所有者关闭责任，随后不吞掉原 Fatal；没有第二个 Fatal 时，传给外层的仍为原异常实例；……关闭本身遇到新的 Fatal 时，遵守既有 F3 的新 Fatal 传播规则。

**实现**（`run_p6_fatal_gate.py`）：只有在**已进入 `async with` 体**（`entered_cm`）之后注入、并且注入点**不在** `CLOSE_PATH`（门面的 `__aexit__` / `_aexit` / `_aclose` / `aclose`，以及 client 的 `aclose` / `_aclose`）时，才要求 `owner._closed`。落在关闭路径上的注入单独计数为 `close_path_fatal`，**仍然执行**其它全部检查：同一实例且类型 / 参数不变、G(E) 不可达、注入后没有 HTTP 请求、没有残留定时器、没有多余 P6 任务。

**判定：忠实，没有被用来掩盖失败。** 理由：
1. 在 k = 1 下，落在关闭路径的注入就是“关闭本身被致命异常打断”。这时关闭在物理上不可能保证完成（例如在 `_aclose` 的 RESUME 处注入，`_closed = True` 还没执行）。合同末句把这种情况交给 F3 的传播规则处理，而 F3 规则（同一实例、不可达、零后续 I/O）在这些运行中全部被检查。
2. 豁免按**注入点所在的代码对象**判定，不按结果判定。体内注入（`preview_root` 及以下）不会落进 `CLOSE_PATH`。在 S12 中，client 的 `aclose` / `_aclose` 只会经门面关闭路径被调用，所以把它们纳入 `CLOSE_PATH` 是正确的。
3. 在 `__aenter__` 中注入时 `entered_cm` 为 False，不要求关闭。这符合 Python 语义：`__aenter__` 抛出时不会调用 `__aexit__`，合同第 3 条只约束“`async with` 的退出”。
4. 判别力：红孪生（`_aexit` 不关闭）有 408 个违例，绿色运行为 0。豁免的数量只有 10（红孪生中为 3），并且在证据中写明了依据条款。

**附带的不阻断建议（G1D2-02，P3）**：体内注入时，检查只看门面标志 `owner._closed`。而 `_aclose` 是先置 `_closed = True` 再 `await self._client.aclose()`，所以“门面已标记关闭、但 client / httpx 没有关闭”这种变异不会被 S12 检出。建议同时断言 `owner._client._closed` 与 `owner._client._http.is_closed`，并补一个红孪生（`_aclose` 中去掉 `await self._client.aclose()`）。当前代码在这一点上是正确的（FACT：`facade.py` 的 `_aclose` 会调用 `client.aclose`）。

## 4. 状态表

| ID | 上一轮状态 | 本轮状态 | 依据 |
|---|---|---|---|
| G1D-01（P2）事件循环 API 约束、帧排除收紧、L6-40 | 条件 | **CLOSED（就当前代码而言）；守卫不完整 → G1D2-01（P3）** | `event_loop_policy` 加 4 个红孪生；`test_g1d_01_the_real_client_schedules_exactly_one_deadline_callback`；`_is_scheduler_frame` 现在要求文件在 `sys.base_prefix\Lib\asyncio` 下且（文件名, 限定名）精确匹配；L6-40 与 OD-10 已登记（`V1_OWNER_DECISIONS.md:16`）。当前源码满足策略（FACT）。不过静态规则只追踪 `x = asyncio.get_running_loop()` 这种局部变量，所以链式、别名与其它 getter 写法可以绕过（§1）。OD-10 中“静态门强制”的说法因此偏强 |
| G1D-02（P3）交付说明 | OPEN | **CLOSED** | `V1_P6_C1_HANDOFF.md` 新增“更新”节，明确更正了 476 的解释，并给出当前数字。说明：其中“`known_limitation_hits` 只在 L6-31 一点”与 12 次命中、`close_path` 的含义都与证据一致 |
| G1D-03（P3）正向对照 | OPEN | **CLOSED** | 条件改为 `denominator_by_mode[m] and not fired_by_mode[m]`；三份证据都是 `[]` |
| G1D-04（P3）OD-9 措辞 | OPEN | **CLOSED** | OD-9 已改为分别引用首轮与 delta 的判定，并写明“有条件正当” |
| G1D-05（P3）`expire_probe` 不覆盖 RESUME | OPEN | **CLOSED** | PY_START 注入 RESUME；测试断言 `resume_fired`；本审核独立重跑为 0 违例。注：审计器把函数 / 方法对象视为不透明这一首轮遗留问题，现在由 `_expire` 的形状规则（只读 `active` / `fired` / `task_ref`，不绑定局部）在静态上补偿 |
| G1-05（P2）V-FATAL 场景覆盖 | PARTIAL | **CLOSED** | S12 覆盖了第 1814 行的门面 Fatal 退出，带红孪生；12 个场景；剩余未到达点的处置沿用 delta 报告 §5（U5 组补场景为 P3 建议，不阻断） |
| G1-06（P3）变异 / 记录合法性矩阵 | OPEN | **OPEN（不阻断）** | 本轮没有新增取消归属变异，也没有记录合法性矩阵测试。建议把 `probe_cancel_matrix.py` 这类 18 例矩阵纳入测试 |
| G1-08（P3）证据绑定 | PARTIAL | **PARTIAL（不阻断）** | V-FATAL 由工具自己写入绑定（867fe9c，`package_dirty=false`）。HOST_MATRIX 的绑定仍是复制时人工加上的（`tools/run_amane_batch_gate.py` 没有改动）；交付说明对此如实写明“在 90375cb 重跑”，并注明 P6 包最后修改于 2eba642 |
| G1-09（P3）client 在途关闭 | OPEN（接受残留） | **OPEN（接受残留）** | 未修改；作为已知局限登记 |
| G1-10（P3）R6.3 / R6.4 签署 | PARTIAL | **PARTIAL（待 OD-9）** | 文档已更正，签署仍待 Owner |
| G1-11（P3）conftest 执行顺序 | OPEN（接受残留） | **OPEN（接受残留）** | 未修改；作为已知局限登记 |

首轮的 G1-01 / 02 / 03 / 04 / 07 在 delta 中已经 CLOSED，本轮没有相关源码改动，维持 CLOSED。

## 5. 新发现

| ID | 严重度 | 发现 | 建议 |
|---|---|---|---|
| G1D2-01 | P3 | `event_loop_policy` 只追踪 `<局部变量> = asyncio.get_running_loop()` 这种形式。链式 `asyncio.get_running_loop().call_at(t, _expire, request)`、别名（`other = loop`）、`asyncio.current_task().get_loop()`、`asyncio.get_event_loop()`，以及经容器对事件循环别名的属性写入，整个静态门都报 0 违例（FACT，`probe_loop_policy.py`）。另外，测试 `test_g1d_01_the_real_client_schedules_exactly_one_deadline_callback` 只断言 `args[1] == "_expire"`，不检查参数个数，所以把真实调用改成链式并多传一个参数也能通过。当前代码没有这些用法，但审计器已经把事件循环视为所有者，这类回归在动态审计中也看不到 | 改为与接收者无关的规则：任何 `Attribute(attr="call_at")` 都必须恰好是 `<loop 局部变量>.call_at(<表达式>, _expire)` 且只有两个参数；禁止 `get_loop` / `get_event_loop` / `new_event_loop`；禁止把 `get_running_loop()` 的结果赋给别名、放进容器或作为参数传递（只允许直接 `.time()`、`.call_at`）；对上述 5 种写法各加一个红孪生；测试中补上 `len(args) == 2 and not keywords`。同步修订 OD-10 中“静态门强制”的措辞 |
| G1D2-02 | P3 | S12 的“已关闭”断言只看门面标志 `_closed`，不检查 client / httpx 是否真的关闭（§3） | 同时断言 `owner._client._closed` 与 `_http.is_closed`，并加对应红孪生 |

## 6. 结论与条件

**PASS WITH CONDITIONS。** 首轮的 3 个 P1 与 delta 的 P2（G1D-01、G1-05）在技术上均已关闭；剩余项都是 P3 或接受残留。条件如下，其中前两项是 G1 不能代替的治理项，原本就是发布阻断项：
1. Owner 签署 **OD-1**（L6-31）、**OD-9**（R6.3 §1 + R6.4）、**OD-10**（L6-40 知情）。
2. 只有在上述签署都完成之后，Phase 6 才能计为发布就绪。G1 的技术结论不替代签署。
3. （不阻断，建议在下一次证据刷新前完成）G1D2-01 加固事件循环静态规则；G1D2-02 加强 S12 的关闭断言；G1-06 纳入取消 × 清理矩阵测试；G1-08 让 V-HOST 工具自己写入代码绑定。

---
本轮探针：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g1\probe_loop_policy.py`（新），以及重跑的 `probe_expire_paths.py`。
