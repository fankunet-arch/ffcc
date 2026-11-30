# V1.0 最终合同 — 工作包 A1 恢复清单

合同：`FFCC-FINAL-20261130`；日期：2026-11-30；执行分支：`claude/v1-final`（自 `8013e7d` 建立）。

## 1. 基线核实

| 项 | 结果 |
|---|---|
| GitHub `fankunet-arch/ffcc` 最新提交 | `origin/wip/p6-c1-r5-r5-checkpoint` = `8013e7d9e51c28cfde041977744e87c5d6b19dba`（2026-10-29），无更新的分支 / 提交（`git fetch --all --prune` 后按提交时间排序核对） |
| P6 R5-R4 候选 | `ee9fc2a3bb4b53589d7cd102257109209e0fb71b`（`origin/claude/phase6-c1-amane-batch-integration`） |
| 较旧分支 | `origin/claude/phase6-c1-amane-batch-integration-r2` = `5730ed0`（2026-10-10，已被 R3 之后的候选取代，不使用） |
| P5-C2 Final Closure / Technical Acceptance | `4189b95` / `1ef2324`（本地与远端一致） |
| 本地未提交成果 | `.claude/worktrees/p6-c1`（`8013e7d`）有三份文档的 R5-R5 本地修改（+48 / −2 行）；已原样复制到 `claude/v1-final` 并随首个提交入库（来源：Codex R5-R5 轮次，见其报告“三份既有仓库文档本地修改保持”） |
| R5-R5 证据 | `C:\Claude\Projects\Codex\2026-10-29\p6-c1-design-r5-r5-new\outputs\`（1076 文件 / 约 25.4 MB；含 `P6-C1_SECURITY_AUTHORITY_DECISION_SUMMARY.md`、`P6-C1_M5_SECURITY_ARCHITECTURE_DECISION.md`、`P6-C1_R5-R5_FINAL_CONVERGENCE_DECISION_REPORT.md`、`SHA256SUMS.txt`） |
| 历史宿主环境 | `C:\Claude\Projects\UserProjects\ffcc-c2-work`：Amane v0.15.0 / v0.18.0 源码树与冻结桌面包仍在；原 venv 绑定已不存在的 `C:\Users\Ctg`（EL-002），已重建 `venv2-v0.15.0` / `venv2-v0.18.0` / `venv-ffcc-dev` |

## 2. 可直接继承的成果

| 成果 | 依据 | 处置 |
|---|---|---|
| Phase 0–3 Core（号码规范化、多来源聚合、批量调度、弹性、资源控制） | CLOSED | 直接继承，不重做 |
| Phase 4 组织器全部子包（发现 → 计划 → 发布 → NFO → 图片 → 物化 → 执行 → 编排 → 诊断） | P4-C10 CLOSED | 直接继承；Phase 7 复用其安全执行器 |
| Phase 5 Amane 插件 `ffcc.fc2-metadata` + 兼容 / 发布机制 | P5-C2 CLOSED | 直接继承；真实宿主准备工具只读复用 |
| P6 合同中的行为条款（宿主表面 H1、核查 H2、差异白名单、客户端安全、生命周期、取消、映射、失败映射、重试、并发、API） | 多轮独立审查已闭合的条款 | 继承（Design-R6 §1） |
| 既有测试 8387 项 | 本机基线回归通过 | 继承；11 FAIL + 1 收集错误见 EL-003..EL-005 |

## 3. 仍需修复 / 完成的事项

| 事项 | 去向 |
|---|---|
| R5-R5-01..05、GOV-R5R3-CRED、HG-1、RC-M5-01、Gate E | Design-R6 修订（`docs/specifications/PHASE6_C1_DESIGN_R6_REVISION.md` 附录 A）→ G0 |
| 基线测试在 Python 3.14 / 本机上的 12 项红 | EL-003 / EL-004 / EL-005（测试夹具修复） |
| P6 实现（`src/fc2_amane_batch/`）与真实宿主验收 | 工作包 B（G0 之后） |
| 真实文件整理流程、文件安全矩阵 | 工作包 C |
| 用户入口、来源实测、安装 / 升级 / 卸载、兼容矩阵、发布 | 工作包 D |

## 4. 基线回归（工作包 A 开始时）

```text
解释器   : CPython 3.14.10 (tags/v3.14.10:b703b2c) Windows x64
依赖     : httpx 0.27.2 / httpcore 1.0.9 / anyio 4.16.0 / h11 0.16.0 / sniffio 1.3.1 / pytest 9.2.0
命令     : python -m pytest -q -p no:cacheprovider --ignore=tests/amane_compat --continue-on-collection-errors
结果     : 11 failed, 8387 passed, 41 skipped, 1 error in 386.41s
红项根因 : EL-003（9 FAIL + 1 收集错误；初版误记 10 + 1，G0-13 更正）、EL-004（1）、EL-005（1）——均为测试 / 环境问题，生产行为评估见台账
未运行   : tests/amane_compat（需要真实宿主；在 B3 中执行）
```
