# G1 delta 复核：Phase 6 修复（G1-01..G1-11）

```text
结论        : PASS WITH CONDITIONS（无未关闭的 P0 / P1；1 个新 P2；条件见 §7）
审核者      : independent review agent (G1)，没有参与任何代码的编写（与首轮 G1 为同一独立审核者）
首轮报告    : docs/review/G1_P6_INDEPENDENT_REVIEW.md（审核提交 8bc0137，FAIL）
被审提交    : 开始时 3454f652c09900b7ee7f5899e4e00a6c6a98ac18；复核期间 HEAD 前进到 a527ae5e1de03bc5a26361666bb14f738ad89b99
              （a527ae5 只改动应用层、发布物与 G2/G3 文档；git diff 3454f65..a527ae5 不触及 src/fc2_amane_batch、
               tests/amane_batch 与 P6 工具，因此本结论对两个提交同样成立）
修复提交    : 2c38f72（G1-01 / G1-02 / G1-07）、2eba642（G1-04，R6.4）、62a3907（G1-03 / G1-05 / G1-08）、3454f65（证据）
运行环境    : CPython 3.14.10 / Windows x64，PYTHONUTF8=1；只使用 faultnet 本机回环故障宿主；未运行真实 Amane 宿主
仓库改动    : 除本报告外没有修改任何仓库文件，也没有提交；探针只放在 C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g1\
```

## 1. 执行的命令与结果（FACT）

| 命令 / 探针 | 结果 |
|---|---|
| `PYTHONUTF8=1 python -m pytest -q -p no:cacheprovider tests/amane_batch`（@3454f65） | **263 passed**（101 s） |
| CLOSED 包相对冻结基线 `4189b955` 的 diff（@a527ae5，根锚定路径） | **空：零 diff** |
| `probe_cancel_metadata.py`（首轮的 G1-01 复现） | B / C：`CancelledError`，completed 1，in_flight 0，记录为 `UNCERTAIN_NO_RESPONSE` / `None`；D：调用方得到 `TimeoutError`；E（G1-09）：未变 |
| `probe_cancel_matrix.py`（新）：取消点 {POST、观察、metadata} × 取消流程 {成功、POST 500、POST 重置、`missing=1`、确认后观察 503、确认后观察 404} | **18 / 18**：都得到 `CancelledError`，completed 1，in_flight 0，记录合法（第一次运行有 1 例失败，是我在探针里跨运行复用了 Fault 对象；每次运行新建 Fault 后为 18 / 18） |
| `probe_wire.py` | UTF-16 / UTF-32 一律 `HOST_SCHEMA_INVALID`；UTF-8 结构上限仍然生效 |
| `probe_preview_valid.py` | `(1,)` / `("x",)` ⇒ `AmaneBatchContractError` |
| `tests/amane_batch/expire_probe.py none` / `strong-ref` | `fired 28, violations 0` / `fired 26, violations 26` |
| `probe_fatal_expire.py after-call`（首轮的 G1-04 复现，使用当前审计器） | findings `[]` |
| `probe_expire_paths.py`（新）：在 `_expire` 的每个 INSTRUCTION 偏移和 **PY_START（RESUME）** 注入，分别用当前审计器和首轮审计器规则检查并打印路径 | 共 29 次触发；当前审计器 **0** 违例；首轮规则 29 / 29 有命中，第一条路径为 `KeyboardInterrupt → traceback → frame:BaseEventLoop.run_until_complete → Task（调用方主任务）→ coroutine ×5 → Request`（详见 §3） |
| `probe_unreached_lines.py`（新） | 把未到达点映射到源码行（见 §5） |

## 2. G1-01..G1-11 状态

| ID | 首轮严重度 | 状态 | 依据 |
|---|---|---|---|
| G1-01 | P1 | **CLOSED** | `_lifecycle.finish` 在 `trigger ≠ NONE` 且取消结果不是 `TERMINAL_*_OBSERVED` 时把 `terminal_status` 置为 `None`（唯一记录构造点，谓词未改）。首轮复现 B/C/D 转绿；矩阵探针 18/18；`test_amane_batch_g1_regressions.py` 有 4 个变体回归测试 |
| G1-02 | P2 | **CLOSED** | `_wire.decode` 先严格 `data.decode("utf-8")`，失败 ⇒ `HOST_SCHEMA_INVALID`；`json.loads(text)` 解析的就是被预扫描的同一份 UTF-8 内容。UTF-16 中混入 NUL 时可以解码成功，但 `json.loads(str)` 会拒绝控制字符，因此不会出现“预扫描通过、解析出超限结构”。BOM 也被拒绝。探针与 3 个回归测试为绿 |
| G1-03 | P1 | **CLOSED**（工具）；交付说明见 G1D-02 | RESUME 改由 PY_START（oparg 0）/ PY_RESUME（oparg 1，只处理只有一个 yield 的代码对象，其余如实计为未到达）注入；构造过程纳入注入窗口；每种模式都有 `fired_by_mode` > 0：py-start 1054、py-resume 77、at 585、after-call 3820、pre-call-substitute 45。`known_limitation_hits` 落在 `AmaneHostCredential.__init__@0`（py-start），这本身就证明 PY_START 注入确实发生在入口处。正向对照的设计缺陷见 G1D-03 |
| G1-04 | P1 | **CLOSED**（附条件 G1D-01） | `_expire` 的闭包只持有 `weakref.ref(task)`，解引用结果只留在求值栈上。`expire_probe` 0/28，红孪生 26/26；我的探针另外覆盖了 RESUME（PY_START），当前审计器下为 0 违例。审计器范围的变更见 §3 |
| G1-05 | P2 | **PARTIAL** | 场景从 5 个增加到 11 个（调用方取消、metadata 失败、取消 POST 失败、任务消失、请求级 deadline、门面 `preview_root`）；未到达点从 476 降到 283（并有 4 个委托点）。仍未覆盖原合同第 1814 行（门面 `async with` 中致命异常经 `__aexit__` 关闭后保持原 Fatal：`__aexit__` / `_aexit` 均未到达），以及 `_call` 内的取消出口、`_abandon` 被二次取消、`_cancel_flow` 的非终态轮询 sleep 等分支。处置建议见 §5 |
| G1-06 | P3 | **OPEN（不阻断）** | 取消归属仍只有 3 个变异，没有新增红孪生；也没有“实现可产生的记录 ⊆ 合法表”的系统性测试，只有 G1-01 的 4 个变体。建议把 `probe_cancel_matrix.py` 这类矩阵纳入测试 |
| G1-07 | P3 | **CLOSED** | `_valid` 先检查每轮的类型再读属性。INFERENCE（未实测，需要真实 BatchPreview）：第 k ≥ 1 轮的 `origin_indices` 含不可哈希元素时，`set(origins)` 仍可能抛 `TypeError`，不需要单列 |
| G1-08 | P3 | **PARTIAL** | V-FATAL 证据由工具自己写入 `code_head` / `package_dirty`（90375cb，此后 `src/fc2_amane_batch` 没有改动：包内最后一次提交是 2eba642）。HOST_MATRIX 的 `code_head` / `package_last_commit` 字段则是“复制时人工包装”的（`bound_by` 字段如此说明）；`tools/run_amane_batch_gate.py` 没有改动，不会自己写绑定。建议让工具直接写入 |
| G1-09 | P3 | **OPEN（已登记的接受残留）** | 未修改（探针 E 结果不变）；`V1_FINAL_ACCEPTANCE_REPORT.md:66` 列为已知局限。属于误用路径，接受作为 P3 残留 |
| G1-10 | P3 | **PARTIAL（待签署）** | R6.4 §4 更正了节序；表 E 修订由 OD-9 签署，目前仍“待签署”。另见 G1D-04 |
| G1-11 | P3 | **OPEN（已登记的接受残留）** | 未修改，在最终报告中列为已知局限；接受，条件是正式回归使用默认执行顺序 |

## 3. 审核要点 (1)：审计器范围变更是否正当、是否掩盖真实泄漏

**变更（FACT，`audit_support.py`）**：`asyncio.AbstractEventLoop` 被加入所有权对象（遍历时跳过）；`_LOOP_SCHEDULER_FRAMES`（`run_until_complete` / `run_forever` / `_run_once` / `Runner.run` / `run` / `ProactorEventLoop.run_forever`，并且文件路径含 `asyncio`）不再进入保护面。`asyncio.Task` 不是所有者。

**被排除掉的到底是什么（FACT，`probe_expire_paths.py`）**：修复之后，按首轮审计器规则仍然能找到的路径，起点是 `run_until_complete` 帧的局部 `future`，也就是调用方传给事件循环的**主任务**；然后沿该任务的协程链，到达挂起在 P6 中、正在发送请求的 `httpx.Request`。另一条命中路径经过测试自己的 `FakeAmane` 对象。这两类东西都不是 P6 帧持有的，而是“调用方的根任务正在等待 P6 的请求”这一事实本身，P6 无法消除：请求在 `send` 期间必然存在于 httpx 的帧中。

**结论**：
* **正当**。调度器帧与事件循环由调用方创建和拥有，相当于首轮审计器已经排除的“调用方栈（`f_back`）”和 `httpx.AsyncClient`。红孪生证明了判别力：只要 P6 自己的帧（包括 `_expire`）强引用任务，就仍然 26/26 被检出，因为 Task 不是所有者。
* **没有掩盖当前代码的泄漏**。P6 对事件循环的唯一写入是 `loop.call_at(deadline, _expire)`（无参数）；`get_running_loop()` 其余的用途只是 `loop.time()`。
* **但存在两个需要补上的地方（G1D-01）**：① 盲区。现在把事件循环当作所有者，以后如果 P6 写出 `loop.call_soon(cb, request)`、`call_at(..., arg)`、`set_exception_handler`，或把对象挂到事件循环上，动态审计器将看不到；V-STATIC 对事件循环 API 没有任何限制（`static_gate.py` 只禁止了 `create_task` / `shield` / `timeout` 等）。② 真实残留。只要有致命异常逃出事件循环（无论是不是来自 P6 的回调），在事件循环收尾之前，traceback 经调度器帧仍然可以到达所有在途请求（包括 Authorization）。R6.4 把它表述为“与本包无关”，但它是 P6 凭据在用户进程中的真实暴露面，应当登记为 L6 局限并由 Owner 知情，而不是只写成审计器范围的“澄清”。INFERENCE：实际风险低。应用 GUI 在工作线程里运行 asyncio，KeyboardInterrupt 不会投递到那里；CLI 的 `asyncio.run` 收尾时会取消并跑完任务，帧会被清理。

**判定**：审计器范围变更有条件接受（§7 条件 1）。

## 4. 审核要点 (2)：known_limitation 分类是否恰好限于 L6-31

**FACT**（`run_p6_fatal_gate.py`）：
```
known = [r for r in fired if r.get("problems") and (r["code"], r["offset"]) in KNOWN_LIMITATIONS
         and set(r["problems"]) == {"token text"}]
KNOWN_LIMITATIONS = {("AmaneHostCredential.__init__", 0): ...}
```
这个分类要求**同时**满足：点等于 `AmaneHostCredential.__init__` 偏移 0（入口 RESUME），并且问题集合**恰好**是 `{"token text"}`。只要出现任何 Request、canary 字节、“不同的异常”、“注入后有 HTTP 请求”、“残留定时器”或“多余任务”，这次运行都会计为违例。证据中 11 次命中都是 `S*/AmaneHostCredential.__init__@0 py-start occ=1 problems=token text`，每个场景各一次（每个场景构造一次凭据）。**结论：恰好限于 L6-31，没有扩大。** 它仍然是阻断项（OD-1 待签署），不计为 PASS，工具对此如实报告。

## 5. 审核要点 (3)：未到达点（283 个，88 个代码对象）逐组处置

依据：`P6_C1_V_FATAL_K1_UNREACHED_BY_CODE.txt`，以及 `probe_unreached_lines.py` 对引擎 / client 部分的逐行映射。

| 组 | 代码对象（点数） | 内容 | 处置 |
|---|---|---|---|
| U1 参数校验失败分支 | `AmaneHostClient._init`(2)、`AmaneAggregationEngine._init`(1)、`AmaneHostConfig._validate`(1)、`AmaneBatchIntegration._init`(5)、`_preview_root`(3)、`_check_open`、`_observe_task` / `_cancel_task` / `_fetch_metadata`(各 1)、`HostAttemptRecord.__post_init__`(1)、`AmaneBatchPreview.__post_init__`(1)、两个错误类 `__init__`(4) | 都是 `raise XError(<字面量>)` 的 CALL，位于入口 T1/T2 受保护区之内，帧局部只有实参或所有权对象 | **结构处置**：由入口模板 [A]/[B] 与边界处理体覆盖；风险 N/A |
| U2 门面未执行的入口与实现 | `_preview`(11)、`_retry_failed`(11)、`_check_items`(8+4)、`_preflight`(2)、`preview` / `retry_failed` / `audit_snapshot` / `__aenter__` / `__aexit__` / `_aenter` / `_aexit` / `_audit_snapshot`（各 2） | 门面帧不持有凭据或响应体（凭据在 config 所有权对象中） | **大部分可以结构处置**（T1/T2 模板证明）。**例外**：原合同第 1814 行要求的 `async with` 致命退出语义（`__aexit__` → `aclose` → 保持原 Fatal）必须给出动态证据，例如增加一个“`async with` 中 preview_root 注入致命”的场景，或者给出 Owner 签署的处置（§7 条件 3） |
| U3 结果模型派生 | `_summary`(30+4)、`_retryable`(9)、`_valid`(7+1)、`_views`(7)、`AmaneBatchPreview.*`（latest / summary / retryable_indices 等 10） | 只读的纯函数，作用于 P4 预览对象，不接触凭据或网络 | **结构处置**；风险 N/A |
| U4 审计账本 | `_AuditLedger.snapshot`(16+7)、`_window_peak`(7)、`complete`(1，第 392 行窗口溢出 `pop(0)`)、`AmaneAggregationEngine.audit_snapshot` / `_audit_snapshot`（各 2） | 不含任何秘密 | **结构处置**；溢出分支 E6-10 NOT_RUN，维持现状 |
| U5 引擎生命周期分支 | `run`(7：echo 不符、观察 401/403 放弃、HOST_TASK_FAILED、映射失败、`HOST_METADATA_CONTRACT`、sleep 回跳)、`_aggregate`(6：poisoned、internal 分支)、`_cancel_flow`(4：非终态轮询 sleep)、`_abandon`(2：二次取消)、`_call`(1：第 247 行 `raise CancelledError()`)、`_transport`(3：请求头删除循环回跳、两个 `timer.cancel()`) | 都在 `aggregate` / `_call` 的受保护区内；局部可能持有响应派生对象，但会被边界处理体清理；致命异常只会展开栈，不会产生新的 I/O | **建议补场景（P3，不阻断）**：`final="failed"`、echo 不符、外来 raw、二次取消、取消后仍保持非终态的宿主、在 `_transport` 中的调用方取消（S6 的取消多半落在轮询 sleep 中，所以 `_call:247` 未到达）。在补齐之前，可以按“边界处理体闭包”结构处置 |
| U6 映射 / 线上辅助函数 | `map_host_result`(20+2+1)、`done_result_precheck`(4)、`prescan`(4)、`_parse_timestamp`(4)、`is_clean_http_url`(1)、`build_metadata`(1)、`_reject_constant`(2)、`_preflight_reason`(1) | 纯函数，在 `_call` / `aggregate` 受保护区内执行 | **结构处置**（建议附上机器生成的“调用点 ⊆ 受保护区”清单） |
| U7 凭据 L-模板 | `__repr__` / `__str__` / `__format__` / `__eq__`（各 1）、`__copy__` / `__deepcopy__` / `__getstate__` / `__hash__` / `__reduce__` / `__reduce_ex__`（各 2） | 函数体只有字面量 return / raise | **结构处置**（[A]/[B] 模板） |
| U8 只供调用方使用的 client 公共跳板 | `submit_scrape` / `observe_task` / `cancel_task` / `fetch_metadata` / `probe_worker`（各 2） | T1 跳板 | **结构处置**（[A]/[B]/[R]） |
| U9 编译器簿记 | 10 个 `__annotate__` | 运行时不执行 | **N/A** |
| U10 大整数辅助 | `record_is_legal.<locals>.dec.<locals>.<genexpr>`(2) | 只在超过 10^18 的 seq 上执行 | **N/A** |
| 委托点 | `_transport.<locals>._expire`(4) | 由 `expire_probe.py` 覆盖（INSTRUCTION 事件）；RESUME 由本审核 `probe_expire_paths.py` 补测，为 0 违例 | **CLOSED**（建议把 PY_START 加入 `expire_probe.py`，见 G1D-05） |

## 6. R6.4 裁定

| 节 | 内容 | 裁定 |
|---|---|---|
| §1 修复 | `weakref.ref` 只在 host_client 中、只用属性 `ref`，V-STATIC 机检（`static_gate.py` 的 import 与属性规则） | **正当**。不属于原合同第 1818 行禁止的“生产资源清理”用法。语义上，`_transport` 挂起期间任务必然存活（future 的回调持有 `__wakeup`），所以弱引用不会改变超时行为；即使在极端情况下弱引用为空，`fired` 也保持 False，不会产生错误的 `uncancel` |
| §1 审计器澄清 | 事件循环与调度器帧视为调用方所有 | **有条件正当**：见 §3 与 G1D-01（加静态规则限制事件循环 API；把“逃出事件循环的致命异常经调度器帧可到达在途请求”登记为 L6 局限；把帧名匹配收紧到标准库 `asyncio` 目录下的确切文件） |
| §2 | G1-01 的实现修复，谓词不变 | **正当** |
| §3 | 先严格 UTF-8 解码再预扫描 | **正当** |
| §4 | R6.3 节序更正 | **正当（编辑性）** |

R6.4 与 R6.3 §1 一样需要 Design / Owner 签署（OD-9）。

## 7. 新发现与放行条件

| ID | 严重度 | 发现 | 建议 |
|---|---|---|---|
| G1D-01 | **P2** | 审计器范围变更打开了一个盲区（P6 往事件循环里放的任何东西都看不到），而 V-STATIC 对事件循环 API 没有任何限制；“逃出事件循环的致命异常经调度器帧可到达在途 Authorization Request”这一真实残留没有登记为 L6 局限；`_LOOP_SCHEDULER_FRAMES` 用裸函数名（含 `run`）加上路径子串 `"asyncio"` 匹配，范围过宽（会匹配 `anyio/_backends/_asyncio.py`；目前那里没有同名的限定名，所以无实际影响） | 在 V-STATIC 中只允许 `asyncio.get_running_loop().time()`，以及一次 `loop.call_at(<deadline>, <本函数内定义的零参数闭包>)`，其它事件循环方法 / 参数一律 FAIL，并加红孪生；新增 L6 条目由 Owner 知情；帧排除改为比对 `asyncio` 标准库目录下的确切文件与限定名 |
| G1D-02 | P3 | `docs/review/V1_P6_C1_HANDOFF.md` 没有更新：仍写着 252 passed、818 / 476，以及首轮已判定不准确的“476 位于场景不经过的路径”的解释（最后一次修改是 5271f0f） | 更新为 rc2 的数字（263；830 / 539 / 283 / 委托 4；known 11），并引用 §5 的分组处置 |
| G1D-03 | P3 | 正向对照只检查“到达过但从未触发”的模式（`reached_by_mode[m] and not fired_by_mode[m]`）；如果某个模式整类**一个都没到达**（正是首轮 RESUME 的失效形态），对照会空过 | 规则改为 `denominator_by_mode[m] > 0 ⇒ fired_by_mode[m] > 0`（或者对整类未到达给出显式豁免清单）。本次证据中每个模式都已触发，不影响当前结论 |
| G1D-04 | P3 | `V1_OWNER_DECISIONS.md` 的 OD-9 写着“G1 已判定为正当修正”，同时涵盖 R6.4 §1；但写入时 G1 还没有审核 R6.4 | 措辞改为引用本报告 §6，并注明审计器澄清是“有条件接受”（G1D-01） |
| G1D-05 | P3 | 首轮审计器就有的盲点：`FunctionType` / `MethodType` 被视为不透明（EL-022 也记录了 lambda 默认参数红孪生“没有变红”）。所以 `_expire` 的安全性目前依赖动态探针，而不是结构规则；`expire_probe.py` 只用 INSTRUCTION 事件，覆盖不到 `_expire` 的 RESUME（本审核用 PY_START 补测为 0 违例） | 在 V-STATIC 中固定 `_expire` 的形状（闭包变量只能是 `active` / `fired` / `task_ref`，不能绑定解引用结果）；给 `expire_probe.py` 增加 PY_START 注入点 |

**放行条件（PASS WITH CONDITIONS）**：
1. G1D-01：加入事件循环 API 的静态规则与红孪生；把“致命异常逃出事件循环”的残留登记为 L6 局限，并纳入 OD-9（或单独的 Owner 事项）。
2. OD-9（R6.3 §1 + R6.4）与 OD-1（L6-31）由 Owner 签署。这两项本来就是发布阻断项，G1 不替代签署。
3. G1-05 剩余：门面 `async with` 致命退出（原合同第 1814 行）给出动态证据或 Owner 签署的处置；U5 组建议补场景（P3）。
4. P3 项（G1-06、G1-08 剩余部分、G1D-02..05）在下一次证据刷新时处理，不阻断。

---
本轮探针（仓库之外，只连本机回环故障宿主）：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g1\probe_cancel_matrix.py`、`probe_expire_paths.py`、`probe_unreached_lines.py`；重跑：`probe_cancel_metadata.py`、`probe_wire.py`、`probe_preview_valid.py`、`probe_fatal_expire.py`。
