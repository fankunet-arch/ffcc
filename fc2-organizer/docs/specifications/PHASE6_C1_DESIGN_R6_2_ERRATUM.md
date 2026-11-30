# P6-C1 Design-R6.2 勘误：G0 delta 复核条件 G0D-01..G0D-04（及 G0D-05..G0D-08 的实施要求）

```text
依据     : docs/review/G0_R6_1_DELTA_REVIEW.md —— G0 DELTA VERDICT: PASS WITH CONDITIONS（R6.1 @ 63efb31）
条件     : G0D-01..04 在 G1 之前修正，由 G1 核对，无需再做 G0；G0D-05..08 在 S1 / 工作包 D 落实
优先级   : 原合同 < R6 < R6.1 < 本勘误
```

## 1. G0D-01：规范致命处理体的指令白名单

R6.1 §1 第 2 条的指令白名单**增加** `LOAD_GLOBAL` 与 `BUILD_TUPLE`（`except (KeyboardInterrupt, SystemExit, GeneratorExit)` 必然编译出这两条）。约束：V-C9 用 AST 确认处理体所在 `except` 子句的类型元组**恰为**这三个内建名（无遮蔽：包内不得在任何作用域绑定这三个名字），`LOAD_GLOBAL` 只允许出现在该匹配序列中。新增绿色孪生：规范模板（同步 T2、异步 T1、带 `body` / `obj` 重绑的 `_call` 形态）必须通过 V-C9。

## 2. G0D-02：运行时守卫与依赖检查的归属

* 原合同 §6.4 的 import 白名单**增加** `sys`，但包内对 `sys` 的唯一允许访问是 `sys.version_info`（V-STATIC 机检；其它属性一律 FAIL）。R6.1 §8 的运行时版本守卫据此在 `AmaneHostClient` 的 `_impl` 中实现。
* 依赖版本检查（R6.1 §4 的 V-DEPS 运行时拒绝）**移到应用层** `fc2_organizer_app`（可使用 `importlib.metadata`）：应用启动时核对 httpx / httpcore / anyio / h11 / sniffio / certifi / idna 的安装版本与发布矩阵一致，不一致则拒绝启动并提示；`fc2_amane_batch` 包内不读取依赖版本。V-DEPS 的 AST 依赖扫描仍在测试 / 发布流程中执行。
* 以上两处改写列入 R6.1 §7。

## 3. G0D-03：`engine_index` 分配

保留原合同 §10.3.2 的做法（模块级 `itertools.count(1)` 分配 `engine_index`），作为 R6.1 §4 第 6 条“无模块级可变对象”的**唯一显式例外**：名字固定为 `_ENGINE_INDEX`，只能在 `AmaneAggregationEngine` 的构造 `_impl` 中以 `next(_ENGINE_INDEX)` 读取一次；`itertools` 加入 §6.4 白名单，包内只允许 `itertools.count`。V-STATIC 对此逐处机检；列入 R6.1 §7。

## 4. G0D-04：R6 §3.2 与 R6.1 §4 的关系

* 两者是**叠加**关系：V-STATIC 的禁止集合 = R6 §3.2 第 1 条 ∪ R6.1 §4 第 1–8 条 ∪ 本勘误。因此 `global` / `nonlocal` 继续禁止（`global X; X = f` 在 V-SURFACE 快照之后生成模块级入口的形态被拒绝）。
* `getattr` / `hasattr` / `setattr` / `delattr` 以**字符串字面量**为属性名时，按对应的属性读 / 写处理，适用 dunder 白名单与变异目标规则（`getattr(type, "__setattr__")`、`getattr(mod, "__dict__")`、`setattr(obj, "x", f)` 均被拒绝）；非字面量属性名一律拒绝。
* 新增红孪生：`global X; X = f`；`getattr(type, "__setattr__")(...)`；`getattr(mod, "__dict__")["x"] = f`。

## 5. G0D-05..G0D-08：S1 / 工作包 D 的实施要求（不是设计变更）

* **G0D-05**：使用 `sys.monitoring` 的 `C_RETURN` 时同时启用 `CALL` 事件；注入回调在抛出前删除自己的参数局部（`callable_` / `arg0` 等）；审计器精确跳过注入回调帧；经 `PY_RETURN` 注入的点在证据中标为“超集点”（Python 被调返回后 CPython 并无真实的周期检查）。
* **G0D-06**：R6.1 §2.3 的“处理体内 k ≥ 2 由结构排除”限定为“处理体字节码内无检查点”；处理体内赋值触发的终结器若遇第二个信号，异常成为 unraisable，交由 `sys.unraisablehook`——应用层不安装会打印局部变量的自定义 `unraisablehook`（并入 D-CRED-2 的测试）；F-SUSP 增加断言“关闭协程时不抛 `RuntimeError`”。
* **G0D-07**：只执行一次的点没有“第二次出现”目标，记为 `N/A`（不是 `NOT_VERIFIED`）；未执行的防御分支可按**分支整体**做 R6.1 §2.5 的处置（一个分支一个处置记录）。
* **G0D-08**：R6 文件首部标注“§3.4 已由 R6.1 §3 撤回”；ERROR_LEDGER EL-006 同步 R6.1 §8；签名扫描的机检规则为“除 `AmaneHostCredential.__init__` 外，入口形参名不得属于冻结名单 {`token`, `secret`, `password`, `credential`, `api_key`, `bearer`}”（“语义为凭据”一语删除）；开发与测试环境已固定为 anyio 4.15.1（与矩阵一致）。
