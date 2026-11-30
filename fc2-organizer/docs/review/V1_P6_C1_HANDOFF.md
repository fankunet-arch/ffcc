# P6-C1 HANDOFF（S1–S3 完成；提交 G1 独立审核）

```text
合同        : FFCC-FINAL-20261130 工作包 B
设计权威    : 原合同 + Design-R6 + R6.1 + R6.2 + R6.3（Design Accepted Head 2ee59f1；R6.3 为实施期勘误，待 G1 核对）
实现        : src/fc2_amane_batch/（13 个模块）
运行时      : CPython 3.14.10 / Windows x64；httpx 0.27.2 / httpcore 1.0.9 / anyio 4.15.1 / h11 0.16.0 / sniffio 1.3.1
宿主坐标    : SC-03 Amane v0.15.0 源码宿主、SC-04 Amane v0.18.0 源码宿主（均为一次性临时数据目录）
状态        : S1–S3 IMPLEMENTED；G1 INDEPENDENT REVIEW REQUIRED（开发者自测不是独立审核）
```

## 1. 门禁结果（V-*，R6.1 §4 / 附录 B）

| 门 | 内容 | 结果 | 证据 / 命令 |
|---|---|---|---|
| V-CONFIG | 凭据 redaction / 不可序列化 / 身份相等；base_url 策略；数值边界；写入确认 | PASS | `tests/amane_batch/test_amane_batch_security.py` |
| V-WIRE / V-HTTP | 严格 reader、JSON 结构上限、状态码映射、cookie 拒绝、无重定向、请求头集合、slowloris 总 deadline、超大 / 结构超限 / 非法 JSON / RST / 拒绝连接 | PASS | `test_amane_batch_engine.py` |
| V-MAP | `map_host_result` 逐字；值级来源（混合 / 外来 / 语言后缀 / 非法插件值 / 号不符 / 低于最低成功）；URL 卫生计数 | PASS | `test_amane_batch_engine.py`、`test_amane_batch_static.py`（逐字一致） |
| V-LEDGER（核心） | 单次 POST；`CREATION_*`；丢失 202 的孤儿；DONE 预检失败后零 Metadata 请求；观察失败放弃；在途 / 静止计数 | PASS | `test_amane_batch_engine.py` |
| V-CANCEL | 提交在途 / 观察中 / 清理中二次取消；精确 id 取消体；取消响应不回显 id；取消未确认；O1 / O2（RC10a 同轮竞争）/ O3；调用方 `asyncio.timeout`；三个归属红孪生 | PASS | `test_amane_batch_engine.py`、`test_amane_batch_security.py`、`mutant_run.py` |
| V-RECORD | 原谓词在 7680 个基础组合上接受集合 = 63 行表；命名反例；全域性 | PASS | `test_amane_batch_record.py` |
| V-CANARY | 5 个公共方法 × 6 类失败 + 调用方取消出口；异常图（G(E)）与文本形式不含令牌 / Authorization Request / 响应体；6 种非法令牌 | PASS | `test_amane_batch_security.py` |
| V-STATIC / V-SURFACE / V-C9 | 封闭静态策略；入口 = 表 E（38）；[A] 模板 AST；[B] live 字节码；拥有者处理体零检查点；28 个红孪生 + 规范模板绿孪生 | PASS | `test_amane_batch_static.py` |
| V-FATAL | k = 1 检查点模型穷举注入（见 §2） | 见 §2 | `tools/run_p6_fatal_gate.py` |
| V-SCOPE | 允许清单；CLOSED 零 diff；授权测试提交；C0；不执行；CLOSED 不 import P6 | PASS | `test_amane_batch_scope_gate.py` |
| V-HOST | 两个必需宿主坐标 43 / 43 | PASS | `tools/run_amane_batch_gate.py` → `docs/acceptance/evidence/P6_C1_HOST_MATRIX.json` |

全部 P6 测试：`python -m pytest tests/amane_batch` → 252 passed（含 V-SCOPE）。

## 2. V-FATAL（R5-R5-03 的 k = 1，对真实实现）

证据：`docs/acceptance/evidence/P6_C1_V_FATAL_K1.json`（绿）与 `P6_C1_V_FATAL_K1_REDTWIN_NO_SCRUB.json`（红孪生）；审计器 = `tests/amane_batch/audit_support.py`（与 V-CANARY 同一实现，范围 = G(E)，截断显式报告）。

| 运行 | 分母（检查点） | 到达 | 未到达 | 注入运行 | 触发 | 未触发 | 违例 |
|---|---|---|---|---|---|---|---|
| 绿（全部出现次序） | 818 | 336 | 476 | 1618 | 1608 | 10 | **0** |
| 红孪生 no-scrub（首次出现） | 818 | 336 | 476 | 951 | 941 | 10 | **105**（必须 > 0：门禁会变红） |

* 5 个场景（成功 / 观察失败清理 / 提交失败 / deadline 清理 / DONE 预检失败）；`selfcheck_wrong_target_fired = false`。
* **476 个未到达的检查点 = NOT_VERIFIED**（不是 PASS）：它们位于这 5 个场景不经过的路径（例如取消响应的各类异常分支、metadata 读取失败分支）。按 R6.1 §2.5 需要逐点处置：增加场景覆盖、结构不可达证明，或 Owner 签署的 ACCEPTED-LIMITATION。G1 审核者请对此给出结论。
* 10 个“未触发”注入：注入点被到达但该次运行在注入前结束（工具如实计数，不计入通过）。
* 先前一次运行（审计器旧范围、20 万节点静默截断）的数字作废，见 EL-018。

## 3. 证据缺口与未运行项（不得计为 PASS）

* V-FATAL 的未执行到的检查点：按 R6.1 §2.5 逐点 `NOT_VERIFIED`，需要 G1 审核者提出处置（结构不可达证明或 Owner 签署的 ACCEPTED-LIMITATION）；
* k = 2 分层与 k = 3 抽样：`NOT_RUN`（工具已具备单点注入能力，尚未实现第二个注入点）；
* V-RELEASE（OPTION A 三态资源门、隐藏 Request 红控制）：`NOT_RUN`；
* E6-28（宿主图片物化非空验证）、E6-24（真实公网 live smoke）：`NOT_RUN`；
* E6-10 的 19999 / 20000 / 20001 溢出与分段收集：`NOT_RUN`；
* 冻结桌面包坐标 SC-01 / SC-02：`UNVERIFIED`（可选）。

## 4. 已知局限（L6）

L6-01 独占 route 前提；L6-02 非回环只支持 https；L6-04 取消后执行层停止永远 UNVERIFIED；L6-08 SCRAPE 会写宿主 Metadata 库；L6-31（凭据构造入口窗口，ACCEPTED-LIMITATION 待 Owner 签署 OD-1）；L6-39（只支持 3.14.10）。

## 5. 给 Phase 7 的输入

* 多轮 `AmaneBatchPreview` 不是全局可执行预览（`cross_round_verified == (rounds == 1)`）；Phase 7 的执行由应用层对**单轮** P4 预览调用 P4 `execute`，重试走 P4 自身的 `preview_retry` / `merge_retry`；
* 致命异常之后 client / engine / facade 必须作废（OPTION A）；应用层会话在致命后不复用。

---

## 更新（2026-11-30，G1 首轮 FAIL 与 delta 之后；以本节为准，上文 §1–§3 的数字为首轮提交时的历史记录）

> **更正**：上文 §2 对 476 个未到达点的解释（“这 5 个场景不经过的路径”）是**错误的**。真实原因：CPython 3.14.10 的 `sys.monitoring` INSTRUCTION 事件不报告 RESUME，工具无法在任何函数入口注入（G1-03，见 ERROR_LEDGER EL-022）。

| 门 | 当前结果 | 证据 |
|---|---|---|
| P6 测试 | `tests/amane_batch` 全部通过（G1 delta 实测 263；本次增加事件循环策略与 `_expire` 形状规则及 4 个红孪生） | — |
| V-FATAL k = 1 | 12 个场景（新增门面 `async with`）；RESUME 经 PY_START / PY_RESUME 注入；构造在注入窗口内；正向对照：分母中每种模式都必须真实触发；0 违例；`known_limitation_hits` 只在 L6-31 一点；`close_path_fatal_runs` = 致命异常落在关闭路径本身（RC-R55-04 第 3 条） | `P6_C1_V_FATAL_K1.json`、红孪生 `..._REDTWIN_NO_SCRUB.json`、`..._REDTWIN_FACADE_EXIT.json` |
| `_expire` 定时器回调 | 每个偏移（含经 PY_START 的 RESUME）注入：0 违例；红孪生（自由变量强引用任务）全部违例 | `tests/amane_batch/expire_probe.py` |
| V-HOST | 两个真实源码宿主合计 43/43，在 90375cb 重跑（P6 包最后修改于 2eba642），证据带代码版本 | `P6_C1_HOST_MATRIX.json` |
| 事件循环 API | 静态门：只允许 `loop.time()` 与恰好一次 `loop.call_at(<deadline>, _expire)`；`_expire` 只读 `active` / `fired` / `task_ref` | `static_gate.event_loop_policy` |

登记局限新增 **L6-40**（Owner 知情项 OD-10）：致命异常在事件循环回调中抛出并逃出事件循环时，调用方挂起的主任务及其中的在途请求可经 asyncio 调度器帧到达；不由本包持有。

仍为 NOT_RUN：k = 2 / k = 3、V-RELEASE、E6-10 / E6-24 / E6-28；冻结桌面坐标的批量集成 UNVERIFIED。
