# FFCC 1.0.0rc3 Owner 裁决与开发冻结记录（FFCC-RC3-CLOSURE-20261201）

* 日期：2026-12-01
* 基准提交：`9ece3eb37fece9f56f83443f896993efcac955bd`（分支 `claude/v1-final`）
* 本记录只登记 Owner 裁决、项目状态与交接信息；**不修改代码、不重新构建、不重新运行已完成的全量测试、不改动 rc2 / rc3 发布物**。

## 1. 最终状态

**READY-FOR-OWNER-VALIDATION / DEVELOPMENT-FROZEN**

* Owner 接受 FFCC 1.0.0rc3 技术交付。
* 不授权正式 V1.0 Release；不创建 Release；不合并 main。
* **F25（OD-6，Owner 生产试用）：PENDING**，不标记为 PASS。
* 不启动 rc4，不扩大 V1.0 功能范围。

## 2. Owner 裁决登记

| 编号 | 裁决 | 内容 |
|---|---|---|
| OD-1 | A | 接受 L6-31（凭据构造入口窗口）为**内部受控使用范围内**的已知局限 |
| OD-2 | A | 接受现有安全验证方法（有限 TCB + 封闭静态策略 + 运行时枚举 + 动态覆盖）及独立审核结论 |
| OD-3 | A | 不允许跨图片角色自动替代（缺 poster 时不以 thumb 代替） |
| OD-4 | A | 保持现有冻结番号识别语法（空格分隔形式不识别，安全失败、不移动） |
| OD-5 | A | 默认使用内置元数据引擎 |
| OD-6 | **PENDING** | 等待 Owner 实际生产验收（F25；清单见 `docs/user/F25_PRODUCTION_TRIAL_CHECKLIST.zh-CN.md`） |
| OD-7 | A | 保留现有保守历史测试方案（HG-1 只重绑上界、不删除历史测试函数） |
| OD-8 | B | 确认 rc3 已授权并完成的 test-only 修复（EL-021：`3dc3c11`、`90f7392`；HANDOFF 措辞未改） |
| OD-9 | A | 批准 R6.3 §1、R6.4 §1 两项设计变更 |
| OD-10 | A | 接受 L6-40（事件循环调度器帧）为**内部受控使用范围内**的已知局限 |
| OD-11 | B | 软件仅用于内部使用，暂不对外分发；不授权开源或商业分发 |
| OD-12 | A | 保留“仅补缺失文件 + 生成 `.nfo.ffcc-candidate` 候选稿”；不启用覆盖现有 NFO 或图片的功能 |
| OD-13 | A | 确认 rc3 范围门扩展符合 FFCC-RC3-20261130 的授权范围，**仅限已登记的目录、文件与（文件，提交）配对**；不构成未来任意扩大范围门的授权 |

### 2.1 风险接受的边界（Owner 原文要求）

* OD-1、OD-10 的风险接受**不等于技术风险已经消除**；它们仍是运行时局限，只是在内部受控使用范围内被接受。
* Amane 模式是可选模式，**默认不启用**（OD-5）。启用时使用受控凭据；禁止在报告、日志及共享诊断资料中暴露凭据。
* rc3 的 DPAPI token 加密只保护磁盘上的凭据文件，与 OD-1 / OD-10 描述的运行时窗口无关（EL-051）。

## 3. 已知残余与未验证事项

### 3.1 R3D-02（多实例锁不判断上级目录）

Owner 接受当前多实例锁的已知**使用限制**：

* 同一批媒体文件不得由多个 FFCC 实例同时整理或重刮。
* 重刮优先选择正式媒体库或其子目录（子目录会锁住整个媒体库）。
* 保留已有的不覆盖文件保护（所有写入均为不覆盖创建，冲突时以失败结束）。
* 现阶段不开发新的层级锁系统。

### 3.2 R3D2-01、R3D2-02

Owner 接受现有修复、回归测试及红孪生证据（`f2a4fd3`；`test_r3d2_02_*`；红孪生 M30 / M31）。
**历史事实保留：这两项 P3 在修复后未再次进行独立复核。** 不再为其单独启动审核。

### 3.3 历史未执行测试（保留真实状态，不视为 PASS，不自动豁免）

| 项 | 状态 |
|---|---|
| P6 k = 2 / k = 3 致命异常注入 | NOT_RUN |
| V-RELEASE | NOT_RUN |
| E6-10 / E6-24 / E6-28 | NOT_RUN |
| 未到达的异常注入检查点（V-FATAL，275 个） | NOT_REACHED（与 rc2 相同） |
| 真实磁盘写满、真实网络中断 | BLOCKED（本机无管理员权限） |
| 无 Python 的全新环境安装 | UNVERIFIED |
| Windows 10 及其他未验证兼容坐标 | UNVERIFIED（当前生产环境以 Windows 11 为主，不额外建设无关平台） |

本裁决允许候选版本进入**内部现场试用**；上述项目不视为 PASS，也不自动豁免原合同中的强制验收要求。
其中属于正式发布强制项目的，**保留其发布门禁属性**——正式 V1.0 Release 前须按当时的合同重新判断。

## 4. 开发冻结

自本记录起立即停止新增功能开发。禁止：启动 rc4；新增无明确生产需求的功能；重新开启 Phase 0—8 设计流程；
重新运行已经完成且无代码变更的全量测试；为消除非阻断性理论风险而无限整改；覆盖 rc2 或 rc3 已验证发布包；擅自操作真实媒体库；
合并 main 或创建正式 V1.0 Release。

冻结后允许的变更：项目管理、决策、状态及交接文档；以及 Owner 另行书面授权的事项（例如 F25 试用中发现的阻断问题，须先登记、再授权、再处理）。

## 5. 发布物保留核对（本次只读核对，2026-12-01）

| 发布物 | 位置 | 核对结果 |
|---|---|---|
| rc3 | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc3\FFCC-V1.0-Release\` | `FFCC-1.0.0rc3-win-x64.zip` SHA-256 `05abe7edefc799ccebf343e20b1e7dac0bf4384c3ce3704e4e9a5465c4571b1e`；`SHA256SUMS` 文件本身 SHA-256 `1c64308f6f3276c034d1a72aa1945f6f694eb9521cb9b42d79dc2ea92e2ad20e`，逐项核对 87/87 OK；未改动 |
| rc3 构建后证据 | `...\1.0.0rc3\verification\` | 安装循环两次的记录、rc2 构建前后指纹；未改动 |
| rc2（回归基准与回滚版本） | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc2\` | 全部 52 个文件与 rc3 构建前的指纹逐字节一致；`SHA256SUMS` 50/50 OK；包 SHA-256 `0285a2449197ebcc18345130439aa7c058886944429e65be9ebe4de7e45c6b1d` |

本裁决作为独立文档提交到仓库；**不修改**已经验证的 rc3 发布包及其 `SHA256SUMS`（包内的 `RC3_ACCEPTANCE_REPORT.md`、`V1_OWNER_DECISIONS.md` 等保持构建时的内容，
Owner 裁决以本文件与仓库中更新后的 `V1_OWNER_DECISIONS.md` 为准）。

## 6. 交接

| 项 | 位置 |
|---|---|
| 代码 | `https://github.com/fankunet-arch/ffcc`，分支 `claude/v1-final`；rc3 构建提交 `e423c96`；本记录之前的最终提交 `9ece3eb` |
| 验收 / 构建后核验 | `docs/review/RC3_ACCEPTANCE_REPORT.md`、`docs/review/RC3_POST_BUILD_VERIFICATION.md` |
| 独立审核 | `docs/review/RC3_INDEPENDENT_REVIEW.md`、`..._DELTA.md`、`..._DELTA2.md`；探针 `docs/acceptance/evidence/RC3_EVIDENCE/review_probes/` |
| 决策 | `docs/review/V1_OWNER_DECISIONS.md`（OD-1..OD-13 已按本卡登记） |
| 错误台账 / 经验 | `ERROR_LEDGER.md`（EL-001..EL-056 全部保留）、`LESSONS_LEARNED.md` |
| F25 清单 | `docs/user/F25_PRODUCTION_TRIAL_CHECKLIST.zh-CN.md` |
| 用户文档 | `docs/user/USER_GUIDE.zh-CN.md`、`INSTALL_UPGRADE_UNINSTALL.zh-CN.md`、`COMPATIBILITY_MATRIX.md`、`CHANGELOG.md` |

**下一步（由 Owner 发起）**：在有条件时按 F25 清单进行实际安装与试用。试用结果另行登记；正式 V1.0 Release 须 Owner 另行授权。
