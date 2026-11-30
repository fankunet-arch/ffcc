# P6-C1 Design-R6 合同修订：以真实实现验证替代设计原型证明（Implementation-Grounded Revision）

> **勘误指针（G0D-08）**：本文件经 G0 复核为 FAIL，已由 `PHASE6_C1_DESIGN_R6_1_DELTA.md`（R6.1）与 `PHASE6_C1_DESIGN_R6_2_ERRATUM.md`（R6.2）逐条修订；**§3.4 已由 R6.1 §3 撤回**（原 `record_is_legal` 与 63 行表恢复为唯一规范），§3.1 的检查点模型、§3.2 的 V-STATIC、§3.5、§3.6 均以 R6.1 / R6.2 为准。

```text
文档类型            : 对 PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT.md（下称“原合同”）的正式修订
修订授权            : Owner 合同 FFCC-FINAL-20261130 §3（设计修订授权）、§4 A3（过度复杂设计的有依据修订）、§10.3（禁止低价值消耗）
修订基线            : R5-R5 WIP 8013e7d9e51c28cfde041977744e87c5d6b19dba + 三份文档本地修改（原样随本修订提交）
Package Frozen Base : 4189b9552d26b3cc5273e0ac09e46e5a3759121d（不变）
Risk Class          : C（不变）
状态                : DESIGN-R6 CANDIDATE — G0 INDEPENDENT DESIGN REVIEW REQUIRED
Design Accepted Head: NOT ESTABLISHED（G0 PASS 后由本文件所在提交确立）
```

本修订**不**减少原合同的任何生产功能，**不**降低任何对外安全边界；它改变的是**证明对象与证明方式**：原合同要求在 S1 之前，用设计原型和字节码级推理证明若干性质，然后在 S1 再对真实实现重做一遍。R5 系列 11 轮证明该路径不收敛（`ERROR_LEDGER.md` EL-001）。本修订规定：**这些性质在真实实现上用可执行门禁验证**，设计期只冻结行为与门禁的定义。

---

## 1. 原合同中不变的部分（继续有效，逐字为准）

| 原合同章节 | 内容 | 状态 |
|---|---|---|
| §1、§3 | 用户能力、范围、非目标（含“不执行任何文件整理”） | 不变 |
| §5.1–§5.3 | CLOSED 边界复用、零 production diff 范围、包位置 `src/fc2_amane_batch/` | 不变 |
| §5.4 HG-1 | 两个历史范围门的最小重绑（恰好两个文件、≤ 60 行、四组常量 AST 不变、P6 新范围门承接） | 不变；S1 第 0 步执行 |
| §6 | 纵向链路、模块地图、import 白名单 / 禁止名单 | 不变 |
| §7 | 宿主表面表 H1、核查表 H2、差异白名单 DIFF-P6-01..05、宿主前置条件 H6-1..H6-6 | 不变 |
| §8.1–§8.5 | 提交体、`AmaneHostConfig`、`AmaneHostCredential`、传输安全（无 cookie / 无重定向 / 无环境代理 / TLS / 回环才可 http）、保护面 P1–P3 与禁入内容 F、构造规则 C1–C8、响应上限与 JSON 结构预扫描、严格 reader | 不变（C9 见本文件 §3.2） |
| §9 | 生命周期、`SubmissionState`、单次 POST 永不重试、观察、终态、`gate:done_result_precheck`、路径模板、门面调用顺序 | 不变 |
| §10.1、§10.2、§10.4 | 取消所有权（精确 id）、内联清理生命周期（每请求总墙钟 deadline、调用方取消优先、无 shield / create_task）、不确定性暴露 | 不变 |
| §10.3 | 枚举 `HostFailureKind` / `SubmissionState` / `CleanupTrigger` / `CancelOutcome`（10 成员）/ `AggregateTerminal` / `TimestampRelation` 及 `HostAttemptRecord` 字段 | **成员与字段不变**；合法性谓词见本文件 §3.4 |
| §10.6 | 方案 A：公共构造面无 `transport=` / `_clock` / `_sleep` | 不变 |
| §11、§12 | Host → Core 桥、`gate:map_host_result`（唯一规范，逐字实现）、来源证明（raw-only）、字段映射、失败映射表 | 不变 |
| §13–§19 | 重试所有权与 `retry_failed`、跨轮冲突、并发合同（\|A\| ≤ M 等）、PARTIAL、无持久化、无 progress、图片 / NFO 所有权、Phase 7 边界与“不执行”安全不变量 | 不变 |
| §20.1–§20.4、§21 | `__all__`、错误层次、client / engine / 门面 / 结果模型、语义与运维分离 | 不变 |
| §20.5 | 审计快照字段、累计状态 Z / 窗口 W / 在途明细三个统计域、非致命不变量 ①–⑧ | **不变**；“致命记账完整性”见本文件 §3.3 |
| §22.1–§22.4、§22.6 | 宿主坐标（SC-03 / SC-04 必需）、宿主准备、route ownership 机械证明与值级反事实、确定性上游 fixture、旁观任务 | 不变 |
| §22.5 | 故障注入代理与故障覆盖矩阵的**行为期望** | 不变；其中原型专属检查编号（Gate C / D 名称、F3 33 项、窗口探针）由本文件 §4 的门禁取代 |
| §23.2 | 证据状态词汇 PASS / FAIL / NOT_RUN / UNVERIFIED / BLOCKED（后三者不计 PASS） | 不变 |
| §25–§28 | live smoke、不变量、已知局限、升级门 | 不变（L6-31 见本文件 §3.5） |
| OPTION A（GOV-P6C1-RL-01） | 致命后 client / engine / facade 作废；所有者经既有 `aclose()` / `async with` 关闭并释放；正式释放边界是“所有者释放引用、循环仍运行、GC 后” | 不变 |

## 2. 被本修订取代的部分

| 被取代内容 | 取代为 |
|---|---|
| §10.5 中以**设计原型**为对象的全部证明义务：规范入口模板的 AST 逐字相等 + `[M]` / `[A]` / `[B]` / `[R]` 四门、G15（14/15）、H12 / H26、`+2482` 单点证明、九解释器窗口探针、X-NARROW 依赖矩阵、`reach.py` / `frame_safety.py` 等原型工具的 Authority | 本文件 §3.1、§3.2 与 §4 的 V-FATAL、V-SURFACE、V-STATIC（对**真实实现**执行） |
| §10.3.1 的 63 行可产生记录表及 `record_is_legal` 原型代码块的逐字要求；独立参考模拟器 | 本文件 §3.4 的组合合法性规则（在真实实现中编码并测试） |
| §20.5“致命记账完整性”（提交区无检查点、GT-1..GT-5 类型证明、按目标身份定向注入、MR4 轮次感知） | 本文件 §3.3（致命后作废） |
| §22.5 中“迟到 202 / 送达与验证之间”的验证器 `oracle_r1..r3` / `counterfactuals_r*` / `gateD_r*` 的 Authority | 本文件 §4 V-LEDGER：真实实现 + 回环代理账本 + 独立编写的测试 reader |
| §23 / §24 的 E6-* / M6-* 证据与变异目录（约 100 项）对原型的要求 | 本文件 §4 的 V-* 门禁表；每个门禁必须有红孪生（变异使其变红）；原 M6 编号只作历史索引 |
| 解释器矩阵（3.11.0 / 3.11.1 / 3.11.2 / 3.11.3 / 3.11.9 / 3.12.10 / 3.13.9 / 3.14.7 …） | 本文件 §3.6：正式支持运行时 CPython 3.14.x / Windows x64；其它 `UNVERIFIED` |

原合同中上述内容的文字保留在仓库中作为**历史记录**，不删除；凡与本修订冲突之处以本修订为准。

---

## 3. 修订条款

### 3.1 致命 `BaseException`（F3 行为保留，证明对象改为真实实现）

**行为（不变）**：`KeyboardInterrupt` / `SystemExit` / `GeneratorExit` 到达本包任一边界帧（公共 client 方法、`_call`、`aggregate`、门面公共方法、凭据 / 配置构造）时：

1. 同一异常对象原样传播（不替换、不包装、不吞）；`args` / `__dict__` / `__notes__` / 类型不变。
2. 边界帧的致命处理体先用纯赋值把本帧持有的响应数据局部重绑为 `None`，再把该异常的 `__traceback__` / `__cause__` / `__context__` 置 `None`，然后裸 `raise`。
3. 生产代码不访问任何帧（无 `gc` / `inspect` / `sys._getframe` / `frame.clear` / `f_locals` 等），零额外 I/O，不新建 task。
4. 致命之后 client / engine / facade 作废（OPTION A，§3.3）。

**安全断言（不变）**：到达调用方的致命异常，从其 `__traceback__` / `__cause__` / `__context__` / `args` / `__dict__` 出发、**不进入**所有者对象（credential / config / client / engine / facade 及其内部 `httpx.AsyncClient` / `httpx.Auth`，原合同 §8.3.1 第 3 点）时，不可达：token canary 字符串 / 字节、任何带 `Authorization` 头的 `httpx.Request` / `httpcore.Request` / `Response`、响应体字节。

**证明方式（修订）**：V-FATAL 门禁（§4）在真实实现上对**每一个实际执行到的检查点指令**做 k = 1 穷举注入（R5-R5-03 要求的原始 Authority：“每一个检查点指令（穷举）”，此处恢复且不降低）：

* **检查点模型（CPython 3.14，冻结）**：`RESUME`（`oparg & 3 < 2`）与 `JUMP_BACKWARD` 指令处；以及每条 `CALL` / `CALL_KW` / `CALL_FUNCTION_EX` 系列指令**返回之后**的下一条指令处（3.14 的周期检查位于调用之后）。门禁从真实代码对象的 `dis` 结果计算该集合，不手写偏移。
* **注入范围**：`src/fc2_amane_batch/**` 中全部代码对象；场景至少：S1 成功、S2 观察失败 → 内联清理、S3 提交失败、S4 调用方取消 → 清理、S5 DONE → metadata 读取、S6 门面 preflight + preview、S7 凭据 / 配置构造。每个场景先跑一遍记录执行到的（代码对象、偏移、出现序号=1）集合，再对集合中每个点各跑一次注入运行。
* **每次注入运行的断言**：① 调用方收到的就是注入的实例（`is`）；② 上述安全断言（独立审计器：沿 `gc.get_referents` 遍历异常图，跳过所有者对象，检测任意 `Authorization` 头而非仅 canary）；③ 注入之后 P6 发出的 HTTP 请求数 = 0（回环宿主计数）；④ 无遗留 P6 task / deadline 定时器；⑤ OPTION A 释放边界上（所有者 `aclose()` 并释放引用、循环仍运行、GC 后）无带凭据的 Request、无连接、无新增线程。
* **覆盖口径**：报告计划点 / 执行到并注入的点 / 未执行到的点；未执行到的点 = `NOT_VERIFIED`（逐点列出），不计 PASS；`_expire` 等循环回调中的注入单列为 `LOOP-CALLBACK`（不适用断言 ①，其余照常）。
* **披露运行（不作 PASS 依据）**：“任一字节码”模型（每条指令前注入）；落在致命处理体内部的违例按原合同 B2 归 `OUT_OF_THREAT_MODEL — ADVERSARIAL_IN_PROCESS_ACCESS` 单独计数。
* **红孪生**：去掉任一边界的 traceback 脱离、或 `_call` 不重绑 `body` 的变体，必须使 V-FATAL 变红。

`+2482` 类单点（显式 `response.aclose()` 抛普通异常后又遇致命异常）：在真实实现中，凡 V-FATAL 未执行到的路径一律 `NOT_VERIFIED` 并逐点列出；实现应尽量使这类路径在结构上可由回环宿主触发（例如连接被重置时关闭失败）。不再要求设计期的字节码状态机证明。

### 3.2 入口完整性 `[M]` / M5（修订：有限 TCB + 对本包源码的封闭静态策略 + 真实模块的运行时枚举）

**目标（不变）**：不存在绕过致命处理体与凭据规则的“隐藏入口”；冻结表 E 的 34 个公共入口是全部入口。

**威胁边界（显式声明，修订）**：可信计算基 TCB = CPython 3.14.x 解释器与标准库 + 固定版本的 `httpx 0.27.2` / `httpcore 1.0.9` / `anyio` / `h11 0.16.0` / `sniffio 1.3.1` / `certifi` / `idna` + 本仓库 `fc2_metadata_core` / `fc2_organizer`（CLOSED，已审）。TCB 中的代码**不被视为会主动改写本包对象的对手**——这与原合同已裁决的 B1（`OUT_OF_THREAT_MODEL — ADVERSARIAL_IN_PROCESS_ACCESS`）一致。R5-R5 的 NZ1–NZ4 反例（被测包源码自己改写外来基类 / 外来函数属性 / 子模块 / builtins）属于**本包源码**的构造，由下面的静态策略在源码层面拒绝，而不需要运行时完整对象图。

**验证（V-SURFACE + V-STATIC，对真实实现）**：

1. **V-STATIC（封闭白名单，失败即关闭）**：对 `src/fc2_amane_batch/**/*.py` 做 AST 检查，拒绝：任何对非 `self`、非本函数内新建对象、非致命处理体中异常变量三个槽位的属性赋值 / 删除；对模块级名字或导入名的下标赋值；`setattr` / `delattr` / `globals` / `vars` / `locals` / `exec` / `eval` / `compile` / `__import__` / `importlib` / `builtins` / `sys.modules` / `types.ModuleType` / `type(...)` 三参数形式 / 元类关键字；模块级 `__getattr__` / `__dir__` 等动态 dunder（白名单：`__all__`、`__doc__`）；函数属性赋值；`global` / `nonlocal`；原合同 C1–C8 的全部规则；import 白名单（原合同 §6.4）；宿主路径只来自固定模板（原合同 §9.4）。
2. **V-SURFACE（运行时枚举）**：导入真实包后，用 `dir()` + 各类 MRO 的 `__dict__` + `inspect.getattr_static` 枚举全部公开 callable / 方法 / 属性访问器 / 嵌套类；集合必须等于冻结表 E（34 项）加上已声明的非入口公共对象（枚举类、常量、冻结 dataclass 的生成方法逐项列出）；差异即 FAIL（`AUTHORITY CONFLICT`）。
3. **每个入口都被 V-FATAL 覆盖**：表 E 的 34 个入口在 V-FATAL 的场景集合中至少被调用一次，否则该入口为 `NOT_VERIFIED`。
4. **红孪生**：把 Reviewer C 的 N / NX / NY / NZ 反例**形态**（嵌套类、`partialmethod`、模块级 `__getattr__`、命名空间容器、外来基类成员写入、外来函数属性、子模块属性、builtins 写入）逐一植入真实包的副本，V-STATIC 或 V-SURFACE 必须变红且非崩溃。

**M5 的地位**：原 M5 的“完整对象图”保证被替换为上述“有限 TCB + 静态 + 运行时枚举 + 动态覆盖”保证。**这是一次显式的 Authority 修订**（不是“原 M5 已满足”的声明），须经 G0 独立确认；Owner 可另行安排 Reviewer C 复核（见交付包的 Owner 事项清单）。

### 3.3 致命之后的对象作废（取代“致命记账完整性”）

* 任一边界观察到致命 `BaseException` 后，engine 置 `poisoned`（纯赋值，致命处理体内；若致命恰落在该赋值之前，仍由 OPTION A 的所有者责任保证不再复用）。之后 `aggregate` 与门面业务方法调用 → `AmaneBatchContractError`（固定文本，零网络）；`aclose()` 与 `audit_snapshot()` 仍可调用。
* 致命之后的 `audit_snapshot()` 带 `fatal_observed: bool`（新增审计字段，运维用；**不进入** `__all__` 的新符号，不改变语义输出）；此时快照只承诺“不抛异常、不含 F 内容”，**不**承诺原合同 §20.5 不变量 ①–⑧（在途记录可能停留在 BEGUN / ATTEMPTED）。非致命路径上 ①–⑧ 照常成立并测试。
* 理由：OPTION A 已裁决致命后对象必须作废、不得重用；为一个必然被丢弃的对象证明字节码级记账一致性，不增加任何生产安全或功能（EL-001 根因 2）。凭据与 HTTP 相关的致命安全断言全部保留在 §3.1。

### 3.4 `HostAttemptRecord` 合法性（取代 63 行表的逐字要求）

`HostAttemptRecord.__post_init__` 拒绝（`AmaneBatchContractError`，固定文本）以下任一情况；规则在实现中以纯谓词编码，对任意输入返回 `bool` 不抛异常：

1. 字段类型非精确类型（`type(x) is int / str / bool / float`，枚举成员按身份属于声明成员；`int` 排除 `bool`）；`seq ≥ 1`、`completion_seq ≥ 1`、计数非负。
2. `submission is SUBMISSION_ATTEMPTED`（终态不得停在瞬态）。
3. `host_task_id is not None ⇔ submission is CREATION_CONFIRMED`。
4. `cleanup_trigger is NONE ⇔ cancel is NOT_APPLICABLE`。
5. `submission is SUBMISSION_NOT_ATTEMPTED ⇒ cancel ∈ {NOT_APPLICABLE, NOTHING_TO_CANCEL}` 且 `cancel_post_attempted is False`。
6. `submission is CREATION_UNKNOWN ∧ cleanup_trigger is not NONE ⇒ cancel is UNCERTAIN_SUBMISSION_UNRESOLVED` 且无取消 POST。
7. `terminal is SUCCESS ⇒ outcome is None ∧ cleanup_trigger is NONE ∧ submission is CREATION_CONFIRMED ∧ terminal_status == "done" ∧ metadata_id is not None`。
8. `terminal is FAILED ⇒ outcome is not None`；`terminal ∈ {RAISED, CANCELLED} ⇒ cleanup_trigger ∈ {CALLER_CANCEL, INTERNAL_ERROR, FATAL_BASEEXCEPTION}`。
9. `cancel_request_confirmed ⇒ cancel_post_attempted`；`nonterminal_observed ⇒ cancel_request_confirmed`；`cancel ∈ {TERMINAL_FAILED_OBSERVED, TERMINAL_DONE_OBSERVED, UNCERTAIN_NOT_TERMINAL, UNCERTAIN_OBSERVATION_FAILED} ⇒ cancel_request_confirmed`；`cancel is UNCERTAIN_NO_RESPONSE ⇒ cancel_post_attempted ∧ ¬cancel_request_confirmed`。
10. 事件序：`begin_event < end_event`；`task_known_event`、`cancel_event` 若非 `None` 则位于二者之间，且 `task_known_event < cancel_event`。

V-RECORD 门禁对每条规则各有违例输入（红）与真实实现产生的全部记录（绿）。

### 3.5 GOV-R5R3-CRED（凭据构造入口窗口）

* **事实**：`AmaneHostCredential.__init__(self, token)` 的入口检查点（处理体建立之前）若被致命异常命中，traceback 中的构造帧局部持有调用方**刚刚传入**的 token。Python 无法在函数体执行之前重绑形参。
* **裁决提议**：`ACCEPTED-LIMITATION (L6-31)`——该对象是调用方自己持有并传入的 token；暴露窗口只存在于构造调用的入口检查点；V-FATAL 对该入口单独计数为 `G1-KNOWN-EXPOSURE`（不计入 PASS 分母，也不隐藏）。产品层缓解：凭据只在应用启动读取配置时构造一次，不在批量运行期间构造；应用不记录带局部变量的 traceback（无 `faulthandler` / 局部变量日志）。
* Reviewer C 原意见为 `ACCEPT NARROW LIMITATION — CONDITIONAL`（条件 M5）；本修订以 §3.2 的新 M5 作为条件的满足方式，须 G0 独立确认。

### 3.6 正式支持运行时

V1.0 组织器应用与 Amane 宿主均运行在 **CPython 3.14.x / Windows x64**（Amane v0.15.0 / v0.18.0 要求 `>= 3.14`）。全部 V-* 门禁在交付包固定的 3.14 解释器上执行；其它解释器在兼容矩阵中标 `UNVERIFIED`。`pyproject.toml` 的 `requires-python` 不修改（历史 Core 声明），兼容矩阵如实标注。

### 3.7 R5-R5 其余条目

* **R5-R5-02（清理循环第 4 轮后的账本写入 / MR4）**：真实实现中账本只经单一私有方法写入；V-LEDGER 覆盖 ≥ 5 轮清理轮询的场景并断言非致命不变量；致命路径按 §3.3。
* **R5-R5-04（文档状态文字与审查状态不一致）**：Master Plan / Construction Plan / 原合同的状态块改为引用本修订与 G0 结果；实时状态只写在 HANDOFF。
* **R5-R5-05（S2N / S2C 取消预算 0.12 s 超出合同范围）**：真实实现的全部测试只使用合同范围内的 `cancel_budget_seconds ∈ [0.5, 60]`；构造函数拒绝范围外值（V-CONFIG 测试）。
* **HG-1**：按原合同 §5.4 逐字执行，S1 第 0 步。

---

## 4. 真实实现门禁（V-*；取代原型证据目录；全部在 CPython 3.14.x 上执行）

| 门禁 | 内容 | 红孪生（必须变红） |
|---|---|---|
| V-CONFIG | 原合同 §8.2 / §8.3 全部校验；凭据 redaction / 不可序列化 / 身份相等；范围内外边界值 | 接受非回环 http；凭据 repr 泄漏 |
| V-WIRE | JSON 预扫描三个上限“= 上限过、+1 拒绝”、与独立递归计数器对账；严格 reader 字段分类；路径模板 | 去掉深度检查；`obj.get(k) is None` 合并缺失与 null |
| V-MAP | `gate:map_host_result` 逐字实现；原合同 42 个有序优先级用例 + 20000 次 fuzz 无异常；URL 卫生计数 | 去掉严格键集合；去掉 URL 过滤 |
| V-HTTP | 回环故障宿主（只导入标准库）覆盖原合同 §22.5 矩阵全部行为期望：状态码、超时、slowloris 总 deadline、截断 / RST、拒绝连接、超大、非 JSON、结构超限、无 cookie 回传、3xx 不跟随、请求头集合、单次 POST | 关闭总 deadline；跟随重定向 |
| V-CANCEL | 调用方取消落在 提交前 / POST 在途 / 观察中 / 清理中 / metadata 读取中；×1 / ×2 / ×4 次取消；精确 id 取消体；取消响应不回显 id；取消请求自身故障；旁观任务不受影响；出口为新 `CancelledError`；`CancelOutcome` 与 §3.4 一致 | 取消体带 `status`；吞掉调用方取消 |
| V-LEDGER | 回环代理独立账本：单次 POST、`CREATION_*` 不等式、迟到 202 后零请求、Task / Metadata 命名空间隔离、`|A| ≤ M`、`|K| ≤ |A|`；非致命审计不变量 ①–⑧（含在途五场景、溢出）；≥ 5 轮清理 | 重试 POST；用 W 求和代替 Z |
| V-RECORD | §3.4 十条规则 | 删去任一规则 |
| V-CANARY | 原合同 §8.3.1 第 5 点强制失败矩阵：每条路径检查 `__cause__` / `__context__` / `args` / `__notes__` / 本包帧 `f_locals` / `str` / `repr` / traceback 文本 / 审计 / 汇总 / preview 中无 F | ①–⑩ 红绿孪生（原合同列表） |
| V-FATAL | §3.1 | 去掉 traceback 脱离；不重绑 body |
| V-RELEASE | OPTION A 三态资源门（关闭前 / 关闭后仍持有 / 释放后），含隐藏 Request 红控制 | 隐藏 Request |
| V-STATIC / V-SURFACE | §3.2 | N / NX / NY / NZ 形态植入 |
| V-SCOPE | HG-1 + P6 范围门 + 零 production diff（原合同 §5.2）+ “不执行”安全不变量（§19） | 调用 `execute` |
| V-HOST | 真实 Amane v0.15.0（SC-03）与 v0.18.0（SC-04）源码宿主：≥ 10 个 FC2 纵向 preview、DEGRADED / TOTAL_FAILURE、失败子集重试、HOLD 下取消与旁观任务、route ownership 三项证明与值级反事实（原合同 §22.3 ①–⑦，无法构造者 `NOT_RUN`）、`|A| ≤ M` | 卸载插件 / 清空 route ⇒ 全部 METADATA 失败 |
| V-REGRESSION | 全量既有测试（EL-003..EL-005 修复后）无退化 | — |

每个门禁的结果使用原合同 §23.2 的词汇；缺口、崩溃、未运行不计 PASS。

---

## 5. 修订合规性证明（Owner 合同 §A3 的四项条件）

1. **实际生产功能不减少**：§1 表列出的功能条款全部不变；本修订只新增 `fatal_observed` 审计字段与致命后作废行为（OPTION A 已要求不得复用）。
2. **安全边界不降低**：凭据保护面 P1–P3、禁入内容 F、构造规则 C1–C8、传输安全、单次 POST、精确取消、不确定性暴露、raw-only 来源证明全部不变；致命异常的安全断言不变，k = 1 穷举覆盖要求按原始 Authority 恢复，并由设计原型移到真实实现（更强：证明的就是将要发布的代码）。唯一的保证形式变化是 M5（§3.2），已显式标为 Authority 修订并声明 TCB。
3. **原有有效反例得到处理**：见附录 A。
4. **变更经过必要的独立确认**：G0 独立设计复核（本文件 + 附录 A）；Owner 可另行安排 Reviewer C。

---

## 附录 A：未关闭历史问题的处置映射

| 编号 | 原问题 | R6 处置 |
|---|---|---|
| R5-R5-01 | `[M]` 对模块级动态入口 / 命名空间 / 容器 callable 漏检（NX1–NX4、NY1–NY3、NZ1–NZ4） | §3.2：V-STATIC 在源码层拒绝全部形态；V-SURFACE 对真实模块枚举；红孪生逐一植入 |
| R5-R5-02 | 清理循环多轮账本写入 / 所有权 / 循环不变量（MR4） | §3.7 + V-LEDGER（≥ 5 轮）；致命路径 §3.3 |
| R5-R5-03 | k = 1 被降为“计划点验证” | §3.1：恢复“每一个检查点指令（穷举）”，对真实实现执行；未执行点逐点 `NOT_VERIFIED` |
| R5-R5-04 | 文档状态文字与真实审核状态不一致 | §3.7；三份文档状态块改为引用本修订 |
| R5-R5-05 | 取消预算 0.12 s 超出合同范围 | §3.7；V-CONFIG |
| GOV-R5R3-CRED | 凭据构造入口窗口；M5 条件 | §3.5 + §3.2 |
| GOV-R5R3-EXC | 普通异常不强制 F3 | 已 RESOLVED，保持 |
| HG-1 | 历史范围门重绑 | 原合同 §5.4 逐字执行 |
| G15 / `+2482` / H12 / H26 | 原型字节码义务 | §3.1：真实实现 V-FATAL；未覆盖点 `NOT_VERIFIED` |
| RC-M5-01 | 完整双门机制未实现 | §3.2 取代（Authority 修订） |
| Gate E FAIL | 原型证据门 | 由 §4 的 V-* 取代 |
| Reviewer x x-01..x-07、R5-R1..R5-R4 已闭合项 | 已关闭 | 不重新打开；对应行为在 V-RECORD / V-LEDGER / V-WIRE 中有真实实现测试 |
| F-1 … F-62 其余设计期发现 | 已冻结的处理方式 | 不变（行为条款保留） |
