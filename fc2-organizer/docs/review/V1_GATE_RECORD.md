# V1.0 门禁记录（FFCC-FINAL-20261130）

只记录门禁事实：被审坐标、审核者、结论、条件。审核者为独立审核代理（全新上下文、只读访问仓库、不参与开发），不是 Owner 历史上的 Reviewer C / G / x；Owner 可另行安排他们复核（见 `V1_OWNER_DECISIONS.md`）。

| 门 | 被审对象 | 结论 | 记录 |
|---|---|---|---|
| G0 | Design-R6 @ `88fbe1e` | **FAIL**（P1 6 / P2 7 / P3 2） | `G0_R6_INDEPENDENT_REVIEW.md` |
| G0 delta | Design-R6.1 @ `63efb31` | **PASS WITH CONDITIONS**（原 6 个 P1 全部 RESOLVED；新 P2 G0D-01..04 须在 G1 前修正并由 G1 核对；P3 G0D-05..08 在实施中落实） | `G0_R6_1_DELTA_REVIEW.md` |
| G0 条件 | Design-R6.2 勘误（本提交） | G0D-01..04 已按复核者给出的修复写入勘误；核对责任在 G1 | `docs/specifications/PHASE6_C1_DESIGN_R6_2_ERRATUM.md` |

## Design Accepted Head

```text
Design Accepted Head : 包含 PHASE6_C1_DESIGN_R6_2_ERRATUM.md 的提交（claude/v1-final；提交 SHA 见该提交之后的 git log，与本文件同一提交）
设计组成             : 原合同 + Design-R6 + Design-R6.1 + Design-R6.2（优先级依次升高）
S1                   : AUTHORIZED（自 Design Accepted Head 起）
HG-1                 : S1 第 0 步执行（原合同 §5.4）
GOV-R5R3-CRED        : ACCEPTED-LIMITATION — PENDING OWNER RATIFICATION（Owner 签署前不得发布 / G3）
M5                   : 显式 Authority 修订（R6 §3.2 + R6.1 §4 + R6.2 §4）；Owner 可选安排 Reviewer C 复核
```

## 后续门

| 门 | 范围 | 状态 |
|---|---|---|
| G1 | Phase 6 完整集成（含 G0D-01..04 核对、全部 V-* 门、真实宿主 SC-03 / SC-04） | 首轮 FAIL @8bc0137（`G1_P6_INDEPENDENT_REVIEW.md`）→ 修复 2c38f72 / 2eba642 / 62a3907 → delta 复核进行中（`G1_P6_DELTA_REVIEW.md`） |
| G2 | Phase 7 真实整理与文件安全 | 首轮 FAIL @8bc0137 → 修复 5296073 → delta FAIL @90375cb（`G2_P7_DELTA_REVIEW.md`：新 P1 G2D-01）→ 修复见 EL-025 → 第二轮 delta 待复核 |
| G3 | Phase 8 正式发布综合审核 | 首轮 FAIL @8bc0137 → 修复 5296073 / 90375cb → delta PASS WITH CONDITIONS @90375cb（`G3_P8_DELTA_REVIEW.md`；G3-02 治理项保持 OPEN）→ 条件项修复见 EL-025 → 第二轮 delta 待复核 |

Owner 签署（阻断正式发布）：OD-1、OD-6、OD-9——见 `V1_OWNER_DECISIONS.md`。
