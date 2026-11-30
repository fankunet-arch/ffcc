# G2 第二轮复审（delta 2）：Phase 7 修复

```text
结论          : PASS WITH CONDITIONS（无 P0 / P1；新发现 1 个 P2、3 个 P3）
审核者        : independent review agent (G2), no authorship of the code
审核提交      : e686199df79637cc0a93a4add7687fbd80c8ec1a（修复提交 a527ae5；e686199 只有证据）
              工作区另有未跟踪文件 docs/review/G1_P6_DELTA_REVIEW.md，不在范围内。
上一轮        : docs/review/G2_P7_DELTA_REVIEW.md（90375cb，FAIL）
开发者处置    : ERROR_LEDGER.md EL-025（作为“声称”对待，逐条核实）
测试          : pytest -q -p no:cacheprovider tests/app_v1 → 39 passed，0 skipped（22.1 s）
实验          : 在 e686199 上原样复跑 d_clean / d_resume_blocked / d_finish / d_merge / d_gui（4 种模式）/
              d_cli_ctrlc（真实控制台 Ctrl+C，按 1–4 次）/ d_rawloop，以及 exp_crash_after_media / exp_partial_after_media /
              exp_resume_cross_session；新增反例 d2_probes.py（P1 PID 复用、P2 会话内补完字幕后续传、P3 会话内清理后续传）。
              以上全部在 C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g2\ 下，只用合成文件；未触碰 C:\smb，未联网。
```

## 0. 摘要

上一轮的 P1（G2D-01）和两个 P2（G2D-02 / G2D-03）都已用我的原脚本复现确认关闭。

- **删除**：`clean_incomplete` 现在只删 `.fc2tmp-<32hex>.part`；用户的 8 个同名文件全部保留，而且在输出中逐一列出。
- **字幕与续传**：PARTIAL 状态下字幕留在原处，续传成功的那一轮再移动它；有字幕时续传也能完成，NFO / 图片补齐。
- **图形界面关窗**：4 种关窗时机下，窗口关闭之后都没有再发生任何文件移动。
- **命令行 Ctrl+C**：按 1–4 次，“已中断 / 结果”出现之后都没有再发生任何文件移动。

新发现中最重要的是 G2D2-01（P2）：用 `owner_pid` 判断“整理是否仍在运行”时，PID 被别的进程复用后，一次真正崩溃的整理会被完全隐藏。`ffcc verify` 会显示“没有未正常结束的执行记录”，所有恢复动作和“标记已核验”都会被拒绝。

## 1. 仍未关闭项的状态

| ID | 状态 | 证据 |
|---|---|---|
| G2-02 中断不停止 | **CLOSED**（附 G2D-04 已接受、G2D2-03 P3） | **命令行**（`d_cli_ctrlc.py`，真实 `GenerateConsoleCtrlEvent`）：<br>• 按 1 次：在途条目完成后停止，`已取消 4`，日志正常结束。<br>• 按 2 / 3 / 4 次：“已中断”出现在在途条目完成之后；之后 0 次移动；核验结果为 `completed_with_gaps` + `not_started`。<br>**GUI**（`d_gui.py`）：`close_p4` / `stop` / `close_companions` / `close_journal` 四种模式，窗口关闭之后都是 0 次移动、日志 finished |
| G2-04 PARTIAL 时字幕处理 | **CLOSED**（文档遗留见 G2D2-04） | 原 E2 复跑：第 1 轮结果为“部分成功（影片已入库，附属文件未完成，可续传；字幕在续传完成后移动）”，字幕保留在原处；续传后成功，字幕已移动，outcome 为 success |
| G2-06 跨会话残留不可见 | **CLOSED**（会话内交叉问题见 G2D2-02） | 原 E8 复跑：源文件被占用 ⇒ PARTIAL，日志状态为 `finished_incomplete`，待核验数为 1。GUI 文案不再承诺跨会话自动续传 |
| G2-07 字幕标记段未校验 | **ACCEPTED-LIMITATION（可接受）** | P3，只有刻意构造的文件名才会误归属。建议在用户说明中写明 |
| G2-11 证据缺少提交号 / 时间戳 | **PARTIAL（P3）** | `check_paths` 与 OSError 处理已关闭；`PHASE7_FS_SAFETY_EVIDENCE_20261130.jsonl` 自 8bc0137 以来没有更新（`git log` 为空），仍然没有提交号、时间戳，仍有重复记录 |
| G2-12 网络中断 BLOCKED | **ACCEPTED-LIMITATION（可接受）** | 理由成立 |
| G2D-01 `clean_incomplete` 删除用户文件 | **CLOSED** | `d_clean.py` 原样复跑：两个同名文件夹里的 8 个用户文件（`.mkv` / `.nfo` / `fanart.jpg` / `poster.jpg`）全部保留；输出写明“已删除本软件的 0 个临时文件；目录中还有 4 个不是本软件临时文件的项目（…），未删除”。代码只对匹配 `_TEMP_NAME` 的普通文件执行 unlink，只在目录为空时 rmdir |
| G2D-02 字幕阻断续传 | **CLOSED**（会话内仍可经“补完字幕”触发，见 G2D2-02） | `d_resume_blocked.py`：有字幕时，第 1 轮为 `skipped_film_not_done`，续传预览为 `ready`，最终 `成功 / 已移动`，NFO、图片、extrafanart 全部补齐 |
| G2D-03 关窗不等待 | **CLOSED**（附 G2D2-03） | `close_companions`：在 +4.53 s 点关闭，窗口在 +8.29 s（字幕全部移完后）才销毁，之后 0 次移动。`close_journal`：窗口在 +9.30 s 销毁，之后 0 次移动 |
| G2D-04 直接驱动事件循环的库调用方 | **ACCEPTED-LIMITATION（可接受，附条件）** | `d_rawloop.py` 仍然复现：调用方拿到中断之后又移动了 4 个文件。CLI / GUI 不受影响，可以接受为限制。但 EL-025 声称已“写入说明”，我在 workflow.py / docs/user / 设计说明中都没有找到对 `asyncio.run` / `Runner` 的要求 → 条件：把这一要求写进 `OrganizerSession` 的 docstring |
| G2D-05 核验与补完缺口 | **CLOSED（extrafanart 部分作为 P3 限制接受）** | `d_finish.py`：源文件被替换（大小不同）⇒ “跳过：文件与整理时记录的不一致”；目标已存在 ⇒ 不移动，用户文件不变，核验把“源与目标并存”列为缺口。遗留：只比对大小，同大小的替换文件仍会被移动（P3） |
| G2D-06 无法区分运行中 / 已崩溃 | **PARTIAL** | 正在运行的日志不再被列出，GUI 也不再误报；但见 G2D2-01 |

## 2. 新发现

### G2D2-01（P2）PID 复用会把真正崩溃的整理完全隐藏

- **FACT**：`pending_runs` / `run_is_active` 只用 `owner_pid` 判断（journal.py `_process_alive`：OpenProcess 成功并且 `STILL_ACTIVE`，或者拒绝访问，都算“存活”），没有比对进程的启动时间。
- **FACT（`d2_probes.py` P1）**：
  1. 真实崩溃（E1 子进程）之后，日志能被列出。
  2. 把 `owner_pid` 改成一个无关的存活进程（模拟 PID 复用）。
  3. 之后 `pending_runs` 返回 `[]`；`ffcc verify --finish-companions --mark-reviewed` 输出“没有未正常结束的执行记录”；`finish_companions` 返回“该整理仍在运行，未做任何操作”；日志一直停在 `started`，字幕留在源目录。
- **INFERENCE**：Windows 会很快复用 PID。整理途中断电或崩溃之后，用户通常会重启电脑，开机后启动的系统进程或常驻进程有一定概率拿到同一个 PID；那个进程不退出，这条记录就一直不可见。开发者说这是“安全方向”，这只对“不执行恢复动作”成立。对“状态可核验”来说，这恰恰回到了 G2-01 那一类问题：崩溃被静默隐藏。
- **修复建议**：日志同时记录进程创建时间（`GetProcessTimes` 的 creation time；POSIX 上用 `/proc/<pid>/stat` 的 starttime 或 psutil 的等价方法），只有 PID 和创建时间都一致才视为“仍在运行”；无法判断时应当列出这条记录并标注“可能仍在运行”，而不是隐藏。

### G2D2-02（P3）会话内的“补完字幕”会重新引发 G2D-02（续传被拒绝）

- **FACT（`d2_probes.py` P2）**：在同一会话中，PARTIAL（影片已入库、NFO 冲突）之后，这一轮的日志为 `finished_incomplete`，并且立即被 `pending_runs` 列出（`run_is_active` 只认 `started`）。这时如果用户在“核验中断的整理”中接受“补完字幕”，字幕会被移进目标目录（`moved`）；之后“重试失败项”的续传预览为 `blocked / preflight_blocked`，库里永远只有 `.mp4 + .zh.srt`。
- **FACT（P3 场景）**：同一会话中对源文件被占用产生的 DIRECTORY_ONLY 执行“清理”，之后续传为 `blocked`。这个结果安全：目录已删除，重新扫描就能整理。
- GUI 的 `on_verify` 会主动询问“现在把它们移动到影片旁吗？”，所以这条路径在正常操作中就能走到，只是需要用户在重试之前先去核验。
- **修复建议**：`finish_companions` / `clean_incomplete` 跳过所属进程仍然存活的 `finished_incomplete` 日志（会话内仍然可以续传）；或者 GUI 在本会话还持有续传材料时不提供这两个动作。

### G2D2-03（P3）整理刚开始时（令牌尚未建立）发出的停止请求会丢失

- **FACT**：`request_cancel()` 在 `_cancel` 为 None 时返回 False；而 `_cancel` 要在执行日志写完之后才设置。`on_close` 在这一刻把 `closing` 置为 True 并调用 `request_cancel()`，返回值被忽略。
- **FACT（`d_gui.py close_journal`）**：我把日志写入人为拉长到 1 s。在 +0.19 s 点关闭（`executing=False`）之后，整个批次 4 部影片和 4 个字幕全部完成，窗口才在 +9.30 s 关闭。在此期间状态栏一直显示“当前条目完成后退出”。
- 这不涉及安全问题（窗口关闭之后 0 次移动），但用户的停止请求被忽略了。真实环境中这个空窗只有日志写入的毫秒级时间。
- **修复建议**：在会话上设置一个 `stop_requested` 标志；`execute` 建立令牌时如果发现该标志已置位，立即取消令牌，或者干脆不开始执行。

### G2D2-04（P3）用户文档与新行为不一致

- docs/user/CHANGELOG.md 第 9 行写着“影片已入库（含部分完成）时字幕跟随影片”，与 G2D-02 修复后的行为（PARTIAL 时字幕留在原处，续传完成后移动）相反。
- G2D-04 声称的“库调用方须使用 `asyncio.run` / `Runner`”的说明不存在（见上表）。

## 3. 其它核实（无问题）

- `clean_incomplete` 只在源文件存在且大小与记录一致时才动手；它只删除本软件命名的临时文件；遇到 junction 时 `rmdir` 只移除 junction 本身。我没有找到其它会删除用户文件的路径。
- `finish_companions`：目标已存在时不移动（不覆盖）；源文件大小不一致时跳过；对所属进程存活的日志拒绝执行。
- `_has_residue`：只有被取消（DEFERRED）的条目时，日志正常记为 `finished`（被取消的条目源文件完好，不需要处理），这是合理的。
- 合并语义（d_merge）：先失败、后续传成功 ⇒ `成功 / 已移动`，outcome 为 success。
- `tests/app_v1` 39 / 39 通过；原来的 Phase 7 安全矩阵测试仍然全部通过（跨卷与强制结束都实际运行，没有跳过）。

## 4. 条件

1. **G2D2-01（P2）**：发布前修复（记录并比对进程创建时间），或者由 Owner 明确接受“少数崩溃后、PID 被复用时核验不可见”的风险。
2. **G2D-04**：把“必须用 `asyncio.run` / `Runner` 驱动，或者在中断时调用 `request_cancel()`”写进 `OrganizerSession` 的 docstring。
3. **G2D2-04**：修正 CHANGELOG 第 9 行。
4. 建议一并处理（P3）：G2D2-02、G2D2-03、G2-11 的证据文件、G2D-05 的同大小替换。
