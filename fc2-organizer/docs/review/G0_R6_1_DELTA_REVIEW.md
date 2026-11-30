# G0 增量复核报告：P6-C1 Design-R6.1

G0 DELTA VERDICT: PASS WITH CONDITIONS

**复核范围**

- 仓库：`C:\Claude\Projects\UserProjects\ffcc\.claude\worktrees\v1-final`，HEAD `63efb31`。本复核只读，未修改、未提交。
- 主要对象：`fc2-organizer/docs/specifications/PHASE6_C1_DESIGN_R6_1_DELTA.md`（下称 R6.1，行号记为 `R6.1 L..`）。
- 同时复核：`ERROR_LEDGER.md`、恢复清单、三份 P6 文档首部的状态指针、归档的 G0 报告。
- `21a088a` 只就 G0-11 复核；`bccd559`（应用层）不在复核范围内。

**本轮实测**（CPython 3.14.10，脚本在 `C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g0\`）

- `delta_probe.py`：
  - 对 R6.1 §1 规范致命处理体的三种写法（同步 T1、异步 T1、`_call` 式重绑局部）做 `dis`，逐条检查处理体范围内的指令。
  - 测试两种注入方式能否让异常归属到 CALL 偏移：从 `sys.monitoring` 的 `C_RETURN` 回调抛出，以及从 `PY_RETURN` 回调抛出。
- `el_assert_check.py`：比较 EL-003..005 修改的五个测试文件在修改前后的 `ast.Assert` 数量与测试函数名集合。
- 枚举原合同中的 M6 编号（共 105 个，最大 M6-105）与 L6 编号（L6-01..L6-38），用来核对附录 C / D 是否齐全。

**结论**

- 原来的六个 P1 全部关闭，没有残留的 P0 / P1。
- 新发现 4 个 P2，都是文本层面的内部冲突或遗漏，修正很简单；建议作为条件，在 G1 之前（最晚在 S1 第一个实现提交之前）修正。
- 另有 4 个 P3，作为建议。
- 本复核不要求任何新的设计研究。

---

## 一、原发现逐项处置

| G0 | 处置 | 依据与说明 |
|---|---|---|
| G0-01 | **RESOLVED**（附条件 G0D-01） | R6.1 §1 恢复了 C9 的全部构造约束、T1/T2/叶子模板以及 [M]/[A]/[B]/[R]，并配了红孪生 V-C9。**零检查点处理体在 3.14 上可以实现**：三种写法的处理体范围（包括 `as _fe` 生成的清理块 `LOAD_CONST None / STORE_FAST / DELETE_FAST / RERAISE`，以及 `POP_EXCEPT` / `RERAISE` 路径）里都没有 `CALL*` / `RESUME` / `JUMP_BACKWARD` / `SEND` / `YIELD_VALUE`。问题是：编译器为匹配异常元组生成的 `LOAD_GLOBAL` 和 `BUILD_TUPLE` 不在 R6.1 L49 的白名单里，所以按字面执行 V-C9，规范处理体本身就会被判红（见 G0D-01）。 |
| G0-02 | **RESOLVED** | 出现序号覆盖首次、第二次、最后一次以及循环轮次（L67）；k = 2 做分层验证，处理体内部由结构排除（L71）；k = 3 抽样披露，并在附录 D 中把 L6-30 改写为显式声明（L72、L228）；有了收敛规则，只允许机检证明或 Owner 签署的 ACCEPTED-LIMITATION 两种处置，否则阻断 G1 和发布（L78–82）；注入工具完整性要求已恢复（L89–91）。另有澄清建议，见 G0D-07。 |
| G0-03 | **RESOLVED** | 投递位置改为 CALL 指令本身（L60）。注入机制经实测可行：从 `C_RETURN` 回调抛出时，异常归属到调用方的 CALL 偏移（`tb_lasti` 22 = CALL 22）；从 `PY_RETURN` 抛出时同样如此（`tb_lasti` 16 = CALL 16），而且被调函数内围绕 `return` 的 `except` 没有拦截它。两处注意事项见 G0D-05：`C_RETURN` 只能通过开启 CALL 事件获得；回调帧本身会出现在 traceback 中。挂起点上的 `throw()` 被显式排除，四条理由都成立，并补了替代场景 F-SUSP（L84–87），列入 §7。 |
| G0-04 | **RESOLVED** | R6 §3.4 已撤回，原谓词与 63 行表恢复为唯一规范，并要求在真实实现中逐字采用；V-RECORD 包括 7680 个基础组合的等价检查、12890 个破坏用例、规则消融、CX1–CX22，以及“真实产生的记录 ∈ 63 行”的可产生性对账（L93–97）。 |
| G0-05 | **PARTIAL**（残余为 P2：G0D-02、G0D-04） | V-STATIC 改成了真正的封闭规则：dunder 白名单、变异目标白名单、self 公开名禁写、类级限制、M6-50、账本单一写入。V-SURFACE 的范围已经写清，并加入了签名扫描。红孪生改为三种变体。TCB 依赖固定为 anyio 4.15.1，并加了 V-DEPS。残余问题：与 R6 §3.2 原规则的关系不明，用字面量字符串的 `getattr` 读取 dunder 可以绕过（G0D-04）；V-DEPS 的“拒绝启动”在现有规则下无法实现（G0D-02）。 |
| G0-06 | **RESOLVED** | T2 + [B] 强制执行；分类谓词逐字采用原 L1839，并限定到 `RESUME oparg=0` 这一个偏移；加入签名扫描；裁决链是 “G0 delta PASS ⇒ PENDING OWNER RATIFICATION（允许 S1）⇒ Owner 签署 ⇒ ACCEPTED-LIMITATION（G3 的前置条件）”；产品缓解写成 D-CRED-1..3 并附测试（L118–124）。对 3.14 的 T2 跳板，CALL 在受保护区内，RETURN_VALUE 不是检查点，这与“只有入口 RESUME 一个暴露点”一致。 |
| G0-07 | **RESOLVED** | 附录 B 覆盖 E6-01..E6-28（28/28）；附录 C 覆盖 M6-01..M6-105（105/105，逐号核对无遗漏）；附录 D 覆盖 L6-21..L6-38，并新增 L6-39。L6-01..L6-20 没有列出，按 §7 视为不变；抽查后未发现其中引用已被取代的机制。V-CANCEL 已并入 O1–O6、R1–R11、RC10 与三个红孪生（附录 B 的 E6-09）。 |
| G0-08 | **RESOLVED** | 致命路径不写终态记录；增加 `poisoned`；`fatal_observed=True` 时必须给出 §10.4 告警，并把在途的 ATTEMPTED / CONFIRMED 作为不确定项报告；快照字段的变更列入 §7；断言 ③ 按 `X-FFCC-Attempt` 归属（R6.1 §6、§2.4）。 |
| G0-09 | **RESOLVED** | §7 逐条列出了被改写的条款，附录 D 逐条处置了 L6。另外，R6.1 新引入了两处与原文的冲突，没有列入 §7，见 G0D-02、G0D-03。 |
| G0-10 | **RESOLVED**（附条件 G0D-02） | 运行时固定为 3.14.10；运行时理由已更正为“组织器进程使用随附解释器”；增加了版本守卫；补丁升级后必须重跑门禁；新增 L6-39。版本守卫要用 `sys`，但 `sys` 不在 §6.4 的 import 白名单里（G0D-02）。 |
| G0-11 | **RESOLVED** | 已核实 `21a088a`：五个文件的增删行数分别为 44 / 22 / 8 / 4 / 25，都没有超过 §9 的上限；`ast.Assert` 数量为 9→9、60→60、15→15、26→26、15→18，没有减少；测试函数名集合不变；`src/` 没有 diff。修复本身是收紧而不是放宽：EL-005 改为“可解码时断言文本恰好等于标准库的解码结果”。P6 范围门的 allow-list 已相应修订。 |
| G0-12 | **RESOLVED** | 原合同、Master Plan、Construction Plan 首部都加了指针块，指向 R6、R6.1 和 G0 记录。 |
| G0-13 | **RESOLVED** | EL-003 和恢复清单都已改为“9 FAIL + 1 收集错误”。 |
| G0-14 | **RESOLVED** | EL-001 的三处措辞已更正并补上标注；EL-006 补列了 3.13.0。 |
| G0-15 | **RESOLVED** | 断言改为 `args` / `__dict__` / `__notes__` / 类型逐项不变；审计令牌使用“相等但身份不同”的探针（§2.4）；新增账本单一写入的静态门（§4 第 7 条）。 |

EL-010 如实记录了 R6 的设计错误，事实与推断分开标注，内容准确，没有发现过度陈述。

## 二、新发现

| ID | 严重度 | 位置 | 缺陷 | 必须的修复 |
|---|---|---|---|---|
| G0D-01 | P2 | R6.1 L49 | 规范致命处理体的指令白名单不完整。在 3.14.10 上，`except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:` 会编译出 `LOAD_GLOBAL` ×3 和 `BUILD_TUPLE`，同步、异步和 `_call` 三种写法都实测确认。这两条指令都不是检查点，但都不在白名单中，所以按字面执行的 V-C9 会把规范模板本身判红，实施者只能临场放宽规则。 | 白名单加入 `LOAD_GLOBAL` 和 `BUILD_TUPLE`，并用 AST 限定 `LOAD_GLOBAL` 只能加载这三个内建异常名；在 V-C9 中加一个绿孪生（规范模板必须为绿）。 |
| G0D-02 | P2 | R6.1 §8 L151、§4 L116；原合同 §6.4（L538–544） | R6.1 引入了两处内部冲突：(a) 版本守卫要用 `sys.version_info`，但 §6.4 的 import 白名单里没有 `sys`，§7 也没有列出这一改写；(b) V-DEPS 要求“安装版本不在矩阵内时 P6 门面拒绝启动”，而读取已安装版本要么用 `importlib.metadata`（被 §4 第 5 条禁止），要么读 `httpx.__version__`（被 §4 第 1 条禁止）。按现行规则，这项要求无法在 P6 包内实现。 | 二选一：在 §6.4 中加入 `sys`，并用 AST 限定只能访问 `sys.version_info`；或者把版本守卫与依赖矩阵的启动检查放到应用层 `fc2_organizer_app`，P6 只保留 V-DEPS 测试。无论选哪种，都要列入 §7。 |
| G0D-03 | P2 | R6.1 §4 第 6 条 L108；原合同 §10.3.2 L1340 | 新规则“包内不得有模块级可变对象”与原合同 §10.3.2 冲突。§10.3.2 未被改写，仍要求 “`engine_index` 由模块级 `itertools.count` 分配、进程内唯一”；而 `itertools` 本来也不在 §6.4 白名单中（这是原合同遗留的不一致）。 | 二选一：显式给出唯一例外（模块级私有 `itertools.count()`，并把 `itertools` 加入 §6.4）；或者改写 §10.3.2 的分配方式。无论选哪种，都要列入 §7。 |
| G0D-04 | P2 | R6.1 §4 L101–110；R6 §3.2 L88 | V-STATIC 有两处残余问题。(a) 没有说明 R6.1 §4 是**取代**还是**叠加** R6 §3.2 的规则表（`global` / `nonlocal`、函数属性赋值、元类、模块级动态 dunder）。如果是取代，`global X; X = f` 可以在 V-SURFACE 快照之后动态生成模块级入口，第 2 条只管属性和下标存储，第 6 条只管模块级语句，都拦不住。(b) 第 5 条允许 `getattr` 使用字面量字符串，第 1 条的措辞只管属性访问，因此 `getattr(type, "__setattr__")(httpx.Auth, "x", f)` 和 `getattr(mod, "__dict__")` 是否被拦截存在歧义。 | 写明 R6 §3.2 的禁用项继续有效，与 §4 叠加；规定 `getattr` / `hasattr` / `setattr` / `delattr` 的字面量字符串参数按属性访问处理，适用第 1 条；红孪生加入 `global` 形态和 `getattr("__dict__")` 形态。 |
| G0D-05 | P3（S1 实施条件） | R6.1 §2.1 L61、§2.4 ② | 注入工具有两处实施细节需要补充。(a) `C_RETURN` 不能单独开启，必须开启 CALL 事件，否则抛 `ValueError: cannot set C_RETURN or C_RAISE events independently`（已实测）。(b) 监控回调帧本身会出现在 traceback 的最内层（实测为 `c_return` / `py_return` 帧）；它的局部变量 `callable_` / `arg0` 可能就是被调的绑定方法（其 `__self__`）或第一个实参，例如 Request 或 token。在没有边界处理体切断 traceback 的路径上（入口检查点、LOOP-CALLBACK），这会造成审计假红。另外，Python 被调函数在真实运行中没有返回后的检查（`CALL_PY_EXACT_ARGS` 的投递为 0），所以 `PY_RETURN` 注入只是超集测试。 | 回调在 `raise` 之前先 `del` 自己的参数；审计器除了跳过注入伪迹帧，也要精确跳过回调帧；在报告中把 Python 被调的 CALL 点标为“超集点”。 |
| G0D-06 | P3 | R6.1 §1、§2.3 L71、§2.6 | “处理体内的 k ≥ 2 由结构排除”需要限定。处理体里的 `STORE_FAST`（重绑 `body` / `obj`）以及 `__traceback__ = None`（释放帧）可能触发对象终结，运行带检查点的 Python `__del__` 代码；这时到达的第二个信号会变成 unraisable：被吞掉，并连同 `object` 交给 `sys.unraisablehook`。这不会造成泄漏传播，但措辞应当如实。 | 在 §2.3 写明这一限定；D-CRED-2 要求应用不安装会记录 `object` 的自定义 `sys.unraisablehook`；F-SUSP 增加一条断言：关闭挂起的 P6 协程时不会抛 `RuntimeError`（coroutine ignored GeneratorExit）。 |
| G0D-07 | P3 | R6.1 §2.2 L67、§2.5 L80 | 有两处收敛规则需要澄清。(a) 某个点在场景中只执行一次时，“第二次出现”根本不存在，应记为 N/A，而不是 `NOT_VERIFIED`。(b) 静态分母里没有执行到的防御分支可能很多，可以允许按分支或按基本块整体处置，而不是逐指令签署，这样负担是有界的。 | 在 §2.2 / §2.5 各补一句。 |
| G0D-08 | P3 | R6 文件首部；ERROR_LEDGER EL-006；R6.1 L112、L116；恢复清单 L41 | 文档卫生问题：(a) R6 文件本身没有标注 “§3.4 已撤回，以 R6.1 为准”；(b) EL-006 的处置仍写 “3.14.x / 理由为 Amane 运行在 3.14”，没有同步 R6.1 §8（固定 3.14.10，理由是组织器进程使用随附解释器）；(c) 签名扫描中“语义为凭据”这一条无法机检，应改为固定名单加注解规则；(d) 开发环境是 anyio 4.16.0（清单 L41），而固定矩阵是 4.15.1，在 V-DEPS 生效之前必须重建环境。 | 逐项修正。 |

## 三、对协调者关注点的直接回答

- **§1 零检查点处理体能否实现**：可以。实测三种写法的处理体范围内（含 `as _fe` 的 `STORE_FAST None` / `DELETE_FAST` / `RERAISE` 清理块，以及 `POP_EXCEPT` 路径）都没有检查点指令。唯一的问题是白名单漏了 `LOAD_GLOBAL` / `BUILD_TUPLE`（G0D-01）。终结器带来的限定见 G0D-06。
- **§2.1 C_RETURN / PY_RETURN 注入加 `tb_lasti` 自检是否可行**：可行。实测两种方式的 `tb_lasti` 都等于目标 CALL 的偏移。实施细节见 G0D-05。
- **§2.5 收敛规则**：满足要求。逐点处置只有两种形式，残余点阻断 G1 和发布，开发者不能自行豁免。澄清建议见 G0D-07。
- **§2.6 排除挂起点上的 throw**：理由成立。真实信号不会在挂起的协程里投递；`asyncio.run` 会把 SIGINT 转成取消；`close()` 会吞掉 GeneratorExit；任意 `throw` 属于 B1。替代场景 F-SUSP 可以接受，补充断言见 G0D-06。
- **§3 原谓词恢复**：已完成。
- **§4 封闭规则是否还有绕过**：有两个残余问题（G0D-04，P2）。其余已知形态，包括别名、`__dict__`、`object.__setattr__`、方法调用式变异、类级 dunder、self 公开属性，都被新规则覆盖。§6.4 的 import 白名单很窄（没有 functools / atexit / operator / weakref / copyreg / sys），这进一步收窄了未列名变异方法的风险面，所以复核者认为剩余风险与 A3 的要求相称。
- **§5 CRED 机制**：满足要求，见 G0-06。
- **附录 B / C / D 是否完整**：E6 为 28/28，M6 为 105/105，L6-21..38 加新增的 L6-39 都已处置。L6-01..20 没有列出，抽查后没有冲突。

## 四、条件（PASS WITH CONDITIONS）

1. **G1 之前必须修正 G0D-01..G0D-04**。它们都是文本修正：可以出一份很短的 R6.2 说明，也可以在 S1 第一个提交附带的设计勘误里处理。修正后不需要再做 G0 复核，由 G1 核对即可。
2. G0D-05..G0D-08 是建议项，在 S1 / 工作包 D 实施时落实。
3. GOV-R5R3-CRED 按 R6.1 §5 第 4 条进入 `ACCEPTED-LIMITATION — PENDING OWNER RATIFICATION`；在 Owner 于 `docs/review/V1_OWNER_DECISIONS.md` 签署之前，不得发布（G3）。

## 五、本复核无法验证（UNVERIFIED）

- 附录 C 中标为“保留”的每一项 M6 在真实实现上的可行性。本复核只核对了编号是否完整，并抽查了 M6-30 / M6-40。
- D-CRED-1..3 与应用层是否一致（应用层不在本次范围）。
- V-FATAL 在真实实现上的分母规模，以及需要处置的未执行点数量。
