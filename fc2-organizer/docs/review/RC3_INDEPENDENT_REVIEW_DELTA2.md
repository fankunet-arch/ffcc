# FFCC 1.0.0rc3 确认复核（Confirmation Delta 2）

- 复核对象：`539db18`（分支 `claude/v1-final`，`b3671d0` 之上的单个提交）；上一轮报告 `RC3_INDEPENDENT_REVIEW_DELTA.md`（审核对象 b3671d0）
- 范围：只看 `b3671d0..539db18`。代码改动只涉及 `src/fc2_organizer_app/{cli,gui,journal,workflow}.py`、`tests/amane_batch/test_amane_batch_scope_gate.py`、新增 `tests/app_rc3/test_rc3_delta_fixes.py`、`tools/rc3_mutation_check.py`，另有文档 / 台账 / 证据；核心包零 diff。
- 复核检出：`C:\Users\ctgVD\.claude\jobs\fd04f65b\tmp\review-539db18`（`git worktree add --detach`，只读使用）。未修改开发者工作区，未提交 / 推送，未触碰 ffcc-release，未联网，未跑全量回归。
- **结论：PASS**（R3D-01 / 03 / 04 / 05 / 06 关闭；R3D-02 按约定作为 KNOWN-RESIDUAL 写入文档；新发现 2 个 P3，不构成条件）

---

## 1. 实际运行的命令与结果

均在 `review-539db18\fc2-organizer` 目录、`PYTHONUTF8=1`、Python = `ffcc-c2-work\venv-ffcc-dev\Scripts\python.exe` 下执行（范围门测试与红孪生 M29 需要 git，已把 `C:\LocalAI\A02\runtime\git\cmd` 加入 PATH）。

| # | 命令 | 结果 |
|---|------|------|
| 1 | `python -m pytest -q tests/app_rc3 tests/amane_batch/test_amane_batch_scope_gate.py tests/amane_adapter/test_amane_missing_core.py` | **124 passed**（23.4 s；比 b3671d0 多 6 个：`test_rc3_delta_fixes.py` 5 个 + `test_r3d_06_*`） |
| 2 | 上一轮探针 `probes\delta\probe_r3d_delta.py`（夹具已修正，见第 4 节），连续 8 次 | 每次都是 **D1 失败、D3 失败**（= R3D-01 / R3D-03 现象消失）、**D2 通过**（= R3D-02 残余仍在，符合 KNOWN-RESIDUAL 的处置）、**P1 通过**（R3-01 恢复路径仍然有效） |
| 3 | `probes\delta2\probe_r3d2_confirm.py`（本轮新增，断言正确行为） | **3 passed**：C1 设置已改变时对“重试字幕吗？”回答“否” → 出现“设置已改变”警告、`preview_retry` 未被调用；C2 回答“是” → 只重试字幕、影片不被顺带重试，再点“重试”回答“否”仍被设置检查拦下；C3 预览阶段改设置 → 预览失效、重试不可用 |
| 4 | `probes\delta2\probe_r3d2_dialog_feedback.py` | 1 passed（= R3D2-02 现象复现） |
| 5 | `python tools/rc3_mutation_check.py --out <delta2>\dev_red_twins.jsonl` | **29/29 red twins effective**（M24–M29 全部“正确实现绿、植错红”） |
| 6 | `python <probes>\delta2\reviewer_mutations_d2.py .`（3 个反方向变异，tests/app_rc3 + 确认探针） | Y1 / Y2 / Y3 全部变红（见第 3 节） |
| 7 | 逐个核对 8 个已关闭测试文件的 `git log 4189b95..HEAD`，与 `AUTHORIZED_TEST_CHANGES` 的（文件，提交）配对比对 | 完全一致：5 个 unit 测试只有 `21a088a`；`test_amane_compat_scope_gate.py` 只有 `6b24d3c`；`test_amane_compat_evidence_reconciliation.py` 有 `6b24d3c` 与 `3dc3c11`；`test_amane_missing_core.py` 只有 `90f7392` |

---

## 2. 逐条复核

| 编号 | 判定 | 证据 |
|------|------|------|
| R3D-01 | **CLOSED** | `journal.BUSY_TEXT` / `refused_busy()`；GUI 的 `each()` 把被锁拒绝的记录计入 `failed`，不再标记（`gui.py:677-686`）；CLI `cmd_verify` 在补完 / 清理被拒绝时不执行 `--mark-reviewed` 并说明原因（`cli.py:434-451`）。D1 探针现在得到 `state=started`（未标记）。M24 / M25 与审核者变异 Y3 守护 |
| R3D-02 | **KNOWN-RESIDUAL（按约定未修复）** | D2 探针仍复现。用户手册 `USER_GUIDE.zh-CN.md`“多实例”一段与 CHANGELOG“已知问题”的描述准确（锁不判断上级目录；`--library` 与设置不同；写入不覆盖，冲突时失败；锁文件位置）；台账 EL-054 标为 KNOWN-RESIDUAL，明确写明“不是 ACCEPTED-LIMITATION（未经 Owner 接受）”。处置符合要求 |
| R3D-03 | **CLOSED（有 P3 残余，见 R3D2-02）** | 进行中集合移到 `OrganizerApp.source_testing`，对话框只引用它（`gui.py:140, 1072`）。D3 探针：关闭再打开后点击只发出 1 次请求。M26 守护 |
| R3D-04 | **CLOSED，未引入绕过** | 字幕重试分支移到设置检查之前（`gui.py:595-608`），之后（影片重试与预览阶段重试）仍检查设置（`gui.py:605-608`）。**影片重试是否绕过设置检查**：确认探针 C1 / C2 / C3 全部通过——拒绝字幕重试后、或字幕重试完成后再次点击，影片重试都被拦下，`preview_retry` 从未被调用；预览阶段改设置使预览失效。审核者反方向变异 Y1（删除后置设置检查）/ Y2（只在 run 为 None 时检查）都能被测试发现（见第 3 节）。M27 守护“字幕在前” |
| R3D-05 | **CLOSED** | `workflow._refusal_text()`：`OrchestrationConsumedError` → CONSUMED_TEXT，`OrchestrationInputError` → INPUT_REFUSED_TEXT（`workflow.py:76-83, 268-269, 379`）。`test_r3d_05_*` 与 M28 守护 |
| R3D-06 | **CLOSED（Owner 确认待定，OD-13）** | `AUTHORIZED_TEST_CHANGES` 改为（文件，提交）配对；`unauthorised_commits()` 只放行配对内的提交；`test_r3d_06_*` 断言 `3dc3c11` 不能改 `test_amane_missing_core.py`，`90f7392` 不能改 `test_execution_seal.py`。配对与 git 历史逐一核对一致（第 1 节 #7）。门禁自我放宽已作为 OD-13 写入 `V1_OWNER_DECISIONS.md`，状态“待确认”，并如实记录“独立审核者无法核实合同授权”。M29 守护 |

---

## 3. 红孪生

- 开发者 `tools/rc3_mutation_check.py`：29/29 有效（原始输出 `...\review\delta2\dev_mutation_out.txt`）。
- 审核者反方向变异（`probes\delta2\reviewer_mutations_d2.py`，原始输出 `...\review\delta2\reviewer_mutations_d2_out.txt`）：

| 编号 | 植错 | 结果 | 变红的测试 |
|------|------|------|-----------|
| Y1 | 删除字幕分支之后的设置检查（影片重试绕过设置） | 红（3 个失败） | 开发者的 `test_rc3_review_fixes::test_r3_09_retry_after_a_settings_change_is_refused`；确认探针 C1、C2 |
| Y2 | 只在 run 为 None（预览阶段）时检查设置 | 红（3 个失败） | 同上 |
| Y3 | `refused_busy()` 永远为假 | 红（2 个失败） | `test_rc3_delta_fixes::test_r3d_01_gui_*`、`test_r3d_01_cli_*` |

结论：R3D-04 的反方向（影片重试绕过设置检查）已有开发者测试 `test_r3_09_*` 守护，不依赖本复核的探针。

---

## 4. 新发现

### R3D2-01（P3，测试夹具）某个 GUI 测试失败后，后续 GUI 测试可能被拖成 30 秒超时

- 现象：本轮第一次运行 `probe_r3d_delta.py` 时，D3 用例（缺陷已修复，所以断言失败）之后，P1 用例在 6 次中有 4 次报“GUI task did not finish in time”；单独运行 P1、或在 b3671d0 上（D3 通过）运行，都没有出现。
- 定位（复现确认）：失败用例的回溯保存了它的局部变量（`SettingsDialog`、Tk 变量、已销毁的根窗口），这些对象之后在**下一个用例的工作线程**中被垃圾回收；`tkinter.Variable.__del__` 去调用已销毁的解释器，工作线程阻塞，该用例的后台任务永远不结束。在每个用例开始时于主线程执行 `gc.collect()` 后，连续 8 次运行全部稳定（`probe_r3d_delta.py` 已加此夹具，并在 D3 的 finally 中销毁对话框）。伴随出现的 `PytestUnraisableExceptionWarning: main thread is not in main loop` 就是这一现象。
- 影响：只影响测试。生产环境中根窗口在整个运行期间存在、主循环在运行，Tk 会把这类调用转交给主线程处理（推断），不会阻塞。但开发者的 GUI 测试一旦有一个失败，后面会连带出现超时失败，干扰定位。
- 建议：在 `tests/app_rc3/_gui_support.py` 的 `make_app` 或 `close` 中于主线程调用 `gc.collect()`（或增加一个 autouse 夹具）。

### R3D2-02（P3，R3D-03 残余）测试进行中重新打开的“设置”对该来源没有任何反馈

- 位置：`gui.py:1133-1175`（`test()` 对进行中的来源直接 `continue`；结果只写回发起测试的那个已关闭对话框的标签，`TclError` 被吞掉）
- 复现：`probes\delta2\probe_r3d2_dialog_feedback.py`：测试进行中关闭“设置”，重新打开后点“测试”——标签在点击前、点击后、测试完成后都是“尚未测试”；结果已写入 `source_tests.json`，但要再次打开对话框才会显示。
- 影响：不会重复请求（R3D-03 的目的已达到），只是用户以为按钮无效。
- 建议：对进行中的来源把标签设为“测试中……”；`_wait` 完成后用 `load_source_tests` 刷新当前打开的对话框（例如由应用保存当前对话框的引用）。

---

## 5. 结论

**PASS**

- R3D-01 / R3D-03 / R3D-04 / R3D-05 / R3D-06 关闭，均有回归测试与红孪生守护；R3D-04 的分支重排**没有**让影片重试绕过设置检查（确认探针 C1–C3 与反方向变异 Y1 / Y2）。
- R3D-02 按约定作为 KNOWN-RESIDUAL 写入用户手册、CHANGELOG 与台账，处置准确，未被标成已接受的局限。
- R3D-06 的范围门改为（文件，提交）配对，与 git 历史一致；门禁自我放宽交由 Owner 决定（OD-13）——这是 Owner 的决策项，不是本复核的阻断条件。
- 新发现 R3D2-01（测试夹具）与 R3D2-02（界面反馈）均为 P3，可以顺手修复，也可以记入已知问题。
- 修复未引入 P0 / P1 / P2；文件安全相关代码在本提交中没有改动。
