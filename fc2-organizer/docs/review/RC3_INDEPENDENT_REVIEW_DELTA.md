# FFCC 1.0.0rc3 独立增量复核（Delta Review）

- 复核对象：`b3671d0`（分支 `claude/v1-final`）；上一轮审核对象 `929a713`（报告 `RC3_INDEPENDENT_REVIEW.md`）
- 区间 `929a713..b3671d0` 共 3 个提交：`90f7392`（EL-021 ② test-only 修复与文档 / 证据）、`787a230`（文档、构建器带上 rc3 报告）、`b3671d0`（R3-01..R3-13 修复、范围门 EL-052、红孪生 M14–M23）。代码改动只在 `src/fc2_organizer_app/`、`tools/`、`tests/app_rc3/`、`tests/amane_batch/test_amane_batch_scope_gate.py`、`tests/amane_adapter/test_amane_missing_core.py`；核心包 `fc2_metadata_core` / `fc2_organizer` / `adapters/amane` 零 diff（已核对 `git diff --stat`）。
- 复核检出：`C:\Users\ctgVD\.claude\jobs\fd04f65b\tmp\review-b3671d0`（`git worktree add --detach`，只读使用）。未修改开发者工作区，未提交 / 推送，未触碰 ffcc-release，未联网，未跑全量回归。
- 探针：上一轮 `...\review\probes\*.py`；本轮新增 `...\review\probes\delta\probe_r3d_delta.py`
- **结论：PASS WITH CONDITIONS**（R3-01..R3-13 中 11 项 CLOSED、2 项 PARTIAL；新发现 0 个 P0 / P1 / P2，5 个 P3）

---

## 1. 实际运行的命令与结果

均在 `review-b3671d0\fc2-organizer` 目录、`PYTHONUTF8=1`、Python = `ffcc-c2-work\venv-ffcc-dev\Scripts\python.exe` 下执行（需要 git 的测试把 `C:\LocalAI\A02\runtime\git\cmd` 加入 PATH）。

| # | 命令 | 结果 |
|---|------|------|
| 1 | `python -m pytest -q tests/app_rc3 tests/amane_batch/test_amane_batch_scope_gate.py tests/amane_adapter/test_amane_missing_core.py` | **118 passed**（22.2 s），其中包括新增的 `test_rc3_review_fixes.py` 与 `test_el052_*` |
| 2 | 复跑上一轮全部探针（7 个文件，23 个用例）：`python -m pytest -c pyproject.toml --rootdir . <probes>\probe_r3_*.py --tb=line` | **13 failed / 10 passed**，与开发者所述一致：13 个“缺陷存在”断言现在失败（= 缺陷现象消失），10 个“安全确认”用例仍通过（重刮 S1 文件安全、锁 L1/L2、日志身份 2 个、DPAPI 4 个、字幕重试子集 1 个）。另有 1 条 `PytestUnraisableExceptionWarning`（`tkinter.Variable.__del__` 在非主线程被回收：“main thread is not in main loop”），只在多个 GUI 用例连续运行时出现，单文件运行不出现，属测试进程内多次创建 / 销毁 Tk 根窗口造成的垃圾回收现象，不是产品缺陷 |
| 3 | `python tools/rc3_mutation_check.py --out <delta>\dev_red_twins.jsonl` | **23/23 red twins effective**（M01–M23 全部“正确实现绿、植错红”） |
| 4 | `python <probes>\reviewer_mutations.py .`（上一轮的 12 个审核者红孪生，tests/app_rc3 + tests/app_v1，基线 126 passed） | 11 个变红；X10 全绿（纵深防御）；上一轮无守护的 X01 X02 X03 X07 X09 X11 现在全部变红——见第 4 节 |
| 5 | `python -m pytest -c pyproject.toml --rootdir . <probes>\delta\probe_r3d_delta.py -s` | 4 passed（D1/D2/D3 = 残余 / 新发现复现成功；P1 = R3-01 恢复路径端到端确认有效） |
| 6 | 核对开发者随版本收录的审核报告与探针：`docs/review/RC3_INDEPENDENT_REVIEW.md`、`evidence/RC3_EVIDENCE/review_probes/*` 与审核者原件逐个 `diff --strip-trailing-cr` | 全部一致（只有 CRLF 差异），未被改写 |

---

## 2. 逐条复核 R3-01..R3-13

| 编号 | 级别 | 判定 | 证据 |
|------|------|------|------|
| R3-01 | P2 | **CLOSED** | `PreviewRound.consumed`；`execute` / `skip_execution` 在写日志之前拒绝已消费的轮次（`workflow.py:251-260, 318-320, 362-370`）；P4 拒绝时日志以 `aborted_before_start` 结束（state=finished，不再残留 started）；GUI 的 `phase="retry"`，在失败 / 停止时 `_restore_result(previous)`（`gui.py:302-308, 348-361`）。上一轮两个探针都已失败（缺陷消失）；新探针 `delta::test_p1_*` 端到端确认：重试失败 → 显示之前的结果（整理不可用、重试可用）→ 故障排除后再次重试 → 整理 → 2 个 SUCCESS，日志只有 `finished`。M14 守护。残余见 R3D-05（只是文字） |
| R3-02 | P2 | **CLOSED** | `rescrape.py:169` 改为“目录存在（即使为空）即视为已有”。`probe_r3_rescrape::test_s2/s3` 现在失败（不再判缺失、不再联网）；S1 文件安全探针仍通过。M15 守护。`_nonempty_dir` 已无调用者（死代码，可删） |
| R3-03 | P3 | **PARTIAL** | 已修：锁键用 `realpath`（junction 别名互斥，L3 前半与 M08/新测试确认）；锁目录改为 `%LOCALAPPDATA%\FFCC-locks`（不同 TEMP 互斥，L4 探针现在得到 BusyError）；扫描目录在媒体库之内时，重刮提升为锁整个媒体库（GUI 用界面上的媒体库、CLI 用配置中的 `library_root`）。未修：锁原语本身不判断父子包含，见 R3D-02 |
| R3-04 | P3 | **CLOSED** | `journal._locked()` 在补完字幕 / 清理期间持有记录中的媒体库锁；持锁时返回中文拒绝说明，不做任何操作（`probe_r3_locks::test_l5` 现在失败；M22 守护）。与 R3-05 的交互见 R3D-01 |
| R3-05 | P3 | **PARTIAL** | 只对可读记录逐个执行，抛异常的记录不标记（`probe_r3_misc::test_m1` 现在失败，新测试守护）。但“以说明文字返回的拒绝”（R3-04 新增的“另一进程正在写入”）不算失败，随后仍被标记为已核验，见 R3D-01 |
| R3-06 | P3 | **CLOSED（有残余 P3）** | 同一对话框内进行中的测试不重复（`test_m2` 现在失败）；轮询改挂到主窗口，对话框关闭后结果仍被记录（新测试守护）。残余：关闭后重新打开对话框可再发一次，见 R3D-03 |
| R3-07 | P3 | **CLOSED** | `status_counts` 在有 READY 行时加入 READY（`test_m3` 现在失败；`test_r3_07_08` 守护）。结果报告不受影响（READY 只出现在预览行） |
| R3-08 | P3 | **CLOSED** | `companion_notes` 进入 `PreviewRound` / `RunResult` / `merge`，写进预览行与结果行的“资料缺口”（`test_m4` 现在失败；`test_r3_07_08` 守护） |
| R3-09 | P3 | **CLOSED（有残余 P3）** | 设置变化后拒绝重试并说明原因；重试预览阶段改目录时回到之前的结果，不再静默丢弃（`test_m5` 现在失败；两个新测试守护）。残余：设置变化也挡住了与设置无关的“字幕重试”，见 R3D-04 |
| R3-10 | P3 | **CLOSED** | 主语言部分必须是 ISO 639-1 或列出的三字母代码（`probe_r3_companions::test_edges` 现在失败：`c.cut.srt` 不再归属；M23 守护）。小瑕疵：列表中的 `big5` 不可能匹配 `[a-z]{2,3}` 的主语言组（死条目，无害） |
| R3-11 | P3 | **CLOSED** | 新增测试覆盖 target_real、target_identity（不依赖 source_identity）、`abandon()`、源身份、全部 CSV 公式前缀、“最长主名不在本批”；红孪生 M16–M21 守护；审核者红孪生 X01/X02/X03/X07/X09/X11 现在都变红（第 4 节） |
| R3-12 | P3 | **CLOSED** | 目录输入框改变后“处理”被拒绝，要求重新扫描；确认框显示目录（`gui.py:918-920, 934`；新测试守护） |
| R3-13 | P3 | **CLOSED** | `return 2 if 2 in codes else 0`（`cli.py:250-251`；新测试守护） |

---

## 3. 新发现

### R3D-01（P3）R3-04 × R3-05：恢复动作因“另一进程正在写入”被拒绝后，“标记已核验”仍把该记录标为 reviewed

- 位置：`src/fc2_organizer_app/gui.py:673-689`（`failed` 只收集抛出异常的记录），`journal.py:425-436`（`_locked` 以返回值而不是异常报告 BusyError）
- 复现：`probes\delta\probe_r3d_delta.py::test_d1_*`。一个“影片已入库、字幕仍在原处”的有效记录；另一进程持有媒体库锁；在界面中点“核验”，所有询问回答“是”。
- 实际：详情区显示“另一个 FC2 Organizer 窗口或命令正在写入该媒体库，未做任何操作”；随后记录 `state=reviewed`，字幕仍在源目录，以后不再提示。这与 R3-05 修复的目的（“失败的不标记”）不一致。拒绝本是暂时性的（另一进程结束后即可重做），一旦标记就失去了提醒。
- 建议：`_locked` 改为抛出专门的异常（GUI / CLI 捕获后加入 `failed`），或让 `each()` 识别拒绝结果；CLI `cmd_verify --mark-reviewed` 同样处理。

### R3D-02（P3，R3-03 残余）锁原语不判断父子包含：重刮扫描“媒体库的上级目录”（或界面 / 配置中的媒体库与整理实际使用的不同）时，与整理不互斥

- 位置：`locks.py:34-37`；`gui.py:777-781, 939-942`（`_inside(root_dir, library)` 只在扫描目录位于媒体库之内时提升）；`cli.py:356-365`（只看 `settings.library_root`，而 `ffcc organize --library X` 可以使用未保存为配置的媒体库）
- 复现：`probes\delta\probe_r3d_delta.py::test_d2_*`：子进程持有 `media\library` 的锁时，本进程能取得 `media`（扫描上级目录时重刮所锁的目录）的锁。
- 影响（推断）：重刮只用 O_EXCL 创建扫描时已存在的整理目录中缺失的文件；整理只写入新建的目标目录，两者同时写同一目录的时间窗很窄，结果是一方得到“目标已存在”的冲突报告，不会覆盖或删除文件。
- 建议：短期在用户文档中写明“重刮请选择媒体库或其中的目录”；或在重刮扫描结果中按每个条目所属目录推导并锁定实际受影响的整理目录集合；长期为锁增加层级语义（锁一个目录时同时检查其各级父目录与已登记的子目录锁）。

### R3D-03（P3，R3-06 残余）进行中的来源测试集合是对话框实例级的：关闭“设置”后重新打开，可对同一来源再发一次请求

- 位置：`gui.py:1066`（`self.testing` 属于 `SettingsDialog` 实例）
- 复现：`probes\delta\probe_r3d_delta.py::test_d3_*`：测试进行中关闭对话框，重新打开后再点“测试” → 共 2 次请求。
- 建议：把进行中集合放到 `OrganizerApp`（或写入 `source_tests.json` 的“开始时间”），使 60 秒间隔从发出请求时就开始计算。

### R3D-04（P3，阅读确认）设置变化后，与设置无关的“字幕重试”也被拒绝

- 位置：`gui.py:593-596`（设置检查）早于 `:597-606`（字幕重试分支）。设置检查位于 `on_retry` 开头，排在字幕重试分支之前；`retry_companions` 只搬运本地文件，不使用元数据设置。
- 影响：用户改设置后要重试失败的字幕，只能重新预览（丢弃本会话的结果；字幕改由“核验中断的整理”补完）。
- 建议：先处理字幕重试分支，或只在需要 `preview_retry` 时检查设置。

### R3D-05（P3，阅读确认）`OrchestrationInputError` 也被转换为“这一轮预览已经执行过”

- 位置：`workflow.py:259-260, 366-370`。`OrchestrationInputError` 还包括“预览与本编排器配置不符”“选择不合法”等原因，用户看到的却是“已经执行过或已用于重试”。正常界面流程中无法触发（推断），属文字准确性问题。
- 建议：两种异常分别给出文字，或在 `aborted_before_start` 中保留原因类名并在界面显示通用的“执行前被拒绝（原因）”。

### R3D-06（P3，治理）P6 范围门（EL-052）的扩展基本合理，但授权粒度偏宽，且该门禁可在同一提交中被开发者自行修改

审查结论：**没有打开核心包或其它 CLOSED 面**，但有两点建议在 Owner 处确认：
1. `AUTHORIZED_TEST_COMMITS` 是“提交 → 对全部授权测试文件有效”的整体授权，而不是“(提交, 文件)”配对。现在加入的 `3dc3c11` 是一个大型功能提交（src、tools、tests 都有改动）。已核对：`3dc3c11` 只改了授权清单中的 `tests/amane_compat/test_amane_compat_evidence_reconciliation.py`；`90f7392` 只改了 `tests/amane_adapter/test_amane_missing_core.py`（内容只是固定子进程使用 UTF-8，断言未变）。由于历史提交不可变，当前没有被利用的空间；但这种形状使“授权一个提交”等于授权它对清单中任何 CLOSED 测试的任何改动。建议改为配对授权。
2. 门禁文件 `tests/amane_batch/test_amane_batch_scope_gate.py` 位于自身允许修改的 `tests/amane_batch/.+` 之内，本次放宽与它所放行的改动在同一提交 `b3671d0` 中完成。这是既有的结构问题，不是本轮新增；但正因为如此，这类放宽需要合同 / Owner 的显式确认（提交说明引用的是“合同授权”，本复核无法独立核实 FFCC-RC3 合同原文是否列出这些面）。
3. 新增的 ALLOWED 项是精确的：`tests/app_rc3/.+`、4 个具名 `tools/rc3_*.py`、`docs/review/RC3_.+`、`docs/acceptance/evidence/RC3_EVIDENCE/.+`；ZERO_DIFF 的负向前瞻只排除了 `RC3_` 报告与 `RC3_EVIDENCE/` 目录；`test_el052_*` 红孪生确认核心包文件、其它 CLOSED 测试、`tools/rc3_anything_else.py`、`evidence/RC3_OTHER.json` 仍被拒绝。注意：构建器 `EVIDENCE_GLOBS` 收录 `RC3_*`（比门禁的 `RC3_EVIDENCE/` 宽），两者口径不同但方向安全（门禁更严）。

---

## 4. 审核者红孪生（上一轮 12 个变异，`b3671d0` 上重跑）

基线：tests/app_rc3 + tests/app_v1（排除依赖 docs 的 f02 测试）126 passed。原始输出：`...\review\delta\reviewer_mutations_out.txt`。

| 编号 | 机制 | 929a713 | b3671d0 | 现在的守护测试 |
|------|------|---------|---------|---------------|
| X01 | 清理：target_real 比对 | 全绿（无守护） | **红** | test_rc3_review_fixes::test_r3_11_clean_refuses_when_the_directory_now_resolves_elsewhere |
| X02 | 记录 target_identity | 全绿（无守护） | **红** | test_r3_11_target_identity_is_recorded_and_used_without_a_source_identity |
| X03 | `abandon()` 释放记录 | 全绿（无守护） | **红** | test_r3_11_abandon_releases_the_sessions_journals |
| X04 | NOT_READY 阻塞 → BLOCKED | 红 | 红 | test_rc3_status::test_b04_statuses_are_consistent_… |
| X05 | B05 空选择 | 红 | 红 | test_rc3_gui_flows::test_b05_mixed_preview_retry_… |
| X06 | 预览有效性比对配置键 | 红 | 红 | test_rc3_gui_flows::test_b01_settings_change_… |
| X07 | 清理：源身份比对 | 全绿（无守护） | **红** | test_r3_11_clean_checks_the_source_identity_not_only_its_size |
| X08 | 补完字幕：字幕身份比对 | 红 | 红 | app_v1::test_g2d_05_finish_companions_skips_… |
| X09 | CSV 只转义 `=` | 全绿（无守护） | **红**（5 个参数化用例失败） | test_r3_11_every_formula_prefix_is_escaped[+ - @ \t \r] |
| X10 | 重刮计划目录一致性 | 全绿 | 全绿 | —（纵深防御，正常布局下无法触发，维持上一轮判断，不作为缺陷） |
| X11 | 最长主名不在本批 → 不归属 | 全绿（无守护） | **红** | test_r3_11_a_longest_owner_outside_the_batch_… |
| X12 | 旧明文 token 迁移 | 红 | 红 | test_rc3_f_items::test_f04_legacy_plaintext_token_is_migrated_on_read |

R3-11 列出的 6 个无守护机制现在全部有测试守护。

---

## 5. 结论

**PASS WITH CONDITIONS**

- 两个 P2（R3-01、R3-02）已真实关闭，有回归测试与红孪生守护；上一轮 13 个缺陷探针全部不再复现，10 个文件安全 / 正确性确认探针仍通过；开发者红孪生 23/23 有效。
- 修复未引入 P0 / P1 / P2：文件安全没有退化（重刮 S1、清理、补完字幕的安全探针仍通过；新的 `_locked` 只会使恢复动作更保守）。
- 条件：
  1. 修复 R3D-01（被拒绝的恢复动作不应被标记为已核验）——改动小，且与 R3-05 的修复目标直接相关；
  2. R3D-06：由 Owner 确认 EL-052 的范围门扩展（建议改为“(提交, 文件)”配对授权）；
  3. R3D-02 / R3D-03 / R3D-04 / R3D-05 可在 rc3 内顺手修复，或作为已知局限写入发布说明（R3D-02 建议写入用户文档）。
