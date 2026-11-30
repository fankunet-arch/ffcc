# P6-C1 Design-R6.1：对 G0 复核（FAIL）的逐项修订

```text
文档类型    : Design-R6（PHASE6_C1_DESIGN_R6_REVISION.md）的增量修订；与 R6 一起构成 Design Accepted Head 候选
上一轮      : R6 @ 88fbe1e —— G0 VERDICT: FAIL（P0 0 / P1 6 / P2 7 / P3 2）；复核报告原文：docs/review/G0_R6_INDEPENDENT_REVIEW.md
优先级      : 原合同 < R6 < 本文件（冲突时以本文件为准；本文件逐条列出被改写的条款，不再使用“凡冲突以本修订为准”的笼统说法）
状态        : DESIGN-R6.1 CANDIDATE — G0 DELTA REVIEW REQUIRED
```

本轮只做 G0 指定的有界文本修订（“最小修复路径”1–5 及 P2 / P3 项）；不新增设计研究，不恢复设计原型证明。

---

## 0. G0 发现处置总表

| G0 | 处置 | 本文件位置 |
|---|---|---|
| G0-01 | 恢复 C9 全部构造约束与原合同 §10.5 规范入口模板 + [M] / [A] / [B] / [R]，对真实实现在 3.14 上执行；致命处理体改为**零检查点**的内联形式，并配红孪生 | §1 |
| G0-02 | V-FATAL：出现序号覆盖、k = 2 / k = 3 分层、收敛与裁决规则、注入工具完整性要求 | §2 |
| G0-03 | 检查点模型更正为“CALL 指令本身”；挂起点 `throw()` 显式排除并给出理由与替代场景 | §2.1、§2.6 |
| G0-04 | 撤回 R6 §3.4；原 `gate:host_attempt_record_types` + `gate:record_is_legal` + 第 10.3.4 节 63 行表恢复为唯一规范 | §3 |
| G0-05 | V-STATIC 改为封闭白名单；V-SURFACE = 原 [M] 逐字 + 范围定义；红孪生三变体；TCB 依赖固定版本 + 依赖矩阵守卫 | §4 |
| G0-06 | CRED：T2 + [B] 强制；分类谓词逐字采用原合同并限定到单一偏移；签名扫描；裁决机制与记录位置；产品缓解成为工作包 D 需求并有测试 | §5 |
| G0-07 | E6 / M6 / L6 逐项对账；取消归属 O1–O6 / R1–R11 / RC10 + 三个红孪生并入 V-CANCEL；M6-50 并入 V-STATIC | 附录 B / C / D |
| G0-08 | 致命路径的记录语义、`fatal_observed` 告警、快照字段变更列入被改写条款、断言 ③ 按 attempt 归属 | §6 |
| G0-09 | 被改写的“不变”条款逐条列出 | §7 |
| G0-10 | 运行时版本守卫 + 安装包固定解释器补丁版本 + 新局限 L6-39；被取代的多解释器条款列入 §7 | §8 |
| G0-11 | 授权 EL-003..EL-005 的测试修复：精确文件、行数上限、机检；P6 范围门 allow-list 修订 | §9 |
| G0-12 | 三份文档加入指向 R6 / R6.1 / G0 的状态块（本提交） | 三份文档首部 |
| G0-13 / G0-14 | ERROR_LEDGER / 恢复清单更正（本提交） | ERROR_LEDGER.md |
| G0-15 | V-FATAL 增加 `args` / `__dict__` / `__notes__` / 类型不变与“相等但身份不同”的令牌探针；账本单一写入的静态门 | §2.4、§4 |

---

## 1. C9 与规范入口模板（G0-01）

1. **原合同 C9（第 8.3.1 节第 4 点）全部构造约束恢复为有效**，对真实实现执行：① 冻结表 E 的 34 个入口必须逐字是原合同 §10.5“规范入口模板”中的 T1 / T2 / E-INIT / L-REDACT / L-REFUSE / L-IDENTITY / D-VALIDATE（受保护区之外不得有语句）；② 边界帧局部变量不得持有凭据 / `Request` / `Response` / 响应体或其派生对象；③ `_transport` 不得有致命处理体；④ 致命处理体之前不得调用任何函数。
2. **规范致命处理体（改写原合同 C1 / C9 中的 `try: _fatal_scrub(e) … except BaseException` 形式）**：

   ```python
   except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
       <本帧拥有的响应数据局部> = None      # 仅 _call 等拥有者：纯 STORE_FAST（可为零条）
       _fe.__traceback__ = None
       _fe.__context__ = None
       _fe.__cause__ = None
       raise
   ```

   处理体在异常表范围内**零检查点指令**：只允许 `PUSH_EXC_INFO` / `CHECK_EXC_MATCH` / `POP_JUMP_IF_*` / `STORE_FAST` / `LOAD_FAST*` / `LOAD_CONST` / `STORE_ATTR` / `COPY` / `SWAP` / `POP_TOP` / `RERAISE` / `RAISE_VARARGS 0` / `POP_EXCEPT` / `NOP` / `CACHE` / `EXTENDED_ARG` / `NOT_TAKEN` 及编译器为 `as _fe` 生成的清理指令；任何 `CALL*` / `RESUME` / `JUMP_BACKWARD` / `SEND` / `YIELD_VALUE` 即 FAIL。T1 / T2 的 `co_varnames` 恰为形参 + `_fe`。
3. **入口门**：原合同 §10.5 的 [M] / [A] / [B] / [R] 四项检查（原文 L1591–1597）对真实 `src/fc2_amane_batch/` 在 CPython 3.14（§8 固定的补丁版本）上逐字执行，模板中的处理体以第 2 条为准；[B] 两侧复核与受保护区定义（含 3.12+ 隐式 `StopIteration` 表项排除、非空洞化对账）不变。
4. **红孪生（V-C9）**：处理体内调用 `_fatal_scrub()`；`_transport` 含致命处理体；边界帧把 `Request` 存入局部 / 容器；入口在 `try` 前多一条语句；受保护区之后追加 `CALL`；以及原 M6-59 / M6-75 / M6-76 / M6-88 的全部形态——均须使 V-C9 变红。
5. R6 §1 中“C9 见本文件 §3.2”的悬空引用作废，以本节为准。

## 2. V-FATAL（G0-02、G0-03、G0-15）

### 2.1 检查点模型（CPython 3.14，更正）

* `RESUME`（`oparg & 3 < 2`）：在该指令处投递。
* `JUMP_BACKWARD`：在该指令处投递。
* `CALL` / `CALL_KW` / `CALL_FUNCTION_EX` 族：**被调返回之后、结果被丢弃，异常归属于 CALL 指令本身的偏移**（`tb_lasti` 指向 CALL；异常表按 CALL 偏移查找）。把每条 CALL 族指令都算作检查点是**超集**（特化后的部分 CALL 实测从不投递），超集只会多测、不会少测。
* 注入工具必须让异常以“被调已完成、结果被丢弃、归属 CALL 偏移”的语义出现（例如对 C 被调使用 `sys.monitoring` 的 `C_RETURN` 回调抛出；对 Python 被调在其 `PY_RETURN` 处抛出并把该被调帧标记为**注入伪迹**——审计器精确跳过这一个帧对象，其余帧照常审计）；每次注入后工具**自检**：被测帧的 `tb_lasti` 必须等于目标偏移，不等即该次记为 `UNREACHED`（工具错误），不计 PASS。

### 2.2 注入范围与出现序号

* 分母：`src/fc2_amane_batch/**` 全部代码对象上按 §2.1 由 `dis` 静态求得的检查点集合（逐点列出）。
* 场景：S1 成功；S2 观察失败 → 内联清理（含 ≥ 5 轮清理轮询的变体 S2G5）；S3 提交失败；S4 调用方取消 → 清理；S5 DONE → metadata；S6 门面 preflight + preview；S7 凭据 / 配置构造；S8 第三方注入点（httpx 传输内部的 5 个补丁点，原 E6-09）。
* 出现序号：每个（代码对象，偏移）在每个场景中注入**首次、第二次、最后一次**出现；清理循环内的点另外按轮次身份注入第 1、2、末轮，以及 S2G5 的第 4、5 轮。目标身份 = （代码对象，`co_firstlineno`，偏移，场景，出现序号，轮次）。

### 2.3 k = 2 / k = 3

* **k = 2（分层验证）**：第一个致命落在 `_transport` / `_call` / `_run` / `_cleanup` / `aggregate` 的每个检查点（首次出现），第二个落在其后、到达边界处理体之前执行到的**每一个**检查点。处理体内部由 §1 第 2 条在结构上排除（零检查点），无需注入。
* **k = 3（抽样，披露）**：第一个点每 25 个取 1，第二个点每 5 个取 1，第三个点取其后全部；结果单列，不作 PASS 分母（与原合同 L6-30 的“计划点验证”口径一致并如实标注抽样率）。

### 2.4 每次注入的断言

① 到达调用方的是注入的同一实例（`is`），且类型、`args`、`__dict__`、`__notes__` 与注入时逐项相等（G0-15）；② 独立审计器沿 `gc.get_referents` 遍历异常图（含 C 级槽位），跳过所有权对象与 §2.1 的注入伪迹帧，不可达：任何带 `Authorization` 的 `httpx.Request` / `httpcore.Request` / `Response.request`、响应体字节、令牌——审计令牌使用与被测令牌**相等但身份不同**的探针字符串（R3-EV-01）；③ 按 `X-FFCC-Attempt` 归属到**观察到致命异常的那个 attempt** 的 HTTP 请求数 = 0（并发场景中兄弟 attempt 的合法清理不计入，G0-08）；④ 无遗留 P6 task / deadline 定时器；⑤ OPTION A 释放边界上无带凭据的 Request、无连接、无新增线程。

### 2.5 收敛与裁决规则（G0-02(3)）

* **V-FATAL = PASS** 当且仅当：静态分母中的每一点（含 §2.2 的出现序号目标、§2.3 的 k = 2 目标）要么注入且全部断言通过，要么有逐点处置，处置只能是：(a) **结构上不可达的机检证明**（例如该指令只在一个经 AST 证明恒假的分支内；证明脚本与输出进入证据）；或 (b) **`ACCEPTED-LIMITATION`**，由 G1 独立审核者提出、Owner 在 `docs/review/V1_OWNER_DECISIONS.md` 签署，并写入 L6。
* 其余任何点 ⇒ V-FATAL = `NOT_VERIFIED`，**阻断 G1 与发布**。开发者不得自行豁免。原 `+2482` 类点（显式 `aclose()` 抛普通异常后再遇致命）按本规则处理：先尝试用回环宿主的连接重置构造到达；构造不到则走 (a) 或 (b)。
* 唯一的预设例外是 §5 的 `G1-KNOWN-EXPOSURE` 单点（单独计数，永不计入 PASS 分母）。

### 2.6 挂起点上的 `throw()` 投递（G0-03）——显式排除并给出替代证据

* **排除理由**：① 真实信号在**运行中的字节码**的 eval-breaker 处投递，不会在挂起的协程内投递；② 在 `asyncio.run` 下 `SIGINT` 被转换为主 task 的取消（`CancelledError`，由 V-CANCEL 覆盖）；③ `GeneratorExit` 经 `coroutine.close()` 到达挂起点时被 `close()` 吞掉，不会作为异常到达任何调用方；④ 任意 `coro.throw(致命)` 属主动进程内注入（B1）。
* **替代证据（必须执行）**：场景 F-SUSP——在自建事件循环中让 `KeyboardInterrupt` 从 `run_until_complete` 抛出（aggregate 挂起于网络等待），随后按 OPTION A 关闭循环与所有者对象：断言该异常不可达敏感对象（§2.4 ②）、`close()` 期间 P6 不发起 HTTP、无遗留 task / 定时器 / 连接。该排除列入 §7（被改写条款）。

### 2.7 注入工具完整性（原 C1 / C6 / C7 / C8 与 M6-89 / 90 / 96..99 / 104）

精确目标身份匹配（§2.2 的六元组）；不匹配记 `UNREACHED` 而不是 `FIRED`；错目标自检（故意给出不存在的目标必须全部 `UNREACHED`）；工具或验证器崩溃记 `FAIL`，不得计为“变异被检出”；结论三态 PASS / FAIL / NOT_VERIFIED，退出码 0 不是 PASS 的充分条件；全部计数由原始输出独立重算（第二个脚本只读原始 JSONL）。

## 3. 记录合法性（G0-04）

* 撤回 R6 §3.4。原合同 §10.3.1 的 `gate:host_attempt_record_types` 与 `gate:record_is_legal`（原文 L1186–1332）以及 §10.3.4 的 63 行可产生记录表恢复为**唯一规范**，在真实实现中**逐字采用**（谓词为可执行代码，不是不收敛的来源）。
* 被取代的只有“独立参考模拟器”及其在原型上的 Gate B 运行：V-RECORD 改为——7680 个基础组合上“谓词接受 ⇔ 在 63 行表中”（表即 oracle）；对每条可产生记录做原 E6-08 的 12890 个字段 / 类型级破坏；28 条规则逐条消融；x-01 严格类型与 R5-R2-05 封闭枚举 / 全域性用例；以及 G0 报告的 CX1–CX22 全部被拒。真实实现在 V-HTTP / V-CANCEL / V-LEDGER / V-HOST 中产生的每一条记录必须属于 63 行表（可产生性对账）。
* 致命路径的记录语义见 §6。

## 4. V-STATIC（封闭白名单）与 V-SURFACE（G0-05、G0-15）

**V-STATIC（对 `src/fc2_amane_batch/**/*.py` 的每个文件；失败即关闭）**：

1. **Dunder**：除下列白名单外，禁止读取或写入任何以双下划线开头并结尾的属性：`__init__`、`__post_init__`、`__repr__`、`__str__`、`__format__`、`__reduce__`、`__reduce_ex__`、`__getstate__`、`__copy__`、`__deepcopy__`、`__eq__`、`__hash__`、`__aenter__`、`__aexit__`、`__all__`、`__slots__`、`__doc__`（类 / 模块定义处），以及规范致命处理体中对 `_fe` 的 `__traceback__` / `__context__` / `__cause__` 三个写入。由此 `__dict__` / `__class__` / `__builtins__` / `__setattr__` / `__delattr__` / `__getattr__` / `__getattribute__` / `__init_subclass__` / `__set_name__` / `__class_getitem__` 等一律被拒（含经 `object.` / `type.` 调用的形式）。
2. **变异目标**：属性存储 / 删除、下标存储 / 删除、增量赋值，以及对 `append` / `extend` / `insert` / `update` / `setdefault` / `pop` / `popitem` / `clear` / `remove` / `discard` / `add` / `sort` / `reverse` 的方法调用，**只允许**作用于：(a) 本函数内以字面量或构造调用新建、且未经参数 / 返回值 / 属性 / 闭包逃逸的局部名；(b) `self._<私有名>` 及其以字面量为键的下标；(c) 规范致命处理体中的 `_fe` 三个槽位。
3. **禁止给 `self` 的公开名赋值**（`self.x = …`）；冻结 dataclass 的 `__post_init__` 只允许 `object.__setattr__(self, "<字面量私有或声明字段名>", …)` 这一种形式（白名单例外，逐处列出）。
4. **类级**：只允许表 E 中的 dunder 与 dataclass / Enum 声明；禁止元类关键字、类装饰器（`dataclass` 除外）、`__init_subclass__`、类体内的动态赋值。
5. **调用黑名单**：`setattr` / `delattr` / `getattr`（字符串非字面量时）/ `globals` / `vars` / `locals` / `exec` / `eval` / `compile` / `__import__` / `importlib.*` / `type(…, …, …)` / `types.ModuleType` / `sys.modules` / `builtins.*`；原合同 C8 全部禁用名（`gc` / `inspect` / `sys._getframe` / `frame.clear` / `f_locals` …）；`asyncio.shield` / `timeout` / `wait_for` / `create_task` / `ensure_future` / `gather` / `TaskGroup` / `to_thread` / `threading`；`logging`、文件 / 环境 API（原合同 §6.4）。
6. **M6-50**：包内不得有模块级可变对象（模块级赋值只允许字面量常量、`frozenset` / `tuple` / `MappingProxyType` 字面量、类与函数定义）、`TRACE` / `HOOK_*` 名、环境变量读取。
7. **账本单一写入（G0-15 / R5-R5-02）**：`_AuditLedger` 的私有状态只能在 `_AuditLedger` 自己的方法内被写；其它模块 / 类对 `_ledger._*` 的任何存储或变异方法调用即 FAIL。
8. 原合同 C1–C8、宿主路径模板（§9.4）、import 白名单（§6.4）、公共构造面签名守卫（无 `transport` / `http_client` / `mounts` / `event_hooks` / `verify` / `proxy` / `trust_env` / `sleep` / `clock`）继续有效。

**V-SURFACE**：原合同 [M]（L1592）逐字执行，范围明确为：包内**每个模块（含私有模块）**的全部模块级名字；每个类（递归嵌套类）MRO 中每个成员的原始属性；类与模块上容器（`tuple` / `frozenset` / `dict` 及其嵌套）的递归内容；每个函数的 `__dict__`（必须为空）。“入口”= 函数、`staticmethod` / `classmethod` 包装的函数、`property` 访问器（**含 dunder**，表 E 中的 11 个 dunder 计入）。集合必须等于表 E（34 项）。另加**签名扫描**：除 `AmaneHostCredential.__init__` 外，任何入口不得有名为 `token` / `secret` / `password` / `credential_value` 或注解为 `str` 且语义为凭据的形参（§5）。

**红孪生**：Reviewer C 的 N1–N3 / N5、NX1–NX10、NY1–NY3、NZ1–NZ4、MR4 的形态，每种各配三个变体——字面形态、别名形态（`b = __builtins__`、`d = mod.__dict__`、`set_ = object.__setattr__`）、方法调用形态（`.update(...)` / `.append(...)` / `.setdefault(...)`）——植入真实包的临时副本，V-STATIC 或 V-SURFACE 必须变红且非崩溃。

**TCB 依赖固定版本与矩阵守卫**：`httpx==0.27.2`、`httpcore==1.0.9`、`anyio==4.15.1`、`h11==0.16.0`、`sniffio==1.3.1`、`certifi` 与 `idna` 固定为安装包中的确切版本（发布时记录）；V-DEPS（原 M6-55 / `dep_matrix` 的等价物）在固定版本上执行依赖源码 AST 扫描（无把 `Request` 放入异常字段的位置），安装版本不在矩阵内时 P6 门面拒绝启动并提示（不是静默降级）。

## 5. GOV-R5R3-CRED（G0-06）

1. `AmaneHostCredential.__init__` 必须是 T2 模板并通过 [B]（受保护区两侧除 `RESUME` 外无检查点 / 局部存储）。
2. `G1-KNOWN-EXPOSURE` 的分类谓词**逐字采用原合同 L1839**，并限定为：代码对象 = `AmaneHostCredential.__init__`，偏移 = 其 `RESUME oparg=0` 的偏移，路径 = `tb_frame[__init__].f_locals['token']`，对象与调用方实参同一。任何其它点、路径或对象上的可达 = V-FATAL 违例。
3. 签名扫描（§4 V-SURFACE）保证只有这一个入口接收原始 secret（Reviewer C 条件 ②）。Reviewer C 条件 ③（多解释器）由 §8 的单一固定运行时取代，列入 §7。
4. **裁决机制**：G0 delta PASS ⇒ L6-31 状态为 `ACCEPTED-LIMITATION — PENDING OWNER RATIFICATION`（允许 S1 开工）；Owner 在 `docs/review/V1_OWNER_DECISIONS.md` 签署后 ⇒ `ACCEPTED-LIMITATION`（发布 G3 的前置条件）；Owner 否决 ⇒ 维持 `BLOCKED — SECURITY AUTHORITY` 并阻断发布。状态同步写入 L6-31 与 ERROR_LEDGER。
5. **产品缓解（工作包 D 需求 D-CRED-1..3，有测试）**：D-CRED-1 应用层只在 `fc2_organizer_app/engines.py` 的一处构造 `AmaneHostCredential`，每个会话一次（AST 测试）；D-CRED-2 应用不使用 `faulthandler`、`traceback` 的 `capture_locals`、`logging` 的局部变量格式化，也不把 traceback 写入报告 / 日志文件（AST + 输出扫描测试）；D-CRED-3 token 只从配置目录的单独文件读取，读取后局部立即重绑为 `None`（AST 测试）。

## 6. 致命之后（G0-08）

* 致命路径**不写**终态记录：处理体是零检查点的纯赋值（§1），只置 `poisoned = True`（若致命落在该赋值之前，由所有者责任保证不再复用）；致命时处于在途状态的 attempt 留在 `in_flight_detail` 中。
* `AmaneHostAuditSnapshot` **新增字段** `fatal_observed: bool`（本条改写原合同 §20.5 的冻结字段集合，列入 §7）。`fatal_observed == True` 时：快照只承诺不抛异常、不含 F；门面与应用层必须给出原合同 §10.4 的告警（“宿主上可能仍有任务在写入 Metadata”），并把在途明细中阶段为 `ATTEMPTED` / `CONFIRMED` 的每一项作为**不确定项**报告。
* V-FATAL 断言 ③ 按 `X-FFCC-Attempt` 归属（§2.4）。

## 7. 被改写的原合同条款（G0-09；逐条）

| 原条款 | 改写为 |
|---|---|
| §8.3.1 C1 中致命处理体 `try: _fatal_scrub(e) … except BaseException` 形式 | 本文件 §1 第 2 条的零检查点内联形式；C1 的其余规则不变 |
| §8.3.1 C9 与 §10.5 规范入口模板 | 恢复有效（§1），处理体按 §1 第 2 条；`_e2` 从 `co_varnames` 中删除 |
| §10.2 第 6 条（致命处理）、第 10 条（每个出口同步写完整记录）中的致命部分 | §6：致命不写记录、置 `poisoned`；普通出口仍同步写完整记录 |
| §10.3.1 / §10.3.4 | **不改写**（R6 §3.4 撤回，§3） |
| §10.5 窗口探针、F3 证据、覆盖口径、G15 / H12 / H26 / `+2482` 的原型义务 | §2（真实实现上的 V-FATAL） |
| §10.5 挂起点投递（检查点模型中的 `SEND` / `YIELD_VALUE`） | §2.6 显式排除 + F-SUSP 替代场景 |
| §20.5 字段集合 | 新增 `fatal_observed`（§6） |
| §20.5“致命记账完整性”第 1–5 条 | 被 R6 §3.3 + 本文件 §6 取代 |
| E6-08 / E6-09 / E6-17 / E6-25 的多解释器清单；OPTION A 第 6 条的四解释器；Reviewer C 对 CRED 的条件 ③ | §8 的单一固定运行时 |
| E6 / M6 全表 | 附录 B / C 逐项 |
| L6-21 … L6-38 | 附录 D 逐项 |

## 8. 运行时（G0-10）

* 正式支持运行时 = 安装包随附的 **CPython 3.14.10 / Windows x64**（补丁版本固定；发布时记录解释器文件哈希）。理由更正：组织器进程（含 `fc2_amane_batch`）由安装包自带的解释器运行，与 Amane 宿主是否要求 3.14 无关；单一运行时是为了让 V-FATAL / V-CANCEL / V-RELEASE 的结论对应于实际发布的二进制。
* **运行时版本守卫**：`AmaneHostClient.__init__`（经 `_impl`）在 `sys.version_info[:2] != (3, 14)` 时抛 `AmaneBatchConfigError`（固定文本）；应用层启动时对非随附解释器给出明确提示。
* 解释器补丁版本升级 ⇒ 必须重跑 V-FATAL、V-CANCEL、V-RELEASE、V-C9、V-DEPS 后才能发布。
* **新增 L6-39**：`pyproject.toml` 的 `requires-python >= 3.11` 是 Core wheel 的历史声明；`fc2_amane_batch` 与应用层在 3.11–3.13 上为 `UNSUPPORTED`（运行时守卫拒绝），3.14 的其它补丁版本为 `UNVERIFIED`。

## 9. 测试修复授权与范围门（G0-11）

* 依据 Owner 合同 §2.1，授权提交 `21a088a`（EL-003..EL-005）修改下列 CLOSED 测试文件，且只限于此：`tests/unit/discovery/test_discovery_models.py`（≤ 44 行）、`tests/unit/execution/test_execution_seal.py`（≤ 22 行）、`tests/unit/execution/test_execution_manifest.py`（≤ 8 行）、`tests/unit/discovery/test_discovery_basic.py`（≤ 4 行）、`tests/unit/http/test_httpx_transport_decode_c3.py`（≤ 30 行）；机检：该提交 `src/` 零 diff、`ast.Assert` 节点数不减少、测试函数名集合不变。
* P6 范围门（原合同 §5.4 第 7 条 / E6-01）的 allow-list 增加：上述 5 个文件（仅限 `21a088a` 的 diff）；`ERROR_LEDGER.md`、`LESSONS_LEARNED.md`；`docs/review/V1_*`、`docs/review/G0_*`、`docs/review/G1_*` …；`docs/specifications/PHASE6_C1_DESIGN_R6*.md`、`docs/P7_*`、`docs/P8_*`；`docs/acceptance/evidence/PHASE8_*`；`src/fc2_amane_batch/**`、`src/fc2_organizer_app/**`；`tests/amane_batch/**`、`tests/app_v1/**`；`tools/` 中新增的 P6–P8 工具与发布脚本（既有工具零 diff）；`packaging/**`。

---

## 附录 B：E6 对账（G0-07）

处置词：**保留**（原文作为真实实现义务，原型脚本名替换为真实实现上的等价测试）；**改写**（列出改动）；**取代**（给出理由）。

| E6 | 处置 | V-gate / 说明 |
|---|---|---|
| E6-01 | 保留 + §9 allow-list | V-SCOPE |
| E6-02 | 保留 | HANDOFF |
| E6-03 | 改写：`entry_gate_r3.py` / `boundary_dataflow_guard.py` / `commit_region_check_r3.py` 由 V-C9（§1）、V-STATIC / V-SURFACE（§4）取代；其余逐字保留（含 M6-50、签名守卫、路径模板） | V-C9、V-STATIC、V-SURFACE |
| E6-04 | 保留 | V-CONFIG |
| E6-05 | 保留 | V-HTTP |
| E6-06 | 保留（含 1/4 上限实测） | V-WIRE |
| E6-07 | 保留（`precheck_equiv_r3.py` 改为对真实实现的等价测试；“与原型实现一致”一项取代——原型不再存在） | V-MAP |
| E6-08 | 改写：§3；解释器清单按 §8 | V-RECORD |
| E6-09 | 改写：取消 / 清理 / slowloris / 定时器记账 / R1–R11 + 三红孪生（只按 fired 判超时、不 uncancel、无条件 uncancel）/ RC10 / 真实取消 schema / 送达 ≠ 已验证 / 严格 GET / C 级槽位孪生 / 帧安全静态守卫 / 审计事件 = 0 / `reach` 自检 / 第三方注入点，全部**保留**并对真实实现执行；窗口探针、`ownership_proof_r2.py`、Reviewer C 的原型脚本原样运行、九解释器 → 由 §2 V-FATAL 取代（理由：对象是不再存在的原型） | V-CANCEL、V-FATAL、V-CANARY |
| E6-10 | 改写：O1 / O2-1..O2-12 / O3 / O4、19999 / 20000 / 20001 溢出、分段流式收集、x-02..x-05、R5-R2-06..08、R5-R3-03..05、ORPHAN-M1、门面并发（M6-20）全部保留，由**独立编写**的测试验证器在真实实现 + 回环代理账本上执行（验证器须通过其自身的单缺陷变异自检，原 M6-28 / 61..64 / 67..69 / 79..81 / 92..95）；`gateD_r*` / `counterfactuals_r*` 的原型 Authority 取代；致命记账探针按 §6 取代 | V-LEDGER |
| E6-11..E6-14 | 保留 | V-HOST |
| E6-15 | 保留 | V-HOST（确定性） |
| E6-16 | 保留 | V-HOST（route ownership ①–⑦） |
| E6-17 | 改写：保护面 / 强制失败矩阵 / 红绿孪生全部保留；解释器按 §8；CRED 按 §5 | V-CANARY、V-FATAL |
| E6-18 | 保留 | V-SCOPE |
| E6-19 | 保留 | V-SUMMARY（新增门名，内容即原 E6-19） |
| E6-20 | 保留 | V-SUMMARY |
| E6-21 | 改写：附录 C 中处置为“保留”的每一项 M6 必须使对应门变红且孪生为绿；“取代”项列出理由 | V-MUTATION |
| E6-22 | 保留（基线 = `8013e7d` 上的回归记录；P6 实现代码与 `4189b95` 相同） | V-REGRESSION |
| E6-23 | 保留 | V-HOST |
| E6-24 | 保留 | V-LIVE |
| E6-25 | 改写：§8 | V-RUNTIME |
| E6-26 | 保留 | V-EVIDENCE |
| E6-27 | 保留 | HANDOFF |
| E6-28 | 保留（未能使展示值实际改变 ⇒ `NOT_RUN` / `FAIL`，不得 PASS） | V-HOST |

## 附录 C：M6 对账（G0-07）

| M6 | 处置 | 对应门 |
|---|---|---|
| M6-01 … M6-27、M6-29 … M6-32、M6-34 … M6-39、M6-41 … M6-48 | **保留**（生产行为变异，对真实实现执行） | 原文所列 E6 对应的 V-gate |
| M6-28 | 保留：oracle 自检部分作为测试验证器的变异；生产侧“取消响应后后台继续轮询”变体保留 | V-LEDGER |
| M6-33 | 保留 | V-HOST（E6-28） |
| M6-40 | 改写：3.11.0–3.11.2 的 `asyncio.timeout` 缺陷不再适用（§8）；“清理依赖 `asyncio.timeout` 的取消计数语义”仍由 V-STATIC 禁止 | V-STATIC |
| M6-49 | 保留（`faultnet` 只导入标准库、与被测独立） | V-HTTP |
| M6-50 | 保留 | V-STATIC §4 第 6 条 |
| M6-51、M6-52、M6-56、M6-57、M6-58、M6-59 | 保留（对真实实现；M6-59 的判定由 V-C9 / V-FATAL 承担） | V-C9、V-FATAL、V-CANARY |
| M6-53、M6-54 | 保留 | V-CANCEL、V-FATAL |
| M6-55 | 保留 | V-DEPS |
| M6-60、M6-66 | 保留 | V-RECORD |
| M6-61 … M6-65、M6-67 … M6-72、M6-79 … M6-81、M6-92 … M6-95 | 保留（验证器 / reader 变异与生产 reader 变异） | V-LEDGER、V-CANCEL、V-WIRE |
| M6-73 | 取代：其验收门（`boundary_dataflow_guard.py` / `ownership_proof_r2.py`）已被证明不健全；Authority 由 V-C9 [A] / [B] / [R] 承担 | V-C9 |
| M6-74、M6-84 … M6-87、M6-100 … M6-102 | 保留（作为 V-SURFACE 红孪生，§4 三变体） | V-SURFACE |
| M6-75、M6-76、M6-88 | 保留 | V-C9 |
| M6-77 | 保留（并入 [R] 与 §2.7 工具完整性） | V-C9、V-FATAL |
| M6-78、M6-83、M6-96 | 保留（证据口径；相等但身份不同的探针；崩溃 ≠ 检出） | V-EVIDENCE、V-FATAL |
| M6-82、M6-91 | 取代：提交区 / GT-1..GT-5 属于致命记账完整性，已由 R6 §3.3 + §6 取代（致命后对象作废，OPTION A） | — |
| M6-89、M6-90、M6-97、M6-98、M6-99、M6-104 | 保留（作为 §2.7 注入工具完整性的自检变异） | V-FATAL |
| M6-103 | 改写：MR4 的结构形态由 V-STATIC §4 第 7 条（账本单一写入）判红；非致命多轮清理由 V-LEDGER（≥ 5 轮）验证 | V-STATIC、V-LEDGER |
| M6-105 | 保留（合同范围外的预算不得进入正式分母） | V-CONFIG、V-FATAL |

## 附录 D：L6 对账（G0-09）

| L6 | 处置 |
|---|---|
| L6-21、L6-24、L6-25、L6-29 | 保留（B1 / 植入凭据用例 / X-NARROW 的诚实边界不变） |
| L6-22、L6-26、L6-33 | 保留 |
| L6-23 | 改写：设计探针的多解释器结果作为历史记录；正式结论只看 §8 运行时上的 V-CANCEL / V-FATAL |
| L6-27 | 改写：§4 的固定版本（anyio 4.15.1 与原矩阵一致）+ V-DEPS；不在矩阵内 ⇒ 拒绝启动 |
| L6-28 | 取代：由 §2 的 V-FATAL 覆盖口径取代（检查点模型 k = 1 全量 + 出现序号；k = 2 分层；k = 3 抽样披露；任一字节码模型仅作披露） |
| L6-30 | 改写：B2 的证据范围 = §2（k = 1 全量、k = 2 分层、k = 3 抽样）；挂起点投递按 §2.6 |
| L6-31 | 改写：§5 的裁决机制 |
| L6-32 | 取代：致命记账（§6） |
| L6-34 | 保留：S1 必须对全部 34 个入口运行 V-C9 / V-SURFACE，未运行 = `NOT_RUN` |
| L6-35、L6-37、L6-38 | 取代：原型覆盖口径 / 原型结构门冻结表 / 原型预算残余；对应义务由 §2、§4 第 7 条、V-CONFIG 在真实实现上重做 |
| L6-36 | 改写：①（Reviewer x 原始反例）保持 `RECONSTRUCTED` 披露；② 按 §5；③ 取代（§6）；④ 按 R6 §3.2 + 本文件 §4（显式 Authority 修订，Owner 可另行安排 Reviewer C） |
| L6-39（新增） | §8 |
