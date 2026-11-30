# FFCC V1.0 最终验收报告（FFCC-FINAL-20261130）

```text
候选版本      : 1.0.0rc2（不是正式 V1.0 Release）
分支          : design/wp0-l1-r1-fix 之上的 v1-final 工作树（见 §6 提交链）
冻结基线      : 4189b9552d26b3cc5273e0ac09e46e5a3759121d（P5-C2 关闭）
Design Head   : 2ee59f1（Phase 6 设计接受；R6.3 / R6.4 为实施期勘误，待签署 OD-9）
总体状态      : 见 §1（本节随 delta 复核结果更新，不预先填写结论）
```

## 1. 总体状态

| 项 | 状态 |
|---|---|
| 开发（工作包 A–D） | 完成（rc2） |
| 技术验收（自测 + 门禁） | 完成；未运行项见 §4 |
| 独立审核 G0 | PASS WITH CONDITIONS（条件已在 R6.2 处置） |
| 独立审核 G1 / G2 / G3 首轮 | **FAIL / FAIL / FAIL**（报告原文已提交，问题已修复，见 ERROR_LEDGER EL-022..EL-024） |
| 独立审核 G1 / G2 / G3 delta | 见 §5（以复核报告为准） |
| Owner 签署（阻断发布） | OD-1（凭据入口窗口）、OD-6（F25 生产试用）、OD-9（R6.3 / R6.4 设计变更）——**待签署** |
| 最终状态 | 见报告末尾“状态判定” |

## 2. F01–F25

| 编号 | 验收项目 | 结果 | 证据 |
|---|---|---|---|
| F01 | 递归批量扫描 | PASS | P4 discovery（CLOSED）回归；`ffcc scan`；安装循环中文 / 西班牙文路径扫描 |
| F02 | 脏文件名识别 | PASS（冻结语法） | Phase 1 冻结回归集（全量回归）；空格分隔番号不识别 = 冻结语法（OD-4） |
| F03 | 多来源配置 | PASS | `fc2db_net` / `javdb` / `av123` 可在 GUI / CLI 启停、改地址（CLI） |
| F04 | 两个替代来源实际可用 | PASS | primary 50-ID：av123 44 / fc2db_net 28 获得番号与标题（`PHASE8_RC1_50ID/`） |
| F05 | 50-ID ≥ 90% | PASS 49/50 = 98% | 同上（提交 8bc0137，工作区干净；Core 自基线零 diff） |
| F06 | 字段级聚合 | PASS | Core field_sources（CLOSED 测试）；报告“字段来源”列；P6 值级来源测试 |
| F07 | Amane 集成 | PASS（坐标级：SC-03 / SC-04 源码宿主） | V-HOST（rc2 复跑，见 `P6_C1_HOST_MATRIX.json`）；冻结桌面版 SC-01 / SC-02 的批量集成 UNVERIFIED |
| F08 | 500 项批次 + 注入失败 | PASS | 内置：P4 G-500（CLOSED）；Amane：`tests/app_v1/test_app_amane_scale.py`（4 类注入，受控宿主） |
| F09 | 异常隔离 | PASS | 同上；P6 引擎测试；Phase 7 证据 |
| F10 | 失败重试只处理符合条件项 | PASS | `test_app_workflow`、`test_app_amane_scale`（重试集 ⊆ 首轮未成功） |
| F11 | NFO | PASS | P4（CLOSED）NFO 测试；端到端整理生成 NFO |
| F12 | 图片 | PASS（有局限） | 获取 / 保存 / 关联在测试中正确；**当前可用来源不提供大封面**（poster 0/50，thumb 30/50；OD-3） |
| F13 | 预览与执行一致 | PASS | P4 preflight；`test_app_workflow`；G2 确认 |
| F14 | 建目录 / 改名 / 移动 | PASS | `PHASE7_FS_SAFETY_EVIDENCE_20261130.jsonl`（真实 NTFS + 回环 SMB 跨卷） |
| F15 | 字幕无错误归属 | PASS（有已知局限 G2-07） | 字幕测试；刻意构造的标记段文件名可误归属（P3，记录） |
| F16 | 无静默覆盖 | PASS | Phase 7 证据；G2 全部实验无覆盖 |
| F17 | 无非预期源文件丢失 | PASS | 同上；中断测试（停止后未执行条目源文件完好） |
| F18 | 取消与中断不伪报完成 | 修复后 PASS（待 G2 delta） | `test_app_interruption.py`；审核者 E1 / E3 原脚本复跑 |
| F19 | 凭据安全 | PASS（有登记局限 L6-31，OD-1 待签署） | V-CANARY、V-FATAL（known_limitation_hits 仅凭据入口一处）、expire_probe、D-CRED-1..3 |
| F20 | 安装包全新安装并启动 | PASS（本机） | 安装循环 20/20（Windows PowerShell 5.1，经 install.cmd）；随附运行时与系统 Python 隔离（`._pth`）。**未在没有安装过 Python 的全新虚拟机上验证**（无此环境） |
| F21 | 升级与卸载不破坏用户数据 | PASS | 安装循环：配置 / 合成媒体树哈希不变；外来文件保护（G3-01 修复） |
| F22 | 用户完成业务闭环 | PASS（自动化 + 冒烟） | CLI 子进程测试；GUI 启动 / 退出冒烟；人工完整 GUI 操作属于 F25 |
| F23 | 历史回归 | PASS（有基线遗留） | 全量回归 9128 passed；1 个测试在冻结基线即失败（EL-021，OD-8） |
| F24 | 独立审核关闭发布阻塞项 | 待 delta 复核 | §5 |
| F25 | 生产试用 | **待 Owner 安排**（OD-6） | — |

## 3. 主要数字

* 全量回归（UTF-8 模式）：9128 passed / 41 skipped / 2 failed（1 个为 EL-020 已修复；1 个基线遗留 EL-021）。
* P6：`tests/amane_batch` 263 passed；V-HOST 两宿主合计 43 项；V-FATAL 见证据文件（11 个场景、RESUME 经 PY_START 注入、正向对照）。
* 应用层：`tests/app_v1` 35 passed（含 500 项 Amane 批次、中断回归、CLI / GUI 入口）。
* 安装：20/20；发布 zip 可复现。
* 来源：primary 50-ID 49/50。

## 4. 未运行 / 未验证（不得计为 PASS）

* P6：k = 2 / k = 3 致命注入（NOT_RUN）；V-RELEASE 资源三态门（NOT_RUN）；E6-10 溢出分段、E6-24 公网 live、E6-28 图片物化（NOT_RUN）；冻结桌面坐标的批量集成（UNVERIFIED）。
* 文件安全：磁盘写满、网络目录中断的真实触发（BLOCKED：需管理员权限；由 P4 errno 注入测试覆盖执行器行为）。
* 安装：没有安装过 Python 的全新虚拟机；Windows 10（UNVERIFIED）。
* 已知局限：G1-09（aggregate 中关闭 client 属误用路径）、G1-11（EL-020 修复依赖默认执行顺序）、G2-07（字幕标记段）、G3-09（部分第三方许可证只给出地址）、G3-13（GUI 不能改来源地址 / 清 token，可用 CLI）。

## 5. 独立审核

| 节点 | 首轮 | 修复 | delta 复核 |
|---|---|---|---|
| G0 | PASS WITH CONDITIONS | R6.2 | 已关闭 |
| G1 | FAIL（3 P1 / 3 P2 / 5 P3） | 2c38f72、2eba642、62a3907 | 待定 |
| G2 | FAIL（2 P1 / 4 P2 / 6 P3） | 5296073 | 待定 |
| G3 | FAIL（1 P0 治理 / 1 P1 / 10 P2 / 4 P3） | 5296073、90375cb | 待定 |

## 6. 提交链（关键）

`4189b95`（基线）→ … → `2ee59f1`（Design Accepted Head）→ … → `8bc0137`（rc1 审核对象）→ `846bdc5`（审核报告与证据）→
`2c38f72` / `2eba642` / `62a3907`（G1 修复）→ `5296073`（G2 / G3 应用层修复）→ `90375cb`（发布物修复，rc2）→ 之后的证据 / 文档提交。
