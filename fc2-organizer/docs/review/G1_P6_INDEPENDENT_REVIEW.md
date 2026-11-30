# G1 独立审核：Phase 6 完整集成（P6-C1 `fc2_amane_batch`）

```text
结论        : FAIL（3 个 P1，3 个 P2，5 个 P3；0 个 P0）
审核者      : independent review agent (G1)，没有参与任何代码的编写
被审提交    : 8bc01379792f69d84d55808c166bfdf82485122b（开始时 git rev-parse HEAD；结束时复核未变）
范围        : src/fc2_amane_batch/、tests/amane_batch/、tools/run_p6_fatal_gate.py、tools/run_amane_batch_gate.py、
              docs/acceptance/evidence/P6_C1_*.json；R6.3 勘误逐节裁定；V-FATAL 覆盖缺口处置
设计权威    : 原合同 < R6 < R6.1 < R6.2 < R6.3（R6.3 本次首次审核）
运行环境    : CPython 3.14.10 / Windows x64，PYTHONUTF8=1；只使用 tests/amane_batch/faultnet.py 的本机回环故障宿主
真实宿主    : 未运行 tools/prepare_amane_hosts.py；V-HOST 以 P6_C1_HOST_MATRIX.json 为依据（见 G1-08）
仓库改动    : 除本报告外没有修改任何仓库文件；没有提交。探针脚本只放在 C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g1\
```

> 说明：审核期间工作树里出现了不是本审核者产生的改动（`LESSONS_LEARNED.md` 已修改，未跟踪的 `docs/review/G2_P7_INDEPENDENT_REVIEW.md`、`docs/acceptance/evidence/PHASE8_RC1_50ID/`、`tests/app_v1/test_app_amane_scale.py`）。它们都不在本次范围内，本审核者没有触碰，也没有据此下结论。

## 1. 结论

**FAIL。** 测试套件为绿（252 passed），CLOSED 包零 diff 成立，凭据与异常图的主体设计扎实。但有三项必须在发布前解决：

1. **G1-01（P1，真实缺陷，可复现）**：在 metadata GET 进行中取消（包括调用方自己的 `asyncio.timeout`），如果随后的取消 POST 失败或超时，`aggregate` 抛出的是 `AmaneBatchContractError("illegal HostAttemptRecord")`，而不是 `CancelledError` / `TimeoutError`。这一次没有写审计记录，账本里永远多一个在途条目。这违反了 C5c 与审计不变量。
2. **G1-03（P1，证据工具缺陷）**：V-FATAL 工具在 3.14.10 上**无法在任何 `RESUME` 检查点注入**（`sys.monitoring` 的 INSTRUCTION 事件不报告 `RESUME`）。476 个未到达点中有 164 个属于这一类，其中包括每个场景都执行过的函数入口。交付说明把 476 解释为“场景不经过的路径”，这个解释不准确。
3. **G1-04（P1，冻结不变量被违反，已在未到达区域实测）**：deadline 定时器回调 `_transport.<locals>._expire` 运行在所有规范致命处理体之外。在它的检查点注入 `KeyboardInterrupt` 后，异常直接从事件循环逃出，同一个审计器（`audit_support.sensitive_paths`）报告：令牌文本可达，带 `Authorization` 的 `httpx.Request` / `httpcore.Request` 也可达。

## 2. 执行的命令与结果（FACT）

| 命令 / 探针 | 结果 |
|---|---|
| `PYTHONUTF8=1 python -m pytest -q -p no:cacheprovider tests/amane_batch` | **252 passed in 57.46s**（与交付说明一致） |
| `git diff --stat 4189b955..HEAD -- src/fc2_metadata_core src/fc2_organizer adapters`（cwd = fc2-organizer），并以 `:/fc2-organizer/...` 根锚定路径复核 | **空输出：零 diff** |
| `git merge-base --is-ancestor 4189b955 HEAD` | 0（冻结基线是祖先） |
| `git diff --numstat 4189b955..HEAD` 中非纯新增的文件 | 只有 7 个 `AUTHORIZED_TEST_FILES`（与 scope gate 清单逐一相同） |
| `git diff --stat 2ee59f1..HEAD -- docs/specifications docs/review` | 设计接受头之后只新增了 R6.3、HANDOFF、OWNER_DECISIONS 两行；原合同与 R6/R6.1/R6.2 **未被改动** |
| `tmp/g1/probe_wire.py` | UTF-16 编码的 JSON 绕过预扫描（G1-02） |
| `tmp/g1/probe_cancel_metadata.py` | 场景 B / C / D 复现 G1-01；场景 E 复现 G1-09 |
| `tmp/g1/probe_monitor_resume.py` | 3.14.10 上 INSTRUCTION 事件从不报告 `RESUME`（G1-03） |
| `tmp/g1/probe_vfatal_denominator.py` | 用工具自己的规划器重算：`RESUME` 检查点 164 个，到达 0 个（G1-03） |
| `tmp/g1/probe_fatal_expire.py <root> after-call` | `_expire` 致命注入后，审计器报告令牌和 Authorization Request 可达（G1-04） |
| `tmp/g1/probe_preview_valid.py` | `AmaneBatchPreview((), (), (1,))` 抛出 `AttributeError`（G1-07） |

## 3. 发现汇总

| ID | 严重度 | 标题 | 类型 |
|---|---|---|---|
| G1-01 | **P1** | metadata 阶段取消 + 取消 POST 失败 ⇒ `AmaneBatchContractError` 取代 `CancelledError` / `TimeoutError`；无记录；在途泄漏 | 实现缺陷（FACT，已复现） |
| G1-02 | P2 | 非 UTF-8（UTF-16/32）JSON 绕过结构预扫描：深度 41 > 32、集合项 25000 > 20000 被接受 | 实现缺陷（FACT，已复现） |
| G1-03 | **P1** | V-FATAL 工具无法在 `RESUME` 注入（164/164）；构造期被排除；`pre-call-substitute` 0 次运行；没有正向对照；交付说明对 476 的解释不准确 | 证据 / 工具缺陷（FACT） |
| G1-04 | **P1** | `_expire` 定时器回调在所有致命处理体之外：致命注入后令牌与 Authorization Request 可达 | 冻结不变量违例（FACT，已复现） |
| G1-05 | P2 | V-FATAL 场景没有覆盖门面、构造、取消响应分支、metadata 失败、请求级 deadline、调用方取消；合同第 1814 行门面 Fatal 退出要求未验证 | 证据缺口 |
| G1-06 | P3 | 取消归属红孪生只覆盖 3 种变异；`(ce_seen and not fired[0])` 子句与 `response.aclose()` 取消分支没有红孪生；没有“实现可产生的记录 ⊆ 合法表”的检查 | 测试缺口 |
| G1-07 | P3 | `AmaneBatchPreview.__post_init__` 的 `_valid` 不是全函数：非法 `rounds` 抛 `AttributeError` / `TypeError`，而不是 `AmaneBatchContractError` | 实现缺陷（FACT） |
| G1-08 | P3 | 证据没有绑定代码版本：HOST_MATRIX 在 448c993 生成，此后 credential.py / config.py 有改动；JSON 中没有提交字段 | 证据卫生 |
| G1-09 | P3 | client 在途被关闭 ⇒ 清理内 `_check_open` 抛出 ContractError，逃出 `_aggregate`；无记录，在途泄漏 | 实现缺陷（误用路径） |
| G1-10 | P3 | R6.3 修改了表 E（原合同规定增减需 Design Review）；文件节序 §6 位于 §5 之前；需要 Design / Owner 正式签署 | 流程 |
| G1-11 | P3 | EL-020 的 conftest 修复依赖执行顺序（包级 teardown 先于 tests/contract）；在 xdist / 随机顺序下仍可能冲突 | 测试脆弱性 |

## 4. 发现详情

### G1-01（P1）metadata 阶段的调用方取消被转换成 `AmaneBatchContractError`

**FACT（代码）**
* `_lifecycle.py:230` 先执行 `st.terminal_status = "done"`，`_lifecycle.py:240` 才 `await client._fetch_metadata(...)`。
* 调用方在这次 await 中取消时，`engine.py:87-90` 调用 `_lifecycle.cleanup` → `_cancel_flow`。只有观察到终态时 `_cancel_flow` 才改写 `terminal_status`（`_lifecycle.py:116-121`）；`cleanup` 只在被二次取消时把它重置为 `None`（`_lifecycle.py:145-146`）。
* 取消 POST 失败 / 超时 ⇒ `UNCERTAIN_NO_RESPONSE`，确认后观察全部失败 ⇒ `UNCERTAIN_OBSERVATION_FAILED`，`missing ≥ 1` ⇒ `UNCERTAIN_TASK_VANISHED`。这三种结果都会带着残留的 `terminal_status = "done"` 进入 `finish`。
* `audit.py:262-263` 规定清理路径的 `terminal_status` 只能是取消之后观察到的终态（对上述三种结果即 `None`）⇒ `record_is_legal` 返回 False ⇒ `HostAttemptRecord.__post_init__` 抛出 `AmaneBatchContractError`。异常来自 `engine.py:90`，位于 `raise asyncio.CancelledError()`（`engine.py:91`）之前，因此取消被替换；`finish` 在 `ledger.complete` 抛出之前没有执行 `st.done = True`，`_open` 中的条目永远不会删除。

**FACT（复现，`probe_cancel_metadata.py`）**
```
A 对照：取消 POST 正常      => CancelledError (expected)；records=[CALLER_CANCEL, TERMINAL_DONE_OBSERVED, done]
B 取消 POST → 500           => AmaneBatchContractError: illegal HostAttemptRecord；completed 0，in_flight 1，records []
C 取消 POST → 连接重置      => AmaneBatchContractError: illegal HostAttemptRecord；completed 0，in_flight 1
D 调用方 asyncio.timeout(0.6)，取消 POST 停滞（request_timeout 8 s）
                            => AmaneBatchContractError（调用方得到的不是 TimeoutError）；in_flight 1
```

**INFERENCE（影响）**：用户通常在宿主变慢或不可达时取消，而这时取消 POST 失败的概率最高，所以这个路径并不罕见。在应用路径上（`fc2_organizer_app/engines.py` 直接使用 `AmaneAggregationEngine`，P4/Core 调度器 `scheduler.py:303` 把普通异常隔离为单项 FAILED），驱动任务的取消仍然通过 TaskGroup 传播，所以整批大概率仍会停下。但无论哪条路径，审计快照都会丢掉“已确认创建、取消结果不确定”的记录（`uncertain_cancellations`、`abandoned_attempts` 少计，`in_flight` 永远 ≥ 1），而这正是让操作者知道宿主上可能残留任务的唯一依据。直接调用 `engine.aggregate` 并用 `asyncio.timeout` 包裹的调用方拿不到 `TimeoutError`。

**为什么现有测试没有发现**：V-RECORD 只证明谓词等于 63 行表；没有任何测试检查“实现能走到的每一次 `finish` 都合法”。V-CANCEL 只在 POST / 观察阶段取消（`test_amane_batch_engine.py:275-314`），没有在 metadata 阶段取消。

**修复建议**：在 `cleanup` 进入 `_cancel_flow` 之前执行 `st.terminal_status = None`（清理路径的 `terminal_status` 按合同只表示“取消之后观察到的终态”）；或者只在构造记录时才写入正常路径的 `terminal_status`。补充测试：metadata 阶段取消 × 取消 POST {500、重置、停滞、`missing ≥ 1`、确认后观察全部失败} × {`task.cancel`、`asyncio.timeout`}，断言调用方得到 `CancelledError` / `TimeoutError`，并且 `in_flight == 0`、记录合法。另外建议做一个状态空间检查：枚举每个 await 点 × {正常、普通失败、取消}，断言每一次 `finish` 的参数都被 `record_is_legal` 接受。

### G1-02（P2）非 UTF-8 JSON 绕过结构预扫描

**FACT**：`_wire.decode` 对原始字节做预扫描，然后调用 `json.loads(bytes)`（`_wire.py:126-138`）；`json.loads` 会按 BOM / NUL 模式自动识别 UTF-16 / UTF-32。字节级分词器只在 UTF-8 下与 JSON 结构一致；在 UTF-16LE 中，U+0122 编码为 `22 01`，分词器会从这里误认为开始了一个字符串，把随后真实的 `[` / `{` 吞进这个“字符串”。`host_client._call` 只检查 `Content-Type: application/json`（`host_client.py:224-227`），不检查字符集。探针输出：

```
utf8 deep40                        : HOST_RESPONSE_TOO_COMPLEX（对照正确）
utf16le 隐藏 deep40                : prescan=True kind=None 解析后深度 41（上限 32）
utf16le 隐藏集合 25000 项          : kind=None 内层长度 25000（上限 20000）
utf16le metadata.raw 隐藏 deep60   : kind=None，read_metadata 接受
utf32 {"paused": false}            : 被接受
```

这违反了原合同 §8.4 的“对语法合法的 JSON，三个计数与定义完全一致”，以及“结构超限在 `json.loads` 之前拒绝”。`RecursionError` 的纵深防御仍在，不会崩溃；8 MiB 上限也限制了节点规模（约 200 万）。前提是宿主恶意或已被攻破，因此定为 P2。

**修复建议**：先严格解码 `data.decode("utf-8")`（拒绝 BOM 与解码错误 ⇒ `HOST_SCHEMA_INVALID`），然后对**同一个 str** 预扫描并调用 `json.loads(str)`；或者在预扫描之前拒绝 `json.detect_encoding(data) != "utf-8"`。补充 UTF-16LE/BE、UTF-32 与 UTF-8 BOM 的红用例。

### G1-03（P1）V-FATAL 工具对 `RESUME` 失明；未到达数被误读

**FACT**
* `tools/run_p6_fatal_gate.py:148-151` 只注册 `sys.monitoring.events.INSTRUCTION`。`probe_monitor_resume.py` 在 3.14.10 上证明：普通函数与协程的 `RESUME` 都**从不**作为 INSTRUCTION 事件报告（报告的操作码里没有 `RESUME`）。
* `probe_vfatal_denominator.py` 用工具自己的 `p6_code_objects()` / `checkpoints()` 与证据 JSON 对账：`('RESUME','at')` 共 164 个，**未到达 164 个，到达 0 个**。其中包括每个场景都必然执行的 `AmaneHostClient._call`、`_transport`、`_lifecycle.run`、`_cancel_flow`、`AmaneAggregationEngine._aggregate` / `aggregate`、`_AuditLedger.complete`、`finish` 等函数的入口 `RESUME`。
* 分类：`CALL after-call` 558 个中未到达 258 个；`JUMP_BACKWARD` 80 个中 44 个；`pre-call-substitute` 10 个中 10 个（证据 `modes.pre-call-substitute = 0`：这一模式从未执行）；`RESUME` 164 个中 164 个。
* 构造期被排除：`one_run` 先构造 credential / config / client / engine，之后才调用 `injector.reset()`（`run_p6_fatal_gate.py:229-232`），而 `reset` 会清空计数。因此 `AmaneHostCredential._init`、`AmaneHostConfig._validate` / `_problem`、`AmaneHostClient._init`、`AmaneAggregationEngine._init` 不可能被计为到达。
* 工具自检只有“错误目标必须不触发”这一项负向对照（`:298`），没有“每类检查点至少能触发一次”的正向对照，所以“一整类检查点永远无法注入”不会被发现。

**关于交付说明是否诚实**：数字如实报告，没有把 476 计为 PASS，并明确交给 G1 处置，这部分是诚实的。但它说 476 个点“位于这 5 个场景不经过的路径（例如取消响应的各类异常分支、metadata 读取失败分支）”，这个解释**不准确**：至少 164 个（34%）是工具盲区，另有构造期的点是工具设计排除的，它们都在实际执行过的代码里。“分母 818”包含了工具根本无法注入的点。

**修复建议**：`RESUME` 注入改用 `PY_START`（oparg 0）/ `PY_RESUME`（oparg 1）事件，或者用 `LINE` 事件 + 帧入口判定；为每类检查点（RESUME / JUMP_BACKWARD / CALL after-call / pre-call-substitute）各加一个必须触发的正向对照，触发不了就让工具 FAIL；把构造放进注入窗口（或单独的构造场景）；证据中按类别列出分母 / 到达 / 未到达；然后重跑绿色运行和 no-scrub 红孪生。

### G1-04（P1）定时器回调 `_expire` 在所有规范致命处理体之外

**FACT**：`host_client.py:260-263` 的 `_expire` 由 `loop.call_at` 调度，作为事件循环回调执行，不在任何 T1/T2 受保护区内。它的闭包持有 `task`；通过 `gc.get_referents`，`task` → 协程链 → `_transport` 帧局部 `request`（已由 `_BearerAuth.auth_flow` 写入 `Authorization`）。`_expire` 里的 `task.cancel()` 是一个 `CALL`，3.14 在调用返回后检查 eval breaker；函数入口的 `RESUME` 也是检查点。探针按 V-FATAL 同一模型，在 `task.cancel()` 返回后注入 `KeyboardInterrupt`，结果如下：

```
caught: KeyboardInterrupt
traceback frames: ['<module>', 'BaseEventLoop.run_until_complete', 'BaseEventLoop.run_forever',
                   'BaseEventLoop._run_once', 'Handle._run', 'AmaneHostClient._transport.<locals>._expire', ...]
auditor findings: ['canary bytes', 'token text', 'token text', 'token text',
                   'httpcore.Request with Authorization', 'httpx.Request with Authorization']
```

这违反了原合同 §10.5 的不变量：“致命异常到达调用方时，traceback 中未经过规范致命处理体而残留的本包帧，只可能是公共入口帧”，以及 C4/P2。证据中 `_transport.<locals>._expire` 的 2 个检查点都在“未到达”之列，原因是 5 个场景都没有让请求级 deadline 真正触发。V-STATIC / [B] 只检查入口，也不检查事件循环回调。

**INFERENCE（实际可利用性低）**：`KeyboardInterrupt` 只投递到主线程；在 `asyncio.run` 下，第一次 Ctrl+C 会被 Runner 转换为取消，只有第二次 Ctrl+C 恰好落在这个微秒级回调里才会触发；而且只有当调用方在事件循环拆除之前检查帧局部时才会暴露（`asyncio.run` 收尾时会取消并跑完任务，`_transport` 会清空 `request`）。因为这是冻结安全门的直接违例，修复成本又很低，所以定为 P1。

**修复建议**：闭包只持有 `weakref.ref(task)`，回调体写成 `ref = task_ref(); ...` 时注意不要把强引用绑定为局部（例如 `task_ref().cancel()` 一次调用完成）；或者把“只持有不透明引用的回调”纳入 [B] 规则并机检；增加一个请求级 deadline 真正触发的 V-FATAL 场景（复用 `dribble` 故障）。如果选择不修，必须作为 Owner 签署的 ACCEPTED-LIMITATION 显式列出，不能留在 NOT_VERIFIED 里。

### G1-05（P2）V-FATAL 场景覆盖缺口
5 个场景都只走 `engine.aggregate`。门面 `AmaneBatchIntegration` 全部入口与 `_impl`、结果模型（`_valid` / `_views` / `_summary` / `_retryable`）、构造期、取消响应各异常分支、metadata 失败、请求级 deadline（见 G1-04）、调用方取消 + 清理、二次取消，在 V-FATAL 中都没有动态证据。原合同第 1814 行要求门面 `async with` 的 Fatal 退出经 `__aexit__` / `aclose()` 履行关闭责任并保留原 Fatal，这一要求没有被验证。处置建议见 §6。

### G1-06（P3）取消归属的红孪生不完整
`mutant_run.py` 的三个变异（fired-only / no-uncancel / always-uncancel）各自确实能被对应场景区分（FACT：变异守卫 `:34-35` 证明改写生效；`test_attribution_red_twins_are_caught` 断言红 ≠ 绿）。它们**真实**证明了 O1/O2/O3 的检测能力。但以下内容没有红孪生：
* 删除 `(ce_seen and not fired[0])` 子句（`host_client.py:322`）。INFERENCE：只有当取消在进入 `_transport` 时已经挂起（自取消）或者库内部产生了不经 `task.cancel` 的 CancelledError 时才有区别，风险低。
* `response.aclose()` 期间的取消（`host_client.py:328-337`）。
* 引擎层吞取消 / 清理不处理中断（`engine.py:77-91`）只有正向测试，没有变异测试。
* 没有“实现产生的记录 ⊆ 63 行表”的检查，这也是 G1-01 能逃过的原因。

### G1-07（P3）`_valid` 不是全函数
`models.py:126` 在 `:131` 的类型检查之前就读取 `preview.rounds[0].origin_indices`；`:141` 对非 int 的 origin 做比较。FACT：`AmaneBatchPreview((), (), (1,))` 抛出 `AttributeError`。D-VALIDATE 的约定是非法输入只抛固定文本的 `AmaneBatchContractError`。修复：先逐项检查类型，再读取属性；origin 要求 `type(x) is int`。

### G1-08（P3）证据没有绑定代码版本
`P6_C1_HOST_MATRIX.json` 在 448c993 提交，之后 2bc7522 修改了 `credential.py` / `config.py`（R6.3 §6）；两个证据 JSON 都没有代码提交或文件哈希字段（`run_amane_batch_gate.py:149` 的 `peeled_commit=""`）。V-FATAL 证据（5271f0f）与 HEAD 的 `src/fc2_amane_batch` 一致（FACT：`git diff 5271f0f..HEAD -- src/fc2_amane_batch` 为空）。建议在最终提交上重跑 V-HOST，并让工具写入 `git rev-parse HEAD` 与被测源码的 SHA-256。

### G1-09（P3）client 在途被关闭
FACT（探针 E）：aggregate 在观察阶段时调用 `client.aclose()`，结果是 `AmaneBatchContractError: amane host client is closed`，`completed 0`，`in_flight 1`，`in_flight_detail [('e5-a1','CONFIRMED')]`。路径如下：`engine.py:85-100` 的 internal 分支 → `cleanup` → `_cancel_flow` → `_cancel_task` → `_check_open` 抛出 ContractError，而 `_cancel_flow` 只捕获 `AmaneHostCallError`（`_lifecycle.py:91`）。这属于误用（并发关闭），但审计会因此不完整。建议在 `_cancel_flow` 中把“client 已关闭”按 `UNCERTAIN_NO_RESPONSE` 处理，或者在 finish 之前保证清理不抛出。

### G1-10（P3）R6.3 的程序性问题
原合同 §10.5 规定“表 E（34 个；任何增减都是合同修订，需 Design Review）”。R6.3 §1 把表 E 改为 38 项，属于合同修订。本报告 §5 给出了 G1 的技术判断，但这不能代替 Design Review / Owner 签署。另外 R6.3 的节序是 §6 在 §5 之前，建议整理。

### G1-11（P3）EL-020 conftest 依赖执行顺序
见 §7(f)。修复方式本身正当，但它依赖包级 teardown 先于 `tests/contract` 执行（默认字母序成立）。在 `pytest-xdist` 或随机顺序下，`amane_batch.*` 仍可能与 CLOSED 测试的 `"amane"` 前缀检查同时存在。建议在交付说明中写明正式回归命令必须保持默认顺序，或者由 Owner 决定是否授权修订 CLOSED 测试，把前缀检查改为精确包名检查。

## 5. R6.3 逐节裁定

| 节 | 内容 | 裁定 | 理由 |
|---|---|---|---|
| §1 | 表 E 34 → 38（`AmaneBatchPreview.__post_init__` D-VALIDATE；`latest` / `retryable_indices` / `summary` T2） | **正当修正（需补 Design 签署，G1-10）** | 冲突真实存在：原合同 §20.4（第 2500-2508 行）要求这些派生成员和校验，而 §10.5 [M] 禁止结果模型定义公共可调用。处置面很窄：只读、不可变模型，不接触凭据或网络；静态门 `static_gate.py:333-334` 按模板机检。附带问题：D-VALIDATE 谓词不是全函数（G1-07）。 |
| §2 | V-SURFACE 范围：模块级公共函数只允许出现在私有模块与逐字的 `record_is_legal` | **正当修正，属于有界放宽** | 原合同既要求逐字的模块级函数（`record_is_legal`、`map_host_result`、`done_result_precheck`），又说“生产清单为空”，两者本身矛盾。私有模块位于边界之后，`static_gate.py:383-385` 对公共模块仍判 FAIL；`EXPECTED_PRIVATE_CLASSES` / `EXPECTED_DATA_CLASSES` 是封闭清单。这是放宽，但范围受控。 |
| §3 | V-STATIC 写入目标的 6 个显式例外 | **正当** | 每一项都对应合同本身要求的能力（状态对象、Auth 头、deadline 标志、冻结 dataclass 规范化、私有状态类、逐字代码）；`WRITABLE_PARAMETERS` / `WRITABLE_CLOSURE`（`static_gate.py:43-44`）逐处列出。 |
| §4 | [B] 白名单加入 `JUMP_BACKWARD_NO_INTERRUPT` | **正当（已核实）** | FACT：`dis` 显示 `submit_scrape` 中 `CLEANUP_THROW` 之后的回跳（偏移 60）不在任何异常表项内；该指令不检查 eval breaker，也不存储局部。即使按 [R] 的“任一字节码”强模型在此注入，帧局部也只有形参。 |
| §5 | HG-1 保守执行（保留工作树断言） | **正当，比原要求更严格** | 不弱化任何检查；代价是开发中途工作树不干净时历史测试会变红。是否删除守卫交由 Owner（OD-7），G1 不建议在没有人工授权时删除。 |
| §6 | 凭据构造不抛出；空凭据由 `AmaneHostConfig` 以固定文本拒绝 | **正当修正，没有发现新漏洞** | FACT：任何经过 T2 跳板帧的普通异常都会携带形参 `token`，所以“不抛出”是唯一能同时满足 C4 与 T2 的做法。核对：`_init` 对所有输入不抛普通异常（只有 `type(...) is str`、`len`、`ord`）；`config.py:119-120` 拒绝 `_usable()` 为假的凭据；到达 `AmaneHostClient` 的唯一途径是经过校验的 `AmaneHostConfig`（`dataclasses.replace` 会重新校验；`copy` 只复制已校验的对象；`pickle` / `deepcopy` 会被凭据拒绝）；应用层 `engines.py:89-101` 正确捕获 `AmaneBatchConfigError`。V-CANARY 用 6 种非法令牌验证。剩余注意点（P3 级，不单列）：凭据可以通过再次调用 `__init__` 或直接赋值 `_token` 改变，这是 Python 本身的限制；用 `object.__new__` 伪造的 config 会在 `auth_flow` 中触发 `TypeError`，被归为 `HOST_NETWORK`，不会泄漏。 |

## 6. V-FATAL 覆盖缺口（476 / 818）的处置建议

**交付说明的结论是否诚实**：数字与 NOT_VERIFIED 标注诚实；对原因的描述不准确（G1-03）。此外，未到达区域里存在一个**真实违例**（G1-04）。这说明“未到达”不能默认视为良性。

按类别给出处置（数字来自 `probe_vfatal_denominator.py`，按 `(qualname, offset)` 去重后共 812 个点）：

| 类别 | 约数 | 是否重要 | 处置 |
|---|---|---|---|
| A. `RESUME` 检查点（164，全部未到达） | 164 | **重要**：包括所有实际执行过的函数入口 | 修复工具（G1-03）后重跑；不得以结构论证代替，因为这正是“工具从未注入”的部分 |
| B. 构造期（client / engine / credential / config 的 `_init` / `_validate` / `_problem` / `_is_number` / `_is_loopback`） | 约 40 | **重要**：`AmaneHostCredential._init` 的局部持有原始令牌 | 增加构造场景（在注入窗口内构造）。`__init__` 入口 `RESUME` 维持 GOV-R5R3-CRED / L6-31（Owner OD-1）；`_init` 内部的点必须给出动态证据 |
| C. 事件循环回调 `_expire` | 2 | **重要，已实测违例** | 按 G1-04 修复后补一个请求 deadline 场景重跑；或 Owner ACCEPTED-LIMITATION |
| D. 门面与结果模型（`AmaneBatchIntegration.*`、`models._valid/_views/_summary/_retryable`、`_preflight`） | 约 150 | 中：这些帧不持有凭据或响应体，但第 1814 行的 Fatal 退出语义需要动态验证 | 增加门面场景（preview / preview_root / retry_failed / `async with` 中致命）；单纯的模型函数可以按“调用点均在门面受保护区内”给出机器生成的调用图证明，按分支整体处置（G0D-07） |
| E. 引擎内未走到的分支（`_cancel_flow` 错误分支、metadata 失败、`_abandon` 中断、`run` 的部分循环） | 约 40 | 中高：这里有响应数据局部，且关系到 OPTION A 致命后零 I/O | 增加场景：取消 POST 失败 / missing、确认后观察失败、metadata 404 / 超时、调用方取消、二次取消 |
| F. 只供调用方使用的公共 T1/T2 入口（`observe_task` / `cancel_task` / `fetch_metadata` 等的公共跳板） | 约 30 | 低 | 由 [A]/[B] 模板证明 + V-STATIC [R] 覆盖；可按结构处置，并在证据中逐点引用 |
| G. 纯辅助函数（`_wire.prescan` 分支、`_mapping` / `record_is_legal` 的局部函数与生成器表达式） | 约 90 | 低 | 都在边界受保护区内执行，帧会被边界处理体清理；用机器生成的“调用点 ⊆ 受保护区”证明按分支整体处置 |
| H. PEP 649 `__annotate__` 等编译器簿记函数 | 约 10 | 无 | 运行时不执行（除非显式内省注解）：结构不可达，记 N/A |
| I. `pre-call-substitute`（10，模式从未运行） | 10 | 中 | 修复工具后确认可触发 |

k = 2 / k = 3（NOT_RUN）维持 NOT_RUN，不得计为 PASS。

## 7. 按审核要点的其它核对结果

**(a) 凭据安全**：主体正确（FACT）。`AmaneHostCallError` / `AmaneBatchContractError` / 新建的 `CancelledError` 都在 except 块之外抛出，`__context__` / `__cause__` 为 None；`_call` 在抛出之前重绑 `body` / `obj`（`host_client.py:228-249`）；`_transport` 的 `except Exception` 不绑定名字，`request` / `response` 在返回前清空（`:327-335`）；凭据的 repr、pickle、copy、eq 都符合模板。V-CANARY 的 30 个组合加上取消出口都为绿。例外：G1-04（致命路径），以及第 5 节 §6 的剩余注意点。UNKNOWN：asyncio / proactor 自身回调帧（例如写缓冲中含请求字节的局部）在第二次 Ctrl+C 下可能暴露，不属于本包帧，审计器与 V-FATAL 都不覆盖，建议作为 L6 局限显式记录。

**(b) 取消 / 超时归属**：`_transport` 的分类点（`:320-326`）逻辑正确：计数比较、自己的取消通过 `uncancel` 撤销、同一轮的竞争由调用方胜出。三个红孪生真实有效（G1-06 为补充项）。缺陷在引擎层：G1-01。

**(c) 宿主副作用与账本**：每个 aggregate 只 POST 一次（`_lifecycle.py:172-183`），从不重试；取消体为 `{"action":"cancel","task_ids":[该 id]}`（`host_client.py:189`）；202 丢失 ⇒ `CREATION_UNKNOWN`，不再发任何请求（测试 `test_lost_202...`）；DONE 预检失败 ⇒ 零 metadata 请求（`_lifecycle.py:232-234`，测试逐例覆盖）。`record_is_legal` 与 63 行表等价（V-RECORD 测试质量好：7680 组合 + 命名反例 + 全函数性）。缺陷：G1-01、G1-09（实现会产生非法记录 / 不写记录）。

**(d) 线上严格性与映射**：状态码映射、拒绝 cookie（`DefaultCookiePolicy(allowed_domains=[])`，测试断言请求不带 Cookie）、不跟随重定向（302 ⇒ `HOST_HTTP_UNEXPECTED`）、请求头集合、路径模板、`map_host_result` / `done_result_precheck` 与合同逐字一致（V-C9 测试），都符合合同。值级来源（`build_metadata`）只为非空字段登记 `PLUGIN_SOURCE_ID`。缺陷：G1-02。

**(e) 致命异常**：见 G1-03 / G1-04 / G1-05 与 §6。no-scrub 红孪生（105 个违例）证明审计器与注入器在已到达的点上能检出“处理体不清理 traceback”的错误。

**(f) 范围**：CLOSED 包零 diff（FACT，§2）。`test_amane_batch_scope_gate.py` 的允许清单、零 diff 清单与授权提交检查都合理；修改过的 7 个历史测试只出现在授权提交 21a088a / 6b24d3c 中（测试 `:64-69` 机检）。EL-020 conftest：**正当修复，没有隐藏问题**。CLOSED 测试 `tests/contract/test_materialization_architecture.py:388-402` 只弹出顶层名为 `amane` / `httpx` / `requests` 的模块，却断言 `sys.modules` 中没有任何名字以 `"amane"` 开头的模块；测试辅助包 `amane_batch.*` 因前缀相同而被误判。conftest 只在本包测试结束后删除 `amane_batch*` 测试模块，不触碰被测代码，也不改变 CLOSED 测试的检查（它守护的 `fc2_amane_batch` 不以 `amane` 开头，`amane` 宿主包本身仍受检查）。脆弱性见 G1-11。

**G0D-01..04（R6.2，G1 负责核对）**：抽查结果显示都已落实。处理体白名单含 `LOAD_GLOBAL` / `BUILD_TUPLE`（`static_gate.py:554-558`）；只允许访问 `sys.version_info`、`itertools.count`（`:129-132`）；`_ENGINE_INDEX` 例外（`:87-89`，`engine.py:60`）；禁止 `global` / `nonlocal`（`:149-153`）；字面量 `getattr` / `__setattr__` 有红孪生（`test_amane_batch_static.py:124-125`）；V-DEPS 位于应用层 `fc2_organizer_app/runtime_check.py`。没有逐条重放全部红孪生，所以这里是 FACT（存在且为绿）而不是穷尽审计。

## 8. 依赖与未运行项（UNKNOWN / NOT_RUN，不计为 PASS）
* V-HOST：未在本审核中运行真实宿主，依据是 `P6_C1_HOST_MATRIX.json`（43/43，生成于 448c993，见 G1-08）。
* V-FATAL k = 2 / k = 3、V-RELEASE、E6-28、E6-24、E6-10 溢出：交付说明已标 NOT_RUN，本审核同意，不计为 PASS。
* 全仓回归：未在本审核中运行（只在范围内运行了 tests/amane_batch）。

## 9. 放行条件（重新提交 G1 delta 时核对）
1. G1-01 修复并补测试（含 `asyncio.timeout` 变体与“记录 ⊆ 合法表”的实现级检查）。
2. G1-03 修复工具（RESUME 注入、正向对照、构造进入窗口）并重跑 V-FATAL 绿与红孪生；按 §6 给出逐类处置。
3. G1-04 修复或取得 Owner 签署的 ACCEPTED-LIMITATION；增加请求 deadline 的 V-FATAL 场景。
4. G1-02 修复（P2，建议同批完成）；G1-05 补场景或逐类处置。
5. R6.3 表 E 修订（G1-10）取得 Design / Owner 签署。

---
探针脚本（仓库之外，只连接本机回环故障宿主）：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g1\probe_wire.py`、`probe_cancel_metadata.py`、`probe_monitor_resume.py`、`probe_vfatal_denominator.py`、`probe_fatal_expire.py`、`probe_dis.py`、`probe_preview_valid.py`。
