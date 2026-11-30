# FFCC V1.0 最终验收报告（FFCC-FINAL-20261130）

```text
候选版本      : 1.0.0rc2（候选版本，不是正式 V1.0 Release）
冻结基线      : 4189b9552d26b3cc5273e0ac09e46e5a3759121d（P5-C2 关闭）
Design Head   : 2ee59f1（Phase 6 设计接受）；实施期勘误 R6.3 / R6.4（待 Owner / Design 签署 OD-9）
最终状态      : READY-FOR-OWNER-VALIDATION（条件：OD-1 / OD-6 / OD-9 签署；见 §1）
```

## 1. 状态判定

| 项 | 结果 |
|---|---|
| 开发（工作包 A–D） | 完成 |
| 技术验收 | 完成；全量回归 9175 passed / 41 skipped / 1 failed（基线即失败，EL-021）；未运行项见 §4 |
| 独立审核 G0 | PASS WITH CONDITIONS（条件已在 R6.2 处置） |
| 独立审核 G1（Phase 6） | 首轮 FAIL → delta PASS WITH CONDITIONS → delta2 **PASS WITH CONDITIONS**（无 P0–P2；剩余条件为 Owner 签署 OD-1 / OD-9 / OD-10；delta2 的两个 P3 已修复） |
| 独立审核 G2（Phase 7） | 首轮 FAIL → delta FAIL（我方修复引入 P1）→ delta2 / delta3 **PASS WITH CONDITIONS**（无 P0–P2；唯一条件“Phase 7 证据绑定提交”已完成；delta3 的两个 P3 已修复） |
| 独立审核 G3（Phase 8） | 首轮 FAIL → delta PASS WITH CONDITIONS → delta2 **PASS**（仅治理项 G3-02 待 Owner） |
| 阻断正式发布的 Owner 事项 | **OD-1**（凭据构造入口窗口 L6-31）、**OD-6**（F25 生产试用）、**OD-9**（设计变更 R6.3 §1 / R6.4） |
| 知情 / 不阻断的 Owner 事项 | OD-2..OD-5、OD-7、OD-8、OD-10（L6-40）、OD-11（本软件自身许可证） |

**判定**：开发、技术验收与独立审核已完成，独立审核无未关闭的 P0–P2；剩余为 Owner 签署与 Owner 现场生产试用（F25）。按合同第 13 节，状态为 **READY-FOR-OWNER-VALIDATION**——前提是 Owner 签署 OD-1 / OD-9（两者都有推荐方案与证据）；若 Owner 否决 OD-1，Amane 模式不能发布，状态退为 PARTIAL（内置模式不受影响）。

## 2. F01–F25

| 编号 | 验收项目 | 结果 | 证据 |
|---|---|---|---|
| F01 | 递归批量扫描 | PASS | P4 discovery（CLOSED）；`ffcc scan`；安装循环中文 / 西班牙文路径 |
| F02 | 脏文件名识别 | PASS（冻结语法） | Phase 1 冻结回归集；空格分隔番号不识别 = 冻结语法（OD-4） |
| F03 | 多来源配置 | PASS | `fc2db_net` / `javdb` / `av123`：GUI / CLI 启停；地址仅 CLI |
| F04 | 两个替代来源可用 | PASS | primary 50-ID：av123 44 / fc2db_net 28（`PHASE8_RC1_50ID/`） |
| F05 | 50-ID ≥ 90% | PASS 49/50 = 98% | 同上（提交 8bc0137，工作区干净；Core 自基线零 diff） |
| F06 | 字段级聚合 | PASS | Core field_sources；报告“字段来源”；P6 值级来源测试 |
| F07 | Amane 集成 | PASS（SC-03 / SC-04 源码宿主） | V-HOST 两宿主合计 43/43，在 90375cb 重跑（P6 包此后未改）；冻结桌面版批量集成 UNVERIFIED |
| F08 | 500 项 + 注入失败 | PASS | 内置：P4 G-500；Amane：`test_app_amane_scale.py`（受控宿主，4 类注入） |
| F09 | 异常隔离 | PASS | 同上；Phase 7 证据 |
| F10 | 只重试符合条件项 | PASS | `test_app_workflow`、`test_app_amane_scale` |
| F11 | NFO | PASS | P4（CLOSED） |
| F12 | 图片 | PASS（有局限） | 测试中获取 / 保存 / 关联正确；**当前可用来源不提供大封面**（OD-3） |
| F13 | 预览与执行一致 | PASS | P4 preflight；G2 确认 |
| F14 | 建目录 / 改名 / 移动 | PASS | `PHASE7_FS_SAFETY_EVIDENCE_RC2_20261130.jsonl`（绑定 867fe9c；真实 NTFS + 回环 SMB 跨卷） |
| F15 | 字幕无错误归属 | PASS（已知局限 G2-07） | 字幕测试；刻意构造的标记段文件名可误归属（P3） |
| F16 | 无静默覆盖 | PASS | Phase 7 证据；G2 全部实验无覆盖 |
| F17 | 无非预期源文件丢失 | PASS | 同上；中断回归（停止后未执行条目源文件完好） |
| F18 | 取消与中断不伪报完成 | PASS | G2 delta3：CLI 真实 Ctrl+C 1–4 次、GUI 4 种关窗 / 停止时机，提示之后 0 次移动；核验报告“附属文件未完成” |
| F19 | 凭据安全 | PASS（登记局限 L6-31 / L6-40，OD-1 / OD-10） | V-CANARY；V-FATAL 12 场景 6332 次触发 0 违例（仅 L6-31 一点 12 次）；expire_probe；事件循环静态策略 |
| F20 | 全新安装并启动 | PASS（本机） | 安装循环 20/20（经 install.cmd、Windows PowerShell 5.1、无 PYTHON* 变量）。未在没有 Python 的全新虚拟机上验证 |
| F21 | 升级 / 卸载不破坏用户数据 | PASS | 安装循环：配置 / 媒体树哈希不变；外来文件保护（G3-01） |
| F22 | 用户完成业务闭环 | PASS（自动化 + 冒烟） | CLI 子进程测试；GUI 冒烟；完整人工操作属于 F25 |
| F23 | 历史回归 | PASS（有基线遗留） | 9175 passed；1 个基线即失败（EL-021 / OD-8） |
| F24 | 独立审核关闭发布阻塞项 | PASS（技术） | G1 / G2 / G3 无未关闭 P0–P2；治理项待 Owner |
| F25 | 生产试用 | **待 Owner 安排**（OD-6） | — |

## 3. 主要证据（均在 `docs/acceptance/evidence/`，绑定代码提交）

| 证据 | 结果 |
|---|---|
| `P6_C1_V_FATAL_K1.json`（867fe9c，包干净） | 12 场景；6332 触发；0 违例；known 12（L6-31）；close_path 10；正向对照通过 |
| `..._REDTWIN_NO_SCRUB.json` / `..._REDTWIN_FACADE_EXIT.json` / `..._S12_CLIENT_CHECK*.json` | 红孪生 373 / 408 / 408（全部变红） |
| `P6_C1_HOST_MATRIX.json` | 真实宿主 43/43（90375cb） |
| `PHASE7_FS_SAFETY_EVIDENCE_RC2_20261130.jsonl` | 6 个真实文件系统场景（867fe9c） |
| `PHASE8_RC1_50ID/` | primary 50-ID 49/50 |
| `PHASE8_INSTALL_CYCLE_RC2_20261130.jsonl` | 20/20（a527ae5 干净构建）；最终发布物的构建后验证见发布目录旁的 `verification/` |

## 4. 未运行 / 未验证（不计为 PASS）

* P6：k = 2 / k = 3 致命注入、V-RELEASE 资源三态门、E6-10 / E6-24 / E6-28：NOT_RUN；冻结桌面坐标的批量集成：UNVERIFIED；V-FATAL 275 个未到达点（按 G1 报告 §5 分组处置，多为入口模板 / 只读辅助 / `__annotate__`）。
* 文件安全：磁盘写满、网络中断的真实触发：BLOCKED（需管理员；P4 errno 注入覆盖执行器）。
* 安装：无 Python 的全新虚拟机、Windows 10：UNVERIFIED。
* 已接受的局限：G1-09、G1-11、G2-07、G2D-04（库调用方须用 asyncio.run）、G2D-05 余项（extrafanart 不核验；同大小替换文件）、G3-13 余项（GUI 不能改来源地址 / 清 token）、G3D-03（伪造双记录）、G3D-05（字幕重试不写日志）、L6-31、L6-40。

## 5. 审核与修复轮次（摘要；详见 ERROR_LEDGER EL-022..EL-026 与各审核报告原文）

| 节点 | 轮次 | 关键结论 |
|---|---|---|
| G1 | FAIL → PWC → PWC | 3 个 P1（清理记录、V-FATAL 无法注入 RESUME、定时器回调泄漏）全部 CLOSED |
| G2 | FAIL → FAIL → PWC → PWC | 首轮 2 P1（中断）、delta 1 P1（我方修复引入：清理删除用户文件）全部 CLOSED |
| G3 | FAIL → PWC → PASS | 安装所有权 P1 CLOSED；许可证、可复现构建、证据绑定 CLOSED |

（PWC = PASS WITH CONDITIONS）
