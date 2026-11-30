# P6-C1 Design-R6.3 勘误：S1 实施中发现的合同内部冲突与门禁精确化（待 G1 核对）

```text
依据   : S1 实施（真实 src/fc2_amane_batch）；原合同 §10.5 [M]：“若某个真实 API 形态与分类冲突，必须报告 AUTHORITY CONFLICT”
性质   : 报告并显式处置；不扩大任何安全保证的例外面；全部由 tests/amane_batch/static_gate.py 机检
优先级 : 原合同 < R6 < R6.1 < R6.2 < 本勘误
```

## 1. AUTHORITY CONFLICT：原合同 §20.4 与表 E

* **冲突**：原合同 §20.4 要求 `AmaneBatchPreview` 提供派生成员 `latest(i)`、`retryable_indices`、`summary` 与校验 `__post_init__`；而 §10.5 的冻结表 E（34 项）不含它们，[M] 又规定 `__all__` 中结果模型不得定义任何公共可调用、出现即 FAIL。两条冻结条款不可同时满足。
* **处置**：表 E 增加 4 项（34 → **38**）：`AmaneBatchPreview.__post_init__`（D-VALIDATE 形态：`if not _valid(self): raise AmaneBatchContractError(<字面量>)`）、`latest`（T2）、`retryable_indices`（T2，`property` 访问器）、`summary`（T2，`property` 访问器）。它们只读不可变模型、不接触凭据或网络，并且仍受 [A] / [B] / V-FATAL 约束。
* 记录：ERROR_LEDGER EL-014。

## 2. V-SURFACE 范围的精确化（R6.1 §4）

1. **入口** = 包内（含私有模块）所有非私有类中的函数 / `staticmethod` / `classmethod` / `property` 访问器，含 dunder，排除单下划线私有方法；集合必须等于表 E（38）。
2. **模块级公共函数**：只允许出现在**私有模块**（`_wire` / `_mapping` / `_lifecycle`，位于边界之后的辅助层）以及逐字规范函数 `audit.record_is_legal`；公共模块中的其它公共模块级函数一律 FAIL。
3. **非入口的类**：私有辅助类 `_BearerAuth` / `_AuditLedger` / `_Attempt`；数据 / 枚举 / 错误类按显式清单（`EXPECTED_DATA_CLASSES`）；未知类 FAIL。
4. **编译器簿记**（原 [M] 分类 ③ 的 3.14 实例）：PEP 649 生成的 `__annotate_func__` / `__annotate__`；`EnumType` 安装的 `_new_member_` / `_member_type_` 等；`dataclass` 经 `reprlib` 包装的 `__repr__`。

## 3. V-STATIC 写入目标规则的显式例外（R6.1 §4 第 2 条）

除本函数内建立的局部、`self._<私有>`、规范处理体的 `_fe` 三个槽位外，只允许下列合同规定的能力（逐处列出，机检）：

| 位置 | 被写对象 | 依据 |
|---|---|---|
| `_lifecycle` / `engine` | 形参 `st`（私有 `_Attempt` 状态对象） | 每个 aggregate 的状态机（原合同 §9 / §10.3） |
| `host_client._BearerAuth.auth_flow` | 形参 `request` 的 `Authorization` 头 | 原合同 §8.3“Auth 仅本次 Request header” |
| `host_client._transport` / `_call` | `active` / `fired` 标志 | 原合同 §10.2 第 1 条的 deadline 机制 |
| `config.AmaneHostConfig._validate` | `object.__setattr__(self, "base_url", …)` | 冻结 dataclass 的规范化（R6.1 §4 第 3 条） |
| 私有类（下划线命名）内 | `self.<公开名>` | 私有状态类不是公共面 |
| `audit.record_is_legal` | 读取 `HostAttemptRecord.__dataclass_fields__`、非字面量 `hasattr` | 逐字规范代码（原合同 §10.3.1） |

## 4. [B] 在 CPython 3.14 上的指令白名单补充

`JUMP_BACKWARD_NO_INTERRUPT`：3.14 的 `await` 收尾（`CLEANUP_THROW` 之后的回跳）不在任何异常表项内；它不检查 eval breaker、不存储局部，因此不构成 [B] 要排除的“受保护区外的检查点或局部存储”。受保护区按原定义取闭包（含 `CLEANUP_THROW` 表项）。

## 6. 凭据构造不抛出（C4 与 T2 的冲突；EL-017）

`AmaneHostCredential.__init__` 必须是 T2 跳板，其形参 `token` 留在跳板帧中；任何从 `_init` 抛出的**普通**异常经过该帧时都会携带调用方原始令牌（违反 C4 / P2）。处置：`_init` 对非法令牌**不抛出**，立即把局部重绑为 `None` 并构造一个不可用的空凭据；`AmaneHostConfig` 的构造校验以固定文本 `AmaneBatchConfigError` 拒绝空凭据。由此任何异常图中都不可能出现原始令牌（V-CANARY 以 6 种非法令牌验证）。这只缩小暴露面，不放宽任何规则；GOV-R5R3-CRED（致命异常落在入口 `RESUME`）的窄限定不变。

## 5. HG-1 的保守执行（与 Owner 事项 OD-7 关联）

HG-1 只执行了“上界重绑”；两处工作树断言**保留**（没有移交）：删除守卫测试被本会话的安全策略拒绝。保留的断言在干净工作树上恒为绿，比原 HG-1 更严格。P6 范围门据此不必承接工作树断言。记录：EL-013。
