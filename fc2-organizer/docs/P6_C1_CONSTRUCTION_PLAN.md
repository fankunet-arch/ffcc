# P6-C1 施工计划 —— Amane 真实批量集成与批量收尾（Real Amane Batch Integration & Closure）

> **V1.0 最终合同状态指针（2026-11-30，FFCC-FINAL-20261130；G0-12 / R5-R5-04）**：本文件下方的状态块与“唯一规范”表述是 R5-R5 时点的**历史文本**。
> 现行设计 = 本文件 + `docs/specifications/PHASE6_C1_DESIGN_R6_REVISION.md`（Design-R6）+ `docs/specifications/PHASE6_C1_DESIGN_R6_1_DELTA.md`（Design-R6.1，逐条列出被改写条款）；
> G0 复核记录：`docs/review/G0_R6_INDEPENDENT_REVIEW.md`（R6：FAIL）及其后的 delta 复核。Design Accepted Head、S1 授权等实时状态只以 `docs/review/` 下的 G0 / HANDOFF 记录为准。

```text
Governance Mode                    : ACCELERATED v2
Governance Authority               : docs/PROJECT_GOVERNANCE_ACCELERATION.md @ 3b9d39e9adbcc8a009707486eebbb8736a5b1c4d
Package Frozen Base                : 4189b9552d26b3cc5273e0ac09e46e5a3759121d
Risk Class                         : C
User Capability / Vertical Closure : 一个真实用户把“脏”媒体目录经由真实 Amane 宿主（v0.15.0 / v0.18.0），完整走完
                                     scan → canonical FC2 识别 → P4 批量调度 → Amane SCRAPE（ffcc.fc2-metadata → Core 多来源 → Amane Metadata）
                                     → P6 桥 → P4 planning / publication / 图片 / NFO / 产物清单 / 执行前预检 → BatchPreview → 确定性 batch summary；
                                     并在来源降级、条目失败、混合批、宿主任务失败、宿主 API 传输失败、图片部分失败、坏 / 缺 metadata 下条目隔离正确；
                                     失败子集重试（成功条目不重跑）、取消（精确到任务、有界、不确定性显式）、并发上界、确定性与审计分离。
                                     不执行任何真实文件整理（Phase 7）。
Why Not Merge With Previous C      : P5-C2 已 CLOSED；P6 是新的 host batch integration boundary，不能追溯塞进 P5
Why Not Split Further              : failure/retry/cancel/summary 与 real integration 使用同一个 host-task boundary；拆开不提高 correctness/safety/auditability
Internal Stages                    : S1 / S2 / S3
Independent Review Plan            : Independent Design Review once before S1 + one C-level Independent Level 1 Review after complete implementation
Owner Question Gate                : BUSINESS DECISIONS ONLY
Evidence Gate                      : 合同第 23 节 E6-01..E6-28 全部满足（含：≥10 FC2 的两个真实宿主纵向门、失败 / 重试 / 取消 / 并发 / 确定性、route ownership 机械证明、
                                     安全 canary（整个包的异常图递归检查与强制失败矩阵）、不执行三层机检、105 项 mutation / non-vacuity、值级 provenance 七类反事实、有界 JSON（O(B)）、孤儿安全并发 oracle（A / K / H、attempt 粒度 POST 账本、H1–H4、ORPHAN-M1）、提交 / 取消 / 致命组合合同与取消请求见证、严格 raw 键集合、图片裁剪语义对照（E6-28）、全量回归与基线对账、live smoke 记录、HANDOFF）
```

```text
Phase 6                       : DESIGN CANDIDATE
P6-C1                         : DESIGN CANDIDATE — INDEPENDENT DESIGN REVIEW REQUIRED
Frozen Contract               : NOT YET ACCEPTED（docs/specifications/PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT.md）
Construction Plan             : NOT YET ACCEPTED（本文）
Design-R1                     : SUPERSEDED（Design-R1 Head c05c7ebca04ded9e1853b71e82796a419fadc192）
Design-R2                     : SUPERSEDED BY DESIGN-R3 CANDIDATE（Design-R2 Head b071d149f8f99385851cb6f8dc38f9904c624262）
Design-R3                     : SUPERSEDED（Design-R3 Head 85d3da8b7450fd50a112e8bbc47a248b9473e9a9）
Design-R4                     : SUPERSEDED BY DESIGN-R5 DRAFT（Design-R4 Head 6ccf7d38ef637af6e8b481475441b4d1e13dfcca；独立复核 FAIL，C 报告 BLOCKED — SECURITY AUTHORITY）
Design-R5                     : COMMITTED REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（Reviewer C / G / x 均 FAIL；候选内容：致命异常 F3 = 确定性所有权清理 + 异常引用脱离，生产路径禁止 gc.get_referrers / sys._getframe / frame.clear；X-NARROW 仅用于独立载荷对照，四个植入凭据用例与 trace 注入 = OUT_OF_THREAT_MODEL — ADVERSARIAL_IN_PROCESS_ACCESS（B1 / B2）；Reviewer x 的 Findings Addendum（x-01..x-07）已交付，其修复项为 R5-R1-04..R5-R1-10，R5-02..R5-07 与其编号对应由 Governance 保留，均不得视为已关闭；本状态不得改写为 PASS）
R5 Candidate                  : 22a3fa4922c655cb5ce127ee2825b1678f4855db（已提交并推送的 R5 Review Candidate；不得改写 / amend / reset）
Design-R5-R1                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R1 Candidate d16a0a308a5488bde17a03b32b0cee65ba7d2343 是位于 R5 Candidate 之上的单个 docs-only 提交，已提交并推送；Reviewer G / C / x 独立复核 FAIL；不得改写 / amend / reset；该轮正式编号 R5-R1-01..R5-R1-10）
Design-R5-R2                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R2 Candidate 55144ba8fc7eef0df57c0639c04b6418a9595002 是位于 R5-R1 Candidate 之上的单个 docs-only 提交，已提交并推送；独立复核 FAIL（Reviewer C：R5-R2-03 仍 OPEN——MC1 嵌套 / 容器变异使入口扫描与数据流守卫假绿；Reviewer x：Metadata 来源见证与严格 GET reader 漏检）；不得改写 / amend / reset；该轮正式编号 R5-R2-01..R5-R2-11）
Design-R5-R3                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R3 Candidate aacbbf2764bc32c6d50ce3083cf38ad75c1a43ef 是位于 R5-R2 Candidate 之上的单个 docs-only 提交，已提交并推送；三位独立 Reviewer（C / x / G）均 FAIL，发现 R5-R4-01..R5-R4-07；不得改写 / amend / reset 该提交）
Design-R5-R4                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R4 Candidate ee9fc2a3bb4b53589d7cd102257109209e0fb71b 是位于 R5-R3 Candidate 之上的单个 docs-only 提交；独立复核 FAIL：Reviewer C——R5-R4-01 OPEN（NX1 模块级 `__getattr__`、NX2 模块级 dunder 函数、NX3 模块内命名空间、NX4 类上公共容器暴露 callable，使入口清单 `[M]` 假绿）、R5-R4-03 OPEN（MR4：清理循环第 4 轮及以后的账本写入使按键矩阵、提交区门与类型门假绿）；Reviewer G——G-R5-R4-G-01（状态文字过期）、G-R5-R4-G-02（S2N / S2C 的取消预算 0.12 s 超出合同范围）；Reviewer x——R5-R4-06 / R5-R4-07 PASS；R5-R4-02、R5-R4-04、R5-R4-05（Reviewer G 证据核验）、R5-R4-06、R5-R4-07 的闭合结论保持；不得改写 / amend / reset 该提交）
Design-R5-R5                  : REVISION CANDIDATE — INDEPENDENT REVIEW REQUIRED（R5-R5 Base = R5-R4 Candidate ee9fc2a3bb4b53589d7cd102257109209e0fb71b；Package Frozen Base 4189b9552d26b3cc5273e0ac09e46e5a3759121d；正式编号 R5-R5-01..R5-R5-05；GOV-R5R3-CRED = BLOCKED — SECURITY AUTHORITY（Reviewer C 意见为 ACCEPT NARROW LIMITATION — CONDITIONAL，不是豁免；其条件 M5（`[M]` 完整）**未满足**，须待 Reviewer C 对修复后的 `[M]` 门独立复核，设计者自检不得写成 PASS；授权包另附于证据包）；GOV-R5R3-EXC = RESOLVED — ORIGINAL P1/P2/P3 PRESERVED；HG-1 = ACCEPTED — NOT EXECUTED；S1 = NOT AUTHORIZED；Design Accepted Head = NOT ESTABLISHED；不是 Design Accepted，不是 CLOSED / PASS；本设计文档只描述稳定的阶段门与历史审查状态，实时 HEAD 与提交进度由 Governance Coordinator 裁决并记录在 HANDOFF / 审查报告中）
Design Accepted Head          : NOT ESTABLISHED
Implementation                : NOT STARTED
Production Modified           : NO
Tests Modified                : NO
```

本计划只有在独立 Design Review（含 Design-R1 / R2 / R3 增量 Closure Review）PASS，并由 Governance Coordinator 正式建立 Design Accepted Head 之后才成为 Frozen Construction Plan；在此之前**禁止 Developer 开始 S1**。Frozen 之后，计划与合同冲突时以合同为准。
本文与 `docs/PHASE6_MASTER_PLAN.md`、Frozen Contract 的范围 / Risk Class / Frozen Base / Governance Authority 必须逐字一致（合同 U6-12）。

---

## 1. 授权与坐标

* 合同：`docs/specifications/PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT.md`（以下简称“合同”；条款号 §n）。
* **Package Frozen Base = `4189b9552d26b3cc5273e0ac09e46e5a3759121d`**（P5-C2 Final Closure Docs Head）。**Governance Authority 是另一个坐标**
  （`3b9d39e9adbcc8a009707486eebbb8736a5b1c4d`），不得写成 Package Frozen Base。
* 工作 branch：`claude/phase6-c1-amane-batch-integration`。设计提交的 parent 精确为 Frozen Base；实现从 **Design Accepted Head** 继续。
* P5-C2 Final Reviewed Technical Head：`1ef23247c2c65649589e9919c00093901bbcb517`。

---

## 2. 拆包四问与中间 Review 裁决

1. **为什么这项工作不能和前一个 C 一起完成？** 前一个 C（P5-C2）已 CLOSED；P6 是新的宿主批量集成边界。
2. **单独拆包降低了什么具体风险？** 对 P6-C2（Failure / Retry / Batch Closure）：没有——失败映射、重试、取消、汇总与真实集成共用同一个 host-task 边界、同一 client、同一份审计、同一组真实宿主。
3. **该风险是否值得额外增加一次“开发停止 + Review + Closure”？** 否。
4. **如果取消这个边界，是否影响 correctness / safety / auditability？** 不影响；合并提高 auditability。⇒ **必须合并，Phase 6 只有一个 C；P6-C2 默认不存在**
   （重新提出的条件见 `docs/PHASE6_MASTER_PLAN.md` 第 5 节）。

**C 内中间独立 Review**：默认**不需要**。S1 / S2 / S3 连续施工，每个 S 仍有 developer checkpoint、单元 / 契约测试、mutation / non-vacuity、静态检查和独立 commit，
但**不**触发独立 Review、开发停止或 docs closure。只有出现以下情形之一才停止并升级（见合同 §28）：新的 CLOSED-package production 修改（U6-1）、真实 filesystem 执行（U6-2）、
持久化 / durable resume / 跨进程锁（U6-3）、新的安全架构（U6-8 / U6-5）、与合同 §7 不符的宿主观测（U6-6）。Risk C 的安全 Review 不被 Acceleration v2 取消：
**Design Review（一次）+ C-level Level 1 Review（一次）** 即为本包的安全 Review 计划。

---

## 3. 文件范围（机检：`tests/amane_batch/test_amane_batch_scope_gate.py`）

### 3.1 允许新增 / 修改（allow-list，逐字作为范围门的正则）

```text
src/fc2_amane_batch/.+\.py
tests/amane_batch/.+
tools/run_amane_batch_gate\.py
tests/amane_compat/test_amane_compat_scope_gate\.py                       （仅 HG-1，合同 §5.4）
tests/amane_compat/test_amane_compat_evidence_reconciliation\.py          （仅 HG-1，合同 §5.4）
docs/PHASE6_MASTER_PLAN\.md
docs/P6_C1_CONSTRUCTION_PLAN\.md
docs/specifications/PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT\.md
docs/review/P6_C1_HANDOFF\.md
docs/acceptance/evidence/P6_C1_(HOST_MATRIX|LIVE_SMOKE)\.json
```

### 3.2 零 diff（任何改动 = 升级门）

```text
src/fc2_metadata_core/.+          src/fc2_organizer/.+          adapters/.+
tools/(?!run_amane_batch_gate\.py).+       pyproject\.toml        CLAUDE.md       docs/PROJECT_GOVERNANCE_ACCELERATION\.md
tests/(?!amane_batch/|amane_compat/test_amane_compat_(scope_gate|evidence_reconciliation)\.py).+
docs/ 下全部既有文件（上面 allow-list 之外）
```

范围门同时断言：(a) `git diff 4189b95…..HEAD` 与工作树都落在 allow-list 内；(b) 两个 HG-1 文件中模块级常量
`ALLOWED_PATTERNS` / `FROZEN_PATTERNS` / `RECONCILIATION_ALLOWED` / `RECONCILIATION_ZERO_DIFF` 的 AST 与 Frozen Base 版本（`git show 4189b95…:<path>`）**逐字相同**，
且 HG-1 commit 对这两个文件的 `added + deleted` 行数之和**冻结为 ≤ 60 行**（不再由 Reviewer 决定）；(c) 文件集合、唯一移交的两处工作树断言、测试函数名集合（= Base 集合减 1）、无新增 `skip` / `xfail` 均按合同 §5.4 机检；(d) **P6 范围门必须自带 C0 控制字符检查**，覆盖 `4189b95…..HEAD` ∪ 工作树内全部 `.py` / `.md` / `.json` / `.toml` 文件（承接被重绑后失去活动范围的历史检查）。

### 3.3 新增文件清单（冻结的名字；测试文件 basename 必须全局唯一，`tests/amane_batch/` 内**无** `__init__.py`）

```text
src/fc2_amane_batch/   __init__.py errors.py credential.py config.py audit.py _wire.py host_client.py _lifecycle.py _mapping.py engine.py models.py facade.py

tests/amane_batch/     conftest.py（autouse：执行类 tripwire，合同 §19.2.2）
                       test_amane_batch_scope_gate.py        E6-01
                       test_amane_batch_architecture.py      E6-03, E6-18(静态)
                       test_amane_batch_config.py            E6-04
                       test_amane_batch_client.py            E6-05
                       test_amane_batch_wire.py              E6-06
                       test_amane_batch_mapping.py           E6-07
                       test_amane_batch_lifecycle.py         E6-08
                       test_amane_batch_cancellation.py      E6-09
                       test_amane_batch_concurrency.py       E6-10
                       test_amane_batch_security.py          E6-17
                       test_amane_batch_summary.py           E6-19
                       test_amane_batch_facade.py            P4 集成、retry_failed 选择、preflight、preview_root
                       test_amane_batch_determinism.py       E6-20（以及 E6-15 的进程内对照）
                       test_amane_batch_mutation_nonvacuity.py   E6-21
                       test_amane_batch_commit_types.py      E6-08 / E6-10（GT-1..GT-5：提交区操作数类型的证明）
                       test_amane_batch_matrix_json.py       E6-26
                       test_amane_batch_gate_tools.py        门工具本身的单测（不启动宿主）
                       _batch_host_double.py                 脚本化宿主替身（见本计划第 4.2 节；永远不当作 Amane 证据）
                       _batch_upstream.py                    确定性回环上游（合同 §22.4）
                       _batch_fault_proxy.py                 故障注入代理（合同 §22.5）
                       _batch_oracles.py                     语义投影 / 树摘要 / 账本断言（真实宿主门与变异测试共用）
                       _ref_simulator.py                     独立参考模拟器（合同 §10.3.4 的 63 条可产生记录，由模拟器计算；与谓词互为独立定义；作者与谓词同为 Designer，独立性 NOT ESTABLISHED）
                       _ledger_verifier.py                   分段流式账本验证器（合同 §14.4 第 5 点；O1 / O2 / O3；三态 RED / NOT_VERIFIED / GREEN；按身份归属、H3 / H4 矩阵、取消 / 终态网络见证、Harvester 冲突检测与快照全局界限；§20.5 的 Z / W / InFlight 四类不变量）
                       _batch_corpus.py                      ≥10 个号与行为表、图片路由
tools/                 run_amane_batch_gate.py               真实宿主门 / live smoke（子命令 --hosts / --live / --out）
docs/                  review/P6_C1_HANDOFF.md  acceptance/evidence/P6_C1_HOST_MATRIX.json  acceptance/evidence/P6_C1_LIVE_SMOKE.json
```

---

## 4. 内部阶段

三个阶段**连续施工**；阶段之间没有 Review、没有停下等人。每个阶段末尾做 developer checkpoint（commit + 本阶段测试全绿 + 范围门绿 + 本阶段 mutation 绿）。

### 4.0 第 0 步（S1 开工前，不是 Review）

1. 确认 Design Accepted Head 已由 Review 建立并记录进 HANDOFF；工作 branch 从该 Head 继续。
2. 重做合同 §7.1 的 Amane 四个 SHA 核查，并重做 §7.3 的逐项核查（与合同表 H2 对账）；任何不符 → U6-6 停止。
3. 在 Frozen Base `4189b95…`（或 Design Accepted Head，二者代码相同）上**记录基线**：各测试目录的通过 / 失败 / 跳过数（`tests/unit`、`tests/contract`、`tests/amane_adapter`、`tests/amane_compat`、`tests/phase4_acceptance` 等）与解释器版本。
   同时在两个必需宿主上记录合同 §8.4 / §11.3 所需的**实测基线**（写入 HANDOFF；任一项与合同不符 → U6-6 停止，不得放宽判定）：① `raw` 的实际键空间——成功 SCRAPE 后 `raw` 恰含 `ffcc.fc2-metadata` 键，值形状与合同 §11.3.3 的 `PluginRaw` 一致；② **等价性**：用确定性上游夹具，`raw["ffcc.fc2-metadata"]` 经 §11.4 映射的结果与插件 Core 输出（经 P5 mapping）一致；③ **行为复核**：公开 `PATCH` 携带 `raw` / `field_sources` 键时 `raw` 不变，手工 `PATCH` 之后 `raw` 不变，同号再 SCRAPE 才整体替换 `raw`；④ 成功 SCRAPE 的任务 `field_sources` 含 `title` 且全部为插件；⑤ 合法响应的最大 JSON 深度 / 节点数 / 集合项数（须低于 `MAX_JSON_*` 的 1/4）；⑥ 取消 API 在“已认领未登记”窗口内的实际行为（尽力复现，不能复现则如实记录）；⑦ `WorkerConfig.concurrency` 缺省 10；⑧ `updated_at` / `finished_at` 的精度与时区表示（仅用于 `timestamp_relation` 比较标签，不作事实断言）；⑨ 两个版本的宿主都忽略 `X-FFCC-Attempt` 请求头且响应不变；⑩ 宿主展示 poster 在 `crop_poster` / `download_resources` 开关下的变化不影响 `raw` 内的原始 URL。
   这是 E6-22 全量回归“基线对账”的依据；不得事后补。基线必须**如实**标出继承的既有红：设计期按断言逻辑求值，
   `test_amane_compat_evidence_reconciliation.py` 的两个范围测试在 `4189b95…` 上应为红（P5-C2 Final Closure 修改了 `adapters/amane/README.md`，合同 §5.4）；
   以真实 pytest 结果为准，标 `PRE-EXISTING RED @ 4189b95`，不得写成 P6 回归。
4. **HG-1 提交**（FUTURE S1 TEST-ONLY COMPATIBILITY REPAIR；实质裁决 ACCEPTED，Design Accepted Head 建立后才允许；独立 commit，标注 `HG-1`）：按合同 §5.4 的精确条款重绑两个历史门禁——上界改为 `P5_C2_REVIEWED_HEAD`；**仅**移交两处工作树断言（scope_gate 的 `test_working_tree_changes_are_limited_to_the_allow_list_as_well` 整个函数、reconciliation 的 `_changed_since_authority()` 中 `git status --porcelain` 输入分量），其余断言一律不删；四个历史常量 AST 不变；不新增 `skip` / `xfail`；diff ≤ 60 行；该 commit 的 diff 只含这两个文件；完成后这两个文件在 P6 分支上全绿，且 P6 新范围门已接管工作树与控制字符保护。

### 4.1 S1 —— Host Boundary + 安全 client + 结构化映射

交付（对应合同 §8-§12、§20.2-§20.3、§20.5）：

* `errors.py` / `credential.py` / `config.py` / `audit.py`（枚举与记录模型）/ `_wire.py` / `host_client.py` / `_lifecycle.py` / `_mapping.py` / `engine.py`。
* 测试：E6-01、E6-03（AST：整个包的 C1–C7）、E6-04、E6-05、E6-06（含有界 JSON 与 O(B) 成本对账）、E6-07（含值级 provenance 与七类反事实）、E6-08（含 `SubmissionState` 与 `S×T×C×R` 组合穷举）、E6-09、E6-10（引擎层，含 O1/O2 与 `ORPHAN-M1` 的替身版）、E6-17（安全 canary：整个包的强制失败矩阵、异常图递归检查、`files` 路径 canary、凭据校验路径红绿孪生、`_transport` / `_call` 取消与致命矩阵（C5a–C5c）、`record_is_legal`（合同 §10.3.1）的 `__post_init__` 校验与映射入口（合同 §11.2）的抽取执行，基于真实回环套接字上的故障代理与一个真实的回环 TLS / 重定向 / cookie 测试服务器；**不使用 `httpx.MockTransport`，`AmaneHostClient` 不接受 `transport=`**，R5-11 方案 A 待授权）。
* 本阶段 mutation（进程内）：M6-03 / M6-04 / M6-05 / M6-06 / M6-09 / M6-12 / M6-13 / M6-15 / M6-16 / M6-17 / M6-18 / M6-19 / M6-21 / M6-23 / M6-24 / M6-25 / M6-26 / M6-27 的**单测层**对应项，每项带未变异孪生。

要点（合同条款的落实顺序）：

1. 先写 `_wire.py` 与 `host_client.py` 并用**回环故障代理**（真实套接字；不是 `MockTransport`）钉死“请求账本”（方法 / 路径 / 体键集 / 头集 / 无 cookie / 无重定向 / 响应上限）。
   * `_wire.py` 先实现**迭代式 JSON 结构预扫描**（`MAX_JSON_DEPTH` / `MAX_JSON_NODES` / `MAX_JSON_COLLECTION_ITEMS`）再接 `json.loads`；`host_client.py` 的 httpx 异常只在 `except` 块内分类、离开后才抛出安全异常，凭据只经 `httpx.Auth` 附加（合同 §8.3）。
2. 再写 `_lifecycle.py`：状态机、deadline（至少一次观察）、观察失败容忍、清理预算、`SubmissionState` 四态、`CleanupTrigger` / `CancelOutcome`（10 个成员，含 `UNCERTAIN_OBSERVATION_FAILED`；无 `CONFIRMED_STOPPED`）/ `AggregateTerminal` 的状态机（**唯一规范 = 合同 §10.3.1 谓词与 §10.3.4 表**；取消 / 清理按合同 §10.2 的内联生命周期实现，**包内不得出现 shield / asyncio.timeout / timeout_at / wait_for / create_task / ensure_future / gather / TaskGroup**（R5-10：支持 Python 3.11.0）；**每个宿主请求有定时器强制的总墙钟 deadline**（合同 §10.2：`loop.call_at` + `finally` 撤销 + `Task.cancelling()` / `uncancel()` 记账）；**致命 `BaseException` 采用 F3**（合同 §10.5）；**公共构造面没有任何传输 / HTTP 客户端 / sleep / clock 注入参数**（合同 §10.6，AST + 签名守卫），**包内没有任何测试钩子 / 开关**（M6-50）；取消归属不变量 O1–O5（合同 §10.2）；故障网络 `faultnet` 只依赖标准库（合同 §22.5）；致命异常采用边界所有权 + F3（内联致命处理体、`_transport` 无致命处理体、整条链切断，合同 §10.5 / C9）；取消归属单点按计数分类（合同 §10.2）；X-NARROW 与受支持依赖矩阵守卫（合同 §10.5 / L6-27）；`attempt_id` / `X-FFCC-Attempt` 与审计累计状态 Z / 保留窗口 W 按合同 §14.4、§20.5）；**提交永不重试**。
3. 再写 `_mapping.py`：字段表穷举守卫（`PluginRaw` ↔ `NormalizedMetadata`）、URL 卫生与 P5 I22 对账、最低成功、号等价、任务侧归属（必要条件）+ **值只来自 `raw["ffcc.fc2-metadata"]`**（展示列、持久化 `field_sources` / `locked_fields` 不参与；`source_urls` / `external_ids` 恒为空）、`HostFailureKind` → Core 配对表（用 `ALLOWED_ERROR_KINDS` 穷举验证）、产出的 `AggregationResult` 通过 Core 校验并被 P4-C9 诊断投影接受。
4. 最后写 `engine.py`：把以上串起来；`aggregate` 是类属性里的普通 `async def`（P4 静态形态检查要求）。
5. **R5-R3 的 S1 落实项（合同 §8.3.1 C9、§8.5、§9.4、§10.5、§20.5）**：
   * 表 E 的 34 个公共入口全部写成规范模板（T1 / T2 跳板 + 叶子模板），业务逻辑、校验、记账、资源构造放进 `_impl`；在**全部 34 个**入口上运行入口门（`entry_gate_r4` 同类测试：失败即关闭的 [M]、两侧复核的 [B]，覆盖口径按动态命中 / 仅静态 / `NOT_RUN` 分列）（[M] 清单相等、[A] 模板相等、[B] 字节码复核、[R] 运行时注入与预测对账），未运行者记 `NOT_RUN`；`AmaneHostCredential.__init__` 的 GOV-R5R3-CRED 结果单独标注 `KNOWN EXPOSURE — BLOCKED — SECURITY AUTHORITY`，不计入 PASS。
   * `_wire.py` 的严格 reader 按字段分类表判定存在性（`result` 必需可空、`error` 可选）；`gate:done_result_precheck` 先于任何 Metadata 请求；宿主路径只由模板函数与已验证的 `int` 构成（AST 守卫）。
   * 引擎账本只在无检查点的提交区内变更（字节码复核），致命记账为无调用状态转移，记录延迟物化；致命记账探针在检查点模型下 k = 1 的计划点验证（报告 planned / fired / unreached，未触发者 `NOT_VERIFIED`）；提交区操作数类型按 GT-1..GT-5 证明（未证明项 OPEN）。
   * 证据按合同 §23.1 的六种单位分别统计，每个数字附输出与 SHA-256。

6. **R5-R4 的 S1 落实项（合同 §10.5、§14.4 O2-4 / O2-11、§20.5、§23.2）**：
   * 入口门的 `[M]` 失败即关闭（嵌套类 / `partialmethod` / 外部文件可调用 / 外来基类判红，合法生产构造仍绿），`[B]` 两侧复核；`GOV-R5R3-CRED` 的 `g1_probe.py` 须在**真实 S1 代码**上对九个解释器重跑，未跑者 `NOT_RUN`（`GOV-R5R3-CRED` 仍为 BLOCKED，授权包不是豁免）。
   * 验证器对原始 `202` 体用独立严格 `HostTask` reader，对 `HostMetadata` 用独立表驱动 reader；digest `task_id` 不是证据。
   * Gate C 探针按忠实预热协议运行并逐解释器逐模型报告 planned / reachable / injected / unreached；任何“完成 / 穷举”声明必须附这四个数；未到达点 `NOT_VERIFIED`；验证器或门崩溃 = `FAIL`。
   * S2 的致命记账覆盖（状态 CLOSED CANDIDATE — DEFINED KEYED k=1 COVERAGE; RESIDUAL NOT_VERIFIED DISCLOSED；口径分五类：执行结果 / 稳定集合上的位置覆盖 / 不稳定自然时序下观察到的目标 / 未观察分支 `NOT_VERIFIED` / 抽样与穷举，见合同 §10.5 与 L6-35；S1 不得把自然时序变体的 PASS 写成穷举）按目标身份（代码对象 + `co_firstlineno` + 偏移 + 阶段 + 出现序号）定向注入：每个解释器 ≥ 5 次基线并比较序列、必需目标清单在注入前固定、循环 {首轮、第二轮、最后一轮、退出、完成记录路径}、`PASS` / `FAIL` / `NOT_VERIFIED` 三态（退出码 0 不是充分条件）、红孪生与错目标自检、独立重算脚本；不开闸门的自然时序对照保留；闸门只在测试宿主、默认关闭。
   * 新增测试：`test_amane_batch_commit_types.py`（GT-1..GT-5）。
7. **R5-R5 的 S1 落实项（合同 §10.5 R5-R5 证据、§20.5、§23.2）**：
   * 入口门 `entry_gate_r5.py` 的模块级 dunder 精确白名单与容器封闭分类（失败即关闭），NX1..NX10 判红、合法常量孪生绿；M5 须经 Reviewer C 独立复核，设计者自检不是 PASS；`GOV-R5R3-CRED` 仍为 BLOCKED。
   * 结构门 `struct_gate_r5.py`：S1 须对生产代码重新生成写点表、`Engine._cleanup` 指纹与循环状态集合并评审；W2 / L2 / L3 不依赖表。
   * S2 目标身份含清理轮次；确定性变体（S2G3 / S2G5 / S2C5）按每一个出现注入；清理路径变体（S2M / S2R / S2K / S2V / S2W / S2P / S2X / S2U）使用宿主已有行为驱动真实路径，不修改 P6；所有被测引擎的 `cancel_budget` 必须在 0.5–60 s 内，覆盖验证器读取真实运行参数，越界单元为 AUXILIARY，不进入正式分母。

S1 退出条件：E6-03..E6-10 + E6-17 的单测全绿；范围门绿；S1 mutation 全部“孪生绿 / 变异红”；无任何 CLOSED 文件改动（HG-1 除外）。**无需 Review，直接进入 S2。**

### 4.2 S2 —— P4 BatchOrchestrator 集成 + 10-item 纵向 preview + 失败 / 重试 / 取消 / 并发

交付（合同 §13-§19、§20.4、§21）：

* `models.py`（`AmaneBatchRound` / `AmaneBatchPreview` / `AmaneBatchSummary`，含全部 `__post_init__` 不变量）与 `facade.py`（preflight、`preview`、`preview_root`、`retry_failed`、`audit_snapshot`、`aclose`）。
* 测试替身 `_batch_host_double.py`：一个基于真实回环 HTTP 服务的**脚本化宿主**（`asyncio` 服务端；不是 `MockTransport`），实现表 H1 的 5 个端点并建模 Amane 的任务队列（QUEUED → RUNNING → DONE / FAILED、可配置 worker 并发、可控完成顺序、
  两种取消语义 DIFF-P6-01 的 v0.15.0 / v0.18.0 变体、**“已认领未登记”窗口与晚到 Metadata 写入（DIFF-P6-05）**、`raw` 与展示列**分开建模**（手工 `PATCH` 只改展示列与 `locked_fields`，不改 `raw` 与 `field_sources`；同号再 SCRAPE 整体替换两者）、孤儿任务（响应丢失仍 `running`）与独立 POST 账本（按 `X-FFCC-Attempt` 区分 attempt，区分 forwarded / delivered）、`Set-Cookie: amane_token`、401 行为）。
  **它只服务于 S1 / S2 的进程内确定性测试，永远不被当作 Amane 证据**（E6-11..E6-16 必须是真实宿主）。S3 用“同一场景在替身与真实宿主上语义投影一致”的对账来约束替身不偏离真实行为。
* 测试：E6-10（全链并发，含门面并发 / 非法参数 / P4 busy 红绿）、E6-19（含跨轮 hardlink 反例）、E6-20（进程内）、`test_amane_batch_facade.py`（主轮 / 重试 / preflight / 冻结调用顺序 / `preview_root` / 输入校验 / 取消）、E6-09（门面层取消与取消真实性）、E6-18（tripwire 全链）。
* 进程内纵向：≥ 10 个 FC2 经 `scan → … → BatchPreview → summary`，图片走 P4 真实 `HttpxImageClient`（沿用 P4 自有的 `ImageHttpClient` 测试接缝，不属于 P6 公共 API）；失败 / 重试 / 取消 / 并发 / 确定性（完成顺序反转）全覆盖。
* 本阶段 mutation：M6-07 / M6-08 / M6-10 / M6-11（含 `ORPHAN-M1`）/ M6-14 / M6-20 / M6-22 / M6-28 的进程内对应项（孪生绿 / 变异红）。

S2 退出条件：进程内纵向全绿；`AmaneBatchSummary` 与 P4 `PreviewSummary` 交叉校验；`peak_in_flight ≤ M` 在完成顺序反转 / 慢 / 失败 / 取消下成立；范围门绿。**无需 Review，直接进入 S3。**

### 4.3 S3 —— 双版本真实宿主矩阵 + 确定性 / mutation / 证据 + 全量回归 + HANDOFF 候选

交付（合同 §22-§25）：

* `tools/run_amane_batch_gate.py`：准备 HOST-A-SRC（v0.15.0）与 HOST-B-SRC（v0.18.0）（只读复用 P5-C2 的 `prepare_amane_hosts` / `build_core_wheel` / `build_amane_release` 与台账 pin），
  按合同 §22.2 配置；运行 E6-11 .. E6-16；写 `P6_C1_HOST_MATRIX.json`（确定、自洽；允许的非确定字段仅限显式列出的运维字段）。
* `_batch_upstream.py` / `_batch_fault_proxy.py` / `_batch_corpus.py` / `_batch_oracles.py`；宿主级 mutation M6-01 / M6-02（门工具变体运行，退出码非 0）。
* 双版本矩阵：纵向门（≥ 10 FC2）、失败矩阵、重试（宿主任务账本按不等式对账）、取消（含旁观任务、不确定性、claimed window 与晚到写入的尽力复现）、确定性（完成顺序反转 + 非空性）、route ownership 与**值级内容来源七类反事实**（合同 §22.3 ①–⑦；故障代理含挂起 / 改写 `raw` 插件记录及其键 / 改写展示列 `field_sources` · `locked_fields` · `updated_at` / 结构超限响应，并兼任独立 POST 账本：按 `attempt_id` 记录、区分 forwarded / delivered，供 O2 / O3 与取消见证对账 (a)–(d) 使用）、孤儿安全并发（A / K / H、attempt 粒度 O2、`ORPHAN-M1`）、图片裁剪语义对照（E6-28）、取消 / 致命矩阵与取消见证对账、安全 canary（token 为 canary 的真实宿主）、不执行（文件系统树摘要）。
* 替身 / 真实宿主对账：把 S2 的核心场景（ALL_OK×10、一个失败条目、取消）同样在真实宿主上运行，两边语义投影必须一致。
* 可选：HOST-A-WIN / HOST-B-WIN（SC-01 / SC-02）；运行了才记录，没运行记 `UNVERIFIED`。
* `P6_C1_LIVE_SMOKE.json`：`--live` 尝试（合同 §25）；结果 `VERIFIED` / `UNVERIFIED_ENVIRONMENT` / `NOT_RUN`，**不得**默认写成 PASS。
* E6-21（全部 105 项 mutation 孪生）、E6-22（全量回归与基线对账）、E6-23（构件同一性）、E6-25（Python 3.11 最低 / 最新小版本、3.12、**3.13（正式验收项）**、3.14；缺哪个就明示 NOT_RUN，不作该版本的支持声明）、E6-26（证据 JSON 校验）、E6-27（HANDOFF）。

S3 退出条件：合同 §23 的 E6-01..E6-28 全部按合同第 23.2 节词汇（PASS / FAIL / NOT_RUN / UNVERIFIED / BLOCKED）给出状态：`NOT_RUN` / `UNVERIFIED` / `BLOCKED` 不得计为 PASS，必须进入 evidence gaps；E6-28 在真实宿主上实际触发裁剪之前为 `UNVERIFIED`（或把无法获得的项如实写入 evidence gaps，并且不扩大任何支持声明）；HANDOFF 候选完成；然后**停止，等待 C-level Independent Level 1 Review**。

---

## 5. 提交计划

```text
D0  docs(phase6): P6-C1 Design Candidate           本提交（docs-only；parent = Package Frozen Base）
——— Independent Design Review ——— PASS → Design Accepted Head ———
T0  test(p6): HG-1 rebind historical P5-C2 diff gates         （仅两个文件）
S1  feat(p6-s1): host boundary, secure client, structured mapping      （可多个 checkpoint commit）
S2  feat(p6-s2): batch integration facade, retry/cancel/concurrency    （可多个 checkpoint commit）
S3  test(p6-s3): real-host matrix, determinism, mutation, evidence     （可多个 checkpoint commit）
H   docs(p6): P6-C1 HANDOFF + evidence                                 （实现候选）
——— C-level Independent Level 1 Review ———
R1  统一 R1（若 FAIL；同根因 / 范围明确 / 无需新 authority）
F   纯状态 Final Closure（Governance v2 §11.1：与 Final Closure 合并，不为中间状态单独做 docs 循环）
```

* Developer 不得改写 Design Accepted Head 以前的历史。
* 每个 commit 必须通过范围门；任何一次让范围门红的 commit 都是缺陷。
* 不得夹带无关提交；设计提交 D0 必须是 **ONE docs-only commit**。

---

## 6. 评审计划（Risk C）

| 评审 | 时点 | 内容 |
|---|---|---|
| **Independent Design Review**（一次，已完成 → FAIL；Design-R1 / Design-R2 之后做增量 Closure Review；Design-R5 Candidate、Design-R5-R1 Candidate 与 Design-R5-R2 Candidate 均已被独立复核判 FAIL，Design-R5-R3 Candidate 与 Design-R5-R4 Candidate 亦均已被独立复核判 FAIL，Design-R5-R5 为 REVISION CANDIDATE — INDEPENDENT REVIEW REQUIRED；GOV-R5R3-CRED BLOCKED — SECURITY AUTHORITY）| S1 之前 | 三份文档一致性；合同第 30 节**完整范围 DR-01..DR-100**（R5-R5 追加 DR-96..DR-100：入口清单模块级 / 容器分类 / 账本写入所有权与循环不变量 / 轮次感知覆盖与清理路径 / k = 1 权威对照 / 状态一致性与预算闸门；R5-R4 追加 DR-88..DR-95：入口清单失败即关闭 / 字节码两侧复核与类型证明 / 覆盖口径 / 治理编号 / 旧门 Authority / 严格创建 202 / 严格 Metadata reader / 授权包与证据完整性；R5-R3 追加 DR-80..DR-87：规范入口模板 / 证据口径 / Metadata 来源 / 字段存在性 / 路径逃逸 / 致命记账 / GOV-R5R3-CRED / GOV-R5R3-EXC 与证据完整性；其中 DR-36..DR-63 为 Design-R5 追加：谓词 / 快照 / 乱序 / 取消结果 / 3.11 / 方案 A / 安全 F3·B1·B2·逐层所有权，DR-64..DR-69 为 Design-R5-R1 追加：严格类型 / H3·H4 / Z·W·InFlight / 序号空间 / 收集器守卫 / 取消与终态网络见证，DR-70..DR-79 为 Design-R5-R2 追加：状态与编号命名空间 / 边界入口证据与数据流守卫 / §10.5 概念表 / 封闭枚举与全域性 / Task·Metadata 命名空间 / O2-6 全量对账 / 跨记录事件唯一 / Amane 真实取消 schema / 送达 ≠ 已验证 / 严格 GET reader；不得删减 DR-36..DR-100；责任边界见合同第 30 节；DR-01..DR-35 含 HG-1 精确化、F-1、包位置、重试所有权拆分、宿主事实、取消三层模型与 S/T/C/R 正交组合、宿主库写入、值级内容来源（`raw`）、提交基数、整个包的异常 / 凭据边界、门面调用顺序、跨轮冲突、JSON O(B) 成本与上限、A / K / H 并发 oracle、安全边界、不执行隔离）；L6-01 独占 route 前提 |
| **C-level Independent Level 1 Review**（一次） | S3 之后 | 完整线性 diff、合同→实现→测试映射、全部证据与 mutation、安全不变量、真实宿主矩阵、evidence gaps |
| 统一 R1（必要时） | Level 1 FAIL 之后 | 同一根因 / 范围明确 / 不需要新 authority；一次闭合全部已知 findings 并检查直接回归 |
| Final Closure | Level 1（或 R1）PASS 之后 | 纯状态 docs；不单独再做 docs-only Review |

Finding authority 边界（Governance v2 §12.2）：Contract amendment、Plan scope amendment、新的安全设计、新的公共 API 裁决都**不得**混入普通 R1，必须先解决 authority。

---

## 7. Developer 纪律

1. **不得削弱或删除** CLOSED 测试；HG-1 之外不得改动任何 CLOSED 测试；不得 `skip` / `xfail` 新测试来“通过”。
2. 真实宿主证据不得由替身代替；替身永远带显式标签；缺少环境 → 如实 `NOT_RUN` / `UNVERIFIED`，不得写 PASS。
3. 凭据只用 canary 值；仓库中不得出现任何真实 token / cookie；测试宿主一律一次性、回环、临时目录。
4. 不触碰用户的 Amane 实例或数据目录；所有宿主产物都在临时目录。
5. 不得在生产代码里加入版本分支、feature detection、文本解析、日志、文件 / 环境访问（合同 §6.4、§12、§26）。
6. 每个 mutation 控制都必须带“未变异孪生”；只证明变异为红而没有孪生为绿的控制视为空洞。
7. 测试文件 basename 全局唯一；`tests/amane_batch/` 内不建 `__init__.py`；辅助模块以下划线开头。
8. 任何疑似需要 CLOSED production 修改的情形：**停止**并按合同 U6-1 上报 `AUTHORITY ESCALATION REQUIRED`，不得自行写进普通 P6。
9. 不询问 Owner 普通技术问题（命名、文件内部组织、fixture、测试结构、明显更安全的 fail-closed 默认）；只有业务裁决才暂停。

---

## 8. 环境前提（缺失则对应证据如实标 NOT_RUN / UNVERIFIED）

```text
项目解释器：Python ≥ 3.11（E6-25：3.11.0 与最新可用 3.11.x、3.12、**3.13**、3.14 各跑受影响测试；3.13 为正式运行时验收项，S3 若无该解释器则 NOT_RUN 且不作支持声明；不修改 pyproject.toml）；httpx 0.27.x（Core 既有依赖）
宿主解释器：Python 3.14.x（独立 venv，沿用 P5-C2 的 prepare_amane_hosts）
平台：Windows x64（SC-03 / SC-04）；回环端口；git；pip（仅用于准备宿主 venv，不是任何信任来源）
live smoke：需要公网（失败则 UNVERIFIED_ENVIRONMENT / NOT_RUN，不影响确定性门）
```

---

## 9. HANDOFF 要求（`docs/review/P6_C1_HANDOFF.md`）

必须包含：状态头（Risk C、Frozen Base、Design Accepted Head、各阶段 commit、branch）；合同 → 实现 → 测试映射（逐条款 / 不变量 / E6-xx）；完整 diff scope（含 HG-1 两个文件的逐行说明）；
基线与最终通过数对账；每个命令与原始输出摘要；真实宿主矩阵摘要（两个必需坐标）；mutation 控制清单与结果；live smoke 状态；**evidence gaps**；**known limitations（L6-xx）**；
Phase 7 输入（合同 §19.3）；明确声明：Production CLOSED 范围零 diff、未调用任何执行、无持久化。纯状态内容采用 Final Closure 合并（Governance v2 §11.1）。

---

## 10. 状态

```text
Phase 6                       : DESIGN CANDIDATE
P6-C1                         : DESIGN CANDIDATE — INDEPENDENT DESIGN REVIEW REQUIRED
Frozen Contract               : NOT YET ACCEPTED
Construction Plan             : NOT YET ACCEPTED
Design-R1                     : SUPERSEDED
Design-R2                     : SUPERSEDED BY DESIGN-R3 CANDIDATE
Design-R3                     : SUPERSEDED
Design-R4                     : SUPERSEDED BY DESIGN-R5 DRAFT（6ccf7d3；独立复核 FAIL）
Design-R5                     : COMMITTED REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（Reviewer C / G / x 均 FAIL；候选内容：致命异常 F3 = 确定性所有权清理 + 异常引用脱离，生产路径禁止 gc.get_referrers / sys._getframe / frame.clear；X-NARROW 仅用于独立载荷对照，四个植入凭据用例与 trace 注入 = OUT_OF_THREAT_MODEL — ADVERSARIAL_IN_PROCESS_ACCESS（B1 / B2）；Reviewer x 的 Findings Addendum（x-01..x-07）已交付，其修复项为 R5-R1-04..R5-R1-10，R5-02..R5-07 与其编号对应由 Governance 保留，均不得视为已关闭；本状态不得改写为 PASS）
R5 Candidate                  : 22a3fa4922c655cb5ce127ee2825b1678f4855db（已提交并推送的 R5 Review Candidate；不得改写 / amend / reset）
Design-R5-R1                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R1 Candidate d16a0a308a5488bde17a03b32b0cee65ba7d2343 是位于 R5 Candidate 之上的单个 docs-only 提交，已提交并推送；Reviewer G / C / x 独立复核 FAIL；不得改写 / amend / reset；该轮正式编号 R5-R1-01..R5-R1-10）
Design-R5-R2                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R2 Candidate 55144ba8fc7eef0df57c0639c04b6418a9595002 是位于 R5-R1 Candidate 之上的单个 docs-only 提交，已提交并推送；独立复核 FAIL（Reviewer C：R5-R2-03 仍 OPEN——MC1 嵌套 / 容器变异使入口扫描与数据流守卫假绿；Reviewer x：Metadata 来源见证与严格 GET reader 漏检）；不得改写 / amend / reset；该轮正式编号 R5-R2-01..R5-R2-11）
Design-R5-R3                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R3 Candidate aacbbf2764bc32c6d50ce3083cf38ad75c1a43ef 是位于 R5-R2 Candidate 之上的单个 docs-only 提交，已提交并推送；三位独立 Reviewer（C / x / G）均 FAIL，发现 R5-R4-01..R5-R4-07；不得改写 / amend / reset 该提交）
Design-R5-R4                  : REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL（R5-R4 Candidate ee9fc2a3bb4b53589d7cd102257109209e0fb71b 是位于 R5-R3 Candidate 之上的单个 docs-only 提交；独立复核 FAIL：Reviewer C——R5-R4-01 OPEN（NX1 模块级 `__getattr__`、NX2 模块级 dunder 函数、NX3 模块内命名空间、NX4 类上公共容器暴露 callable，使入口清单 `[M]` 假绿）、R5-R4-03 OPEN（MR4：清理循环第 4 轮及以后的账本写入使按键矩阵、提交区门与类型门假绿）；Reviewer G——G-R5-R4-G-01（状态文字过期）、G-R5-R4-G-02（S2N / S2C 的取消预算 0.12 s 超出合同范围）；Reviewer x——R5-R4-06 / R5-R4-07 PASS；R5-R4-02、R5-R4-04、R5-R4-05（Reviewer G 证据核验）、R5-R4-06、R5-R4-07 的闭合结论保持；不得改写 / amend / reset 该提交）
Design-R5-R5                  : REVISION CANDIDATE — INDEPENDENT REVIEW REQUIRED（R5-R5 Base = R5-R4 Candidate ee9fc2a3bb4b53589d7cd102257109209e0fb71b；Package Frozen Base 4189b9552d26b3cc5273e0ac09e46e5a3759121d；正式编号 R5-R5-01..R5-R5-05；GOV-R5R3-CRED = BLOCKED — SECURITY AUTHORITY（Reviewer C 意见为 ACCEPT NARROW LIMITATION — CONDITIONAL，不是豁免；其条件 M5（`[M]` 完整）**未满足**，须待 Reviewer C 对修复后的 `[M]` 门独立复核，设计者自检不得写成 PASS；授权包另附于证据包）；GOV-R5R3-EXC = RESOLVED — ORIGINAL P1/P2/P3 PRESERVED；HG-1 = ACCEPTED — NOT EXECUTED；S1 = NOT AUTHORIZED；Design Accepted Head = NOT ESTABLISHED；不是 Design Accepted，不是 CLOSED / PASS；本设计文档只描述稳定的阶段门与历史审查状态，实时 HEAD 与提交进度由 Governance Coordinator 裁决并记录在 HANDOFF / 审查报告中）
Design Accepted Head          : NOT ESTABLISHED
Implementation                : NOT STARTED
Production Modified           : NO
Tests Modified                : NO
Risk Class                    : C
Next                          : 由 Governance Coordinator 指派独立 Design Review；Design Accepted Head 建立之前禁止 Developer 开始 S1；HG-1 = ACCEPTED — NOT EXECUTED；S1 = NOT AUTHORIZED
```

唯一 authority 转换：独立 Design Review PASS → 该 Design Candidate SHA 成为 Design Accepted Head（Frozen Contract / Plan Head、Implementation Input）→ 才允许进入 S1。


### R5-R5 / RC-R55 定向施工门禁（未授权开始 S1）

1. 入口门须保留冻结34项入口及模板，不扩展白名单；运行 Reviewer C 原始 NY1～NY3 旧假绿/新 RED、旧 N/NX 回归与正常原型 GREEN，版本为3.11.0 / 3.12.10 / 3.14.7。M5 只能由 Reviewer C 独立确认，Designer 自检不满足它。
2. G 类按更正版15个 k=1义务验收：4动态、10逐点跳转等价（包含 Client._transport +2396）、1结构证明；另25项条件性范围证明和5项 k≥2保留原条件，不重启无关矩阵。H 类12个真实入口用独立 H9原始记录加 `_init` 两项及 `_expire` 补证；14个 RESUME3另按CPython逐版本源码核验。
3. 资源释放按合同 §10.5 GOV-P6C1-RL-01 — OPTION A，既有 Facade async with Fatal exit 和外层所有者 finally 都须关闭、弃用并释放自己拥有的对象；不得往 F3 内加入异步关闭。关闭后仍持有 Client 的 Request 保留状态必须披露。
4. 正式资源门在3.11.0 / 3.12.10 / 3.13.9 / 3.14.7分别测关闭前、关闭后仍持有、引用释放+循环运行+GC后三态，检查httpx/httpcore Request、Response/Stream、Authorization字符串/字节、连接、P6 tasks、Deadline timers和新增线程，并有隐藏Request RED。设计期所有者模型不替代真实Facade实现验收。
5. 保留Gate E全部既有检查及历史/WIP/正式候选各自坐标；缺口、崩溃、未触发、未运行不得计PASS。未经Governance授权，不形成正式候选、不提交推送、不开始S1。

GOV-R5R3-CRED = BLOCKED — SECURITY AUTHORITY；Design Accepted Head = NOT ESTABLISHED；HG-1 = ACCEPTED — NOT EXECUTED；S1 = NOT AUTHORIZED。
