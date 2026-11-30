# Phase 6 C1 Design R6.4 实施期勘误（G1 独立审核处置）

```text
依据      : docs/review/G1_P6_INDEPENDENT_REVIEW.md（G1 FAIL：G1-01..G1-11）
状态      : 实施期勘误；需要 Design / Owner 签署（与 R6.3 §1 同一签署事项 OD-9）；G1 delta 复核
不改变    : 原合同的全部安全目标、record_is_legal 谓词、表 E 入口模板、C1–C8
```

## 1. import 白名单增加 `weakref`（仅 host_client，仅 `weakref.ref`）—— G1-04

* **问题**：请求级 deadline 定时器回调 `_transport.<locals>._expire` 由事件循环直接调用，位于所有致命处理体之外。修复前它以闭包自由变量强引用当前任务；当致命异常落在该回调内并逃出事件循环时，回调帧的局部（闭包单元）→ 任务 → 挂起的 `_transport` 帧 → 带 Authorization 的 `httpx.Request`，令牌可达（G1 实测）。
* **处置**：闭包只持有 `weakref.ref(task)`；解引用结果只留在求值栈上（不写入任何局部），异常展开时被弹出。
* **白名单变更**：原合同 §6.4 的 import 白名单在 `host_client` 模块中增加 `weakref`，且只允许属性 `weakref.ref`（V-STATIC 机检：其它模块 import 或其它属性一律 FAIL）。原合同第 1818 行禁止把 GC / weakref 写入**生产资源清理**；本用法不参与任何资源清理，只用于避免回调帧强引用任务。
* **验证**：`tests/amane_batch/expire_probe.py` 在 `_expire` 的每个指令位置注入 KeyboardInterrupt：修复后 28 次触发 0 违例；红孪生（恢复为修复前的自由变量强引用）26/26 违例。
* **审计器范围的配套澄清**：逃出事件循环的异常经过事件循环对象与调度器帧（`run_until_complete` / `run_forever` / `_run_once` / `Runner.run`）可以到达程序中所有挂起的任务——这与本包无关（任何在循环回调中抛出的异常都如此）。审计器把事件循环对象与这些调度器帧视为调用方所有（与 `httpx.AsyncClient` 同类）。**不**把 `asyncio.Task` 整体视为所有者（否则会掩盖本节的真实缺陷；红孪生证明它仍被检出）。

## 2. 清理记录的 `terminal_status`（G1-01）

`record_is_legal` 规定：清理路径记录的 `terminal_status` = “取消之后观察到的终态”。实现曾在 metadata 请求之前写入 `"done"` 并在清理中保留，取消 POST 失败时记录被谓词拒绝（调用方得到 ContractError 而不是 CancelledError / TimeoutError，在途条目泄漏）。处置：`finish()`（唯一的记录构造点）在 `cleanup_trigger ≠ NONE` 且取消结果不是 `TERMINAL_*_OBSERVED` 时把它置为 `None`。这是实现缺陷修复，不改谓词。

## 3. JSON 结构预扫描前严格 UTF-8 解码（G1-02）

`json.loads(bytes)` 自动识别 UTF-16 / UTF-32，使按 UTF-8 字节做的结构上限预扫描可被绕过。处置：先严格 UTF-8 解码，失败 ⇒ `HOST_SCHEMA_INVALID`；预扫描与解析作用于同一份 UTF-8 内容。

## 4. R6.3 节序

R6.3 中 §6 位于 §5 之前（编辑错误，G1-10）；内容不变，以节号为准。
