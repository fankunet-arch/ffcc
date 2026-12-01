# FFCC 1.0.0rc3 功能验收报告（FFCC-RC3-20261130）

* 状态判定：见第 6 节。**F25（Owner 生产试用）未执行，不标记为 PASS；不是正式 V1.0 Release。**
* 代码：分支 `claude/v1-final`；rc2 基线 `f4b1524`（保留）；rc3 最终提交见第 5 节。
* 本报告只记录实际执行并有证据的结果；未执行的项目标为 NOT_RUN / BLOCKED / UNVERIFIED，不计为 PASS。

## 1. 工作包完成情况

| 工作包 | 内容 | 结果 | 依据 |
|---|---|---|---|
| A 功能复查 | 逐模块复查、复现、定级 | 完成：P1 ×3（EL-028 / EL-039 / EL-043）、P2 ×13、P3 ×4，无 P0 | `RC3_FUNCTIONAL_REVIEW.md`；rc2 上 14/14 复现测试失败 |
| B 文件安全与业务正确性 | B01–B05 | 已修复 | `tests/app_rc3/`；红孪生 M01–M08、M12、M13 |
| C 批量重刮 | 扫描 / 四种模式 / 文件保护 / 跳过已完整 | 已实现（覆盖既有附属文件未授权：OD-12） | `test_rc3_rescrape.py`；红孪生 M09 / M10 |
| D 来源管理与质量 | D01 管理入口、D02 分类与熔断、D03 未改来源代码、D04 图片缺口区分 | 完成 | `test_rc3_sources.py`；真实低频探测 |
| E 批量效率与操作 | E01–E04 | 完成 | `test_rc3_gui_flows.py`；GUI 基准 |
| F 历史问题 | F01 EL-021、F02 EL-027、F03 番号、F04 DPAPI、F05 历史未测项 | F01–F04 完成；F05 见第 4 节 | ERROR_LEDGER EL-021 / EL-027 更新、EL-044、EL-051 |
| G 生产场景 | T01–T28；10 / 50 / 500 / 5000；性能 | 见第 2、3 节 | `RC3_PERFORMANCE_REPORT.md` |

## 2. 场景 T01–T28

| 编号 | 场景 | 结果 | 证据 |
|---|---|---|---|
| T01 | 首次安装及启动 | 见第 5 节安装循环 | `RC3_INSTALL_CYCLE.jsonl`（fresh-install / cli-version / GUI 启动） |
| T02 | 中文、西班牙文及混合路径 | PASS | 规模基准（`下载/批次N/España ñN`）；`test_full_loop_*`；截图；安装循环（中文 / 西班牙文用户数据路径） |
| T03 | 多层目录递归扫描 | PASS | 规模基准（三层）；`test_e01_scan_runs_in_the_background_*` |
| T04 | 复杂文件名识别 | PASS（空格分隔不识别：OD-4） | 番号样本 21/24（3 个均为空格分隔）、误识别 1/13 → 已排除（EL-044） |
| T05 | 多来源元数据获取 | PASS | P3 / P4 验收测试（未改）；`test_full_loop_*` 字段来源 |
| T06 | 所有来源失败 | PASS | `test_b05_*`、`test_c_metadata_failure_*`、规模基准（2% 注入） |
| T07 | 部分来源失败 | PASS | `test_d02_a_permanently_blocked_source_*`（javdb 全部 BLOCKED，200 项全部取得元数据，javdb 请求 < 50） |
| T08 | 字段聚合及错误番号拒绝 | PASS（未改代码，沿用 P3 验收） | P3 聚合 / 发布边界测试在全量回归中通过 |
| T09 | NFO 与图片生成 | PASS | `test_full_loop_*`；`test_b04_*`（来源未提供 vs 下载失败） |
| T10 | 更改目录及旧预览失效 | PASS | `test_b01_changing_the_library_*`、`test_b01_settings_change_*`、`test_b01_old_preview_rows_*` |
| T11 | 新预览失败后禁止执行旧任务 | PASS | `test_b01_failed_new_preview_*`、`test_b01_failed_re_preview_of_the_same_directories_*` |
| T12 | 同盘整理 | PASS | 全部 Lab 测试；规模基准 |
| T13 | 跨盘整理 | PASS（回环 SMB，真实 EXDEV） | `test_c2_cross_volume_*`、`test_c2_hard_kill_during_cross_volume_copy_*`（在全量回归中运行）；真实第二块磁盘：本机没有 |
| T14 | 目标文件已存在 | PASS | `test_c2_existing_target_is_never_overwritten`；重刮 `test_c03_a_file_created_after_the_scan_*` |
| T15 | 同大小文件替换 | PASS | `test_b03_same_size_replacement_*`；`test_subtitle_changed_after_preview_*` |
| T16 | 字幕归属及重试歧义 | PASS | `test_b02_*`、`test_ambiguous_and_prefix_subtitles_*` |
| T17 | 用户取消及窗口关闭 | PASS | `test_g2_02_*`、`test_e03_stop_during_metadata_*`、`test_b04_cancelled_*`、GUI 关窗逻辑（整理中等待当前条目） |
| T18 | 中断恢复及清理保护 | PASS | `test_c2_hard_kill_*`、`test_b03_*`（junction、损坏记录、放弃的会话记录）、`test_g2d_01_*` |
| T19 | 多实例任务冲突 | PASS | `test_c_rescrape_is_mutually_exclusive_*`；锁机制红孪生 M08 |
| T20 | 已入库作品批量重刮 | PASS（合成媒体库） | `test_rc3_rescrape.py`（11）、GUI / CLI 各 1 |
| T21 | 仅补充缺失的附属文件 | PASS | `test_c02_missing_mode_*`（已有文件字节与修改时间不变）、`test_c02_nfo_only_and_images_only_modes` |
| T22 | 失败项重试 | PASS | `test_failed_film_keeps_its_subtitle_in_place_and_is_retried_alone`、`test_b05_mixed_*` |
| T23 | 所有条目均失败后的重试 | PASS | `test_b05_retry_from_a_preview_without_ready_items_*`、CLI 版本 |
| T24 | 报告及批量统计一致性 | PASS | `test_b04_statuses_are_consistent_across_rows_csv_json_and_journal` |
| T25 | 来源配置及连通性测试 | PASS | `test_d01_*`（GUI / CLI）；真实低频探测 |
| T26 | 升级及配置保留 | 见第 5 节 | 安装循环：真实 rc2 发布物 → rc3 升级 |
| T27 | 卸载及用户数据保护 | 见第 5 节 | 安装循环：卸载后配置目录与“媒体库”哈希不变 |
| T28 | 发布物完整性 | 见第 5 节 | SHA256SUMS 核对；构建器证据校验（EL-050） |

## 3. 批量规模（详见 `RC3_PERFORMANCE_REPORT.md`）

| 规模 | rc3 结果 |
|---|---|
| 10 / 50 / 500 | 与 rc2 相同耗时与内存（±3%）；失败隔离正确 |
| 5000 | 5 批完成，26 s，峰值 87 MB；rc2 整批失败（EL-043） |
| GUI | 扫描 5000 个文件界面最大停顿 44 ms（rc2 348 ms）；预览 1000 项最大停顿约 100 ms |

## 4. F05 历史未执行测试

| 项 | rc3 状态 | 对发布的影响 |
|---|---|---|
| P6 k = 2 / k = 3 致命注入、V-RELEASE、E6-10 / E6-24 / E6-28 | NOT_RUN（与 rc2 相同）。rc3 对 `fc2_amane_batch` 零改动，rc2 的 V-FATAL k = 1 证据仍绑定当前代码 | Amane 模式的残余风险与 rc2 相同；内置模式不受影响；与 OD-1 / OD-10 一并由 Owner 决定 |
| V-FATAL 未到达检查点（275 个） | 与 rc2 相同（代码未改） | 同上 |
| 真实磁盘写满 / 网络中断 | BLOCKED（本机无管理员权限，无法建立小卷或停止网络）；P4 errno 注入测试覆盖执行器 | 写满 / 断网下的行为依赖 P4 测试推断；F25 生产试用时请留意 |
| 无 Python 的全新环境安装 | UNVERIFIED（没有虚拟机）；安装循环去除了全部 `PYTHON*` 变量并使用随附运行时 | 首次安装请在 F25 中确认 |
| Windows 10、冻结桌面版 Amane 批量集成、其它兼容坐标 | UNVERIFIED（与 rc2 相同） | 见兼容矩阵 |

## 5. 回归、审核、构建与安装（最终值）

### 5.1 全量回归（干净独立检出，运行期间不改动工作区；`-p no:cacheprovider`）

| 提交 | 模式 | 结果 | 说明 |
|---|---|---|---|
| `f4b1524`（rc2 基线） | UTF-8 | 9175 passed / 41 skipped / **1 failed** | 与 rc2 记录一致；失败为 EL-021 ①（历史遗留） |
| `90f7392`（审核前） | UTF-8 / 普通 | 9240 passed / 41 skipped / 3 failed | P6 范围门不认识 rc3 授权面 → EL-052 |
| `b3671d0`（独立审核修复） | UTF-8 / 普通 | 9268 passed / 41 skipped / 0 failed（两种模式相同） | |
| `539db18`（增量复核修复） | UTF-8 | 9274 passed / 41 skipped / 0 failed | 普通模式结果见构建后核验 |
| 构建提交 | UTF-8 / 普通 | 见 `RC3_POST_BUILD_VERIFICATION.md`（构建后在同一提交上运行，不在发布包内） | |

41 个 skipped 与 rc2 相同（平台 / 环境条件跳过，无 xfail；EL-021 修复没有使用 skip / xfail，也没有删除断言）。

### 5.2 红孪生（安全门禁与新增判断的有效性）

`tools/rc3_mutation_check.py`：M01–M31 共 31 个，**31/31 有效**（正确代码通过、植入缺陷后对应测试失败）；证据 `RC3_EVIDENCE/RC3_RED_TWINS.jsonl`。
审核者另行植错：首轮 12 个（11 个变红，X10 为纵深防御、正常布局触发不到）；确认复核 3 个反向变异，全部被抓到。

### 5.3 独立审核（同一独立审核代理，三轮；只读，不联网，不改开发者工作区）

| 轮次 | 审核对象 | 结论 | 发现 | 处置 |
|---|---|---|---|---|
| 完整审核 `RC3_INDEPENDENT_REVIEW.md` | `929a713` | PASS WITH CONDITIONS | 0 P0 / 0 P1 / 2 P2 / 11 P3（R3-01..13） | `b3671d0` 修复（EL-053） |
| 增量复核 `RC3_INDEPENDENT_REVIEW_DELTA.md` | `b3671d0` | PASS WITH CONDITIONS | 11 项关闭、2 项部分关闭；新 6 个 P3（R3D-01..06） | `539db18`：R3D-01/03/04/05/06 修复；R3D-02 为已知残余（文档）；EL-052 扩展列为 OD-13（EL-054） |
| 确认复核 `RC3_INDEPENDENT_REVIEW_DELTA2.md` | `539db18` | **PASS** | 新 2 个 P3（R3D2-01 测试夹具、R3D2-02 对话框反馈） | `f2a4fd3` 修复，测试 + 红孪生 M30 / M31（EL-055）；这两项 P3（一项仅测试夹具、一项界面文字，均不涉及文件安全）**未再送独立复核** |

审核者的探针与原始输出随版本收录于 `RC3_EVIDENCE/review_probes/`（含 `delta/`、`delta2/`）；首轮 13 个缺陷探针在修复后全部失败（缺陷消失），10 个安全确认探针仍通过。

### 5.4 构建、完整性与安装

构建器 `tools/build_v1_release.py`（干净工作树、CPython 3.14.10 随附运行时；不覆盖 rc2 目录）。发布包 SHA-256、文件数、指纹核对、
SHA256SUMS 核对，以及安装循环（全新安装 / **真实 rc2 发布物 → rc3 升级** / 卸载，`RC3_INSTALL_CYCLE.jsonl`）均在构建之后产生，
记录在 `RC3_POST_BUILD_VERIFICATION.md`（仓库内，构建提交之后的证据提交；不在发布包内，避免“包内记录包自身哈希”的循环）。

### 5.5 截图

`RC3_EVIDENCE/screenshots/`：在构建前代码上实际运行的 `OrganizerApp` 窗口（标题 `FC2 Organizer 1.0.0rc3`），合成媒体文件 + 脚本化来源，
不联网、不碰真实媒体库：扫描、预览、整理结果（含部分成功 / 失败 / 阻塞 / 未识别）、批量重刮扫描与结果、设置 / 来源管理。说明见 `SCREENSHOTS.json`。

## 6. 状态判定

**技术状态：READY-FOR-OWNER-VALIDATION**（以构建后核验全部通过为前提，见 `RC3_POST_BUILD_VERIFICATION.md`）。

* 不是正式 V1.0 Release。**F25（Owner 生产试用 / OD-6）未执行，不标记为 PASS。**
* 待 Owner 签署 / 确认（未自动视为已解决或已接受）：OD-1、OD-10（Amane 模式凭据局限；token 已改为 DPAPI 加密保存，**不因此视为已解决**）、
  OD-9（设计变更签署）、OD-11（本软件许可证）、OD-13（P6 范围门 rc3 扩展）、OD-12（覆盖既有附属文件能力，rc3 未启用）、
  OD-2 / 3 / 4 / 5 / 7（建议值见 `V1_OWNER_DECISIONS.md`）；OD-8 已按 rc3 合同 F01 以 test-only 方式执行。
* 已知残余（未经 Owner 接受，**不是** ACCEPTED-LIMITATION）：R3D-02 多实例锁不判断上级目录（用户手册已说明）；第 4 节 F05 中 NOT_RUN / BLOCKED / UNVERIFIED 各项。
* 如构建后核验任何一项失败，本判定改为 PARTIAL，并在 `RC3_POST_BUILD_VERIFICATION.md` 中如实记录。
