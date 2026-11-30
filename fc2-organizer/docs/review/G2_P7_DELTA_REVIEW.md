# G2 复审（delta）：Phase 7 修复（G2-01..G2-12）

```text
结论          : FAIL（新增 1 个 P1：G2D-01 “清理未完成的目录”会删除不属于本软件的用户文件）
审核者        : independent review agent (G2), no authorship of the code
审核提交      : 90375cbf1f168dbe5b90f2f4dece1f138743fc71（5296073 应用修复 + 90375cb 发布 / 文档）
              工作区另有未提交改动（LESSONS_LEARNED.md、P6_C1_HOST_MATRIX.json、V1_FINAL_ACCEPTANCE_REPORT.md），
              均不在范围内；范围内源码与 90375cb 一致。
上一轮        : docs/review/G2_P7_INDEPENDENT_REVIEW.md（8bc0137，FAIL）
开发者处置    : ERROR_LEDGER.md EL-023（作为“声称”对待，逐条核实）
测试          : pytest -q -p no:cacheprovider tests/app_v1 → 35 passed，0 skipped（22.1 s）
实验          : C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g2\scripts\d_*.py 与原有 exp_*.py（在新 HEAD 上复跑），
              只用合成文件，未触碰 C:\smb 或任何真实媒体，未联网（Lab 的 MockTransport 与脚本化来源）。
```

## 0. 摘要

中断处理有了实质性改进：

- 命令行用真实的控制台 Ctrl+C 测试（不是 `interrupt_main`），按 1、2、3、4 次，都没有出现“告诉用户已停止之后还有文件被移动”的情况。
- 图形界面的“停止”按钮正确；整理过程中（P4 阶段）关闭窗口，会等当前条目完成后才退出。
- 核验现在会报告 `completed_with_gaps`，并列出缺失的 NFO / 图片和仍在原处的字幕。
- “标记为已核验”修好了；长路径改为按 UTF-16 计数；合并重试结果的语义也修好了。

但新加的恢复动作 `clean_incomplete` 只按文件名删除，没有任何“所有权”证明。在我的实验里，它删掉了用户放进同名文件夹的 6 个文件（NFO / poster / fanart），其中一个文件夹根本不是本软件建立的；输出里也没有说明删了什么（G2D-01，P1）。

另外两个 P2 问题：

- G2-04 的修复带来了回归：PARTIAL 条目的字幕被移进目标目录后，P4 的续传会以 `UNEXPECTED_ENTRY` 拒绝，NFO / 图片再也补不上，报告却仍然写“可重试”（G2D-02）。
- 在字幕搬运阶段关闭窗口，窗口关闭后进程仍在后台继续移动文件（G2D-03）。

## 1. G2-01..G2-12 逐项状态

| ID | 原级别 | 状态 | 证据 |
|---|---|---|---|
| G2-01 核验把未完成报告为完成 | P1 | **CLOSED**（遗留 P3 见 G2D-05） | 原 E1（`exp_crash_after_media.py`）复跑：`[completed_with_gaps]`，列出 4 个未生成的文件（nfo / poster / fanart / thumb）和 1 个“字幕仍在原处”。D6 两次 Ctrl+C 之后：第 0 条为 `completed_with_gaps`（1 个待补字幕），其余为 `not_started`。遗留：extrafanart 不在核验范围内；字幕目标已存在或“已复制但源未删”时不报告 |
| G2-02 中断不停止 | P1 | **PARTIAL** | 命令行 CLOSED。D6（`d_cli_ctrlc.py`）在独立控制台里发送真实的 `GenerateConsoleCtrlEvent`：按 1 次，在途条目完成后停止，`已取消 4`，日志正常结束，第 0 条的字幕已移动；按 2 / 3 / 4 次，“已中断”分别出现在在途条目完成之后 +0.015 s / +0.705 s / +0.348 s，之后 0 次移动。图形界面“停止”和 P4 阶段关窗 CLOSED（D8 的 `stop` / `close_p4`：窗口关闭后 0 次移动，日志 finished）。**仍未关闭**：字幕阶段、重试字幕、或刚开始整理（日志刚写完）时关窗，窗口关闭后仍有文件被移动（G2D-03）；不经 `asyncio.Runner`、直接用事件循环的库调用方，在拿到中断之后还移动了 4 个文件（G2D-04） |
| G2-03 标记已核验无效 | P2 | **CLOSED** | 原 E4 复跑：第一次 `--mark-reviewed` 后待核验列表为空；`pending_runs` 只匹配 `run-YYYYMMDD-HHMMSS-<8hex>.json`；损坏的日志改名为 `.unreadable`（测试覆盖） |
| G2-04 PARTIAL 时字幕滞留，措辞不符 | P2 | **PARTIAL** | 措辞已修正（“部分成功（影片已入库，附属文件未完成，可重试）”或“未完成（影片未入库，源文件仍在，可续传）”）；`film_in_library` 之后字幕会移动。但这引入了 G2D-02：字幕进入目标目录后，P4 续传被拒绝 |
| G2-05 合并后字幕结果叠加 | P2 | **CLOSED** | D11（`d_merge.py`）：第 1 轮失败、字幕保留；重试成功后，合并结果为 `成功 / 已移动`，outcome 为 success |
| G2-06 跨会话续传无指引 | P2 | **PARTIAL** | GUI 丢弃可续传结果前会确认（gui.py `_discard_ok`）。原 E8 复跑：源文件被占用 ⇒ PARTIAL，只留下一个空目录；但日志仍然 `finished`，待核验数为 0，所以 `verify` / `--clean-incomplete` 都看不到这个条目；导出报告仍写“可续传”；新会话的预览只显示通用原因“执行前检查未通过”。GUI 的确认文字说可以通过“核验中断的整理”续传，而核验不会列出这些条目。`--clean-incomplete` 本身还有 G2D-01 的问题 |
| G2-07 标记段未校验 | P3 | **OPEN（开发者接受为已知局限）** | EL-023 写明“未修复”。可以接受为 P3 已知局限，但建议写进用户文档 |
| G2-08 长路径按码点计数 | P3 | **CLOSED** | 原 E5 复跑：库路径含 U+1F600、UTF-16 长度 260 ⇒ 被标记 `{0: 260}`；259 / 260 边界仍然正确 |
| G2-09 字幕单独重试无入口 | P3 | **CLOSED** | cli.py 在结果循环中询问“重试字幕”；gui.py `on_retry` 先询问字幕。GUI 中这一步关窗的问题归入 G2D-03 |
| G2-10 报告措辞 | P3 | **CLOSED** | 原 E7 复跑：`source_missing` 显示“源文件已不在原处，请核对目标位置”；确认数量改用 `executable_count` |
| G2-11 CLI 目录检查、OSError、证据 | P3 | **PARTIAL** | `check_paths` 已由 CLI / GUI 共用，并有测试；OSError 输出可读信息。Phase 7 证据 JSONL 没有更新（仍然没有提交号 / 时间戳、仍有重复记录） |
| G2-12 网络中断 BLOCKED | P3 | **OPEN（接受）** | 未改动；理由（不影响他人的共享）成立 |

## 2. 新发现

### G2D-01（P1）`clean_incomplete` 按文件名删除用户文件，没有所有权证明；输出也不说明删除了什么

- **FACT**：journal.py `clean_incomplete` 对每个 `DIRECTORY_ONLY` 条目，删除目标目录中两类文件：名称为 `.fc2tmp-*.part` 的，以及路径等于日志里“计划附属文件”（`<番号>.nfo`、`poster.jpg`、`fanart.jpg`、`thumb.jpg`，都是 Kodi 的标准文件名）的。判断依据只有路径，没有记录或比对目录 / 文件的身份。
- **FACT**：`DIRECTORY_ONLY` 只表示“源在、计划的视频不在、目录在”。这个目录不一定是本软件建立的。
- **FACT（D7，`scripts/d_clean.py`）**：
  1. 先做一次真实整理，在第一次媒体传输时让进程硬退出：第 0 条已建目录，第 1 条尚未开始。
  2. 之后，用户（或另一个 Kodi 风格的刮削器）把这两部影片整理到同名文件夹，写入自己的 `FC2-xxx.nfo`、`poster.jpg`、`fanart.jpg`，视频命名为 `.mkv`，源文件副本仍在源目录。
  3. 执行 `ffcc verify --clean-incomplete`。

  结果：两个条目都被判为 `directory_only`，**6 个用户文件被删除**，其中包括本软件从未建立过的 `FC2-1000922` 文件夹里的文件。命令输出只有“目录中仍有 1 个其它文件，未删除目录，请人工核对”，没有提到已经删除了任何文件。
- **INFERENCE**：P4 的单元顺序是 建目录 → 移动视频 → NFO / 图片。所以在“视频不在目标位置”的状态下，本软件这一轮**不可能**写过任何计划附属文件。按附属文件名删除，删到的只可能是别人的文件，没有任何合法用途。GUI 的确认文字（“删除本软件留下的临时文件与空目录”）与实际行为不符。
- **修复建议**：
  - `DIRECTORY_ONLY` 时只删除 `.fc2tmp-<32hex>.part` 临时文件，绝不删除附属文件名对应的文件。
  - 只有目录为空时才 `rmdir`；最好在执行开始时就把每个条目的目录身份记入日志（例如 P4 U1 之后，经回调追加），只清理身份一致的目录。
  - 逐个列出被删除的文件。
  - 补充回归测试：“用户的 Kodi 文件位于同名文件夹”“文件夹不是本软件建立的”。

### G2D-02（P2）G2-04 修复的回归：PARTIAL 条目的字幕被移入目标目录后，P4 续传被拒绝，附属文件再也补不上

- **FACT（D9，`scripts/d_resume_blocked.py`）**：注入与原 E2 相同（视频已移动后 NFO 冲突），然后移除冲突文件并重试。
  - 没有字幕时：重试预览为 `ready`，最终 `成功`，NFO / 图片补齐。
  - 有字幕时：第 1 轮字幕 `moved`，重试预览为 `blocked`，原因 `PreflightBlocker(UNEXPECTED_ENTRY, TARGET_DIRECTORY)`，库里最终只有 `.mp4 + .zh.srt`，NFO / 图片永远缺失；而第 1 轮的报告写着“可重试”。
- **FACT（原 E2 复跑）**：合并结果的这一行变成 `未就绪 | 执行前检查未通过 | （字幕栏为空）`，outcome 为 `failed`。实际上影片和字幕都已经在库里，报告比实际情况更糟，而且“已移动”这条字幕信息也丢了。
- **修复建议**：PARTIAL 时不要把字幕移进目录。可以在续传成功后再移；如果用户选择不续传，就提供“补完字幕”，并明确提示“此后无法续传”。同时让这一轮的日志保持需要处理的状态，以便 `verify --finish-companions` 之后还能处理。

### G2D-03（P2）图形界面在“字幕阶段 / 重试字幕 / 刚开始整理”时关窗，窗口关闭后进程仍在移动文件

- **FACT**：`OrganizerApp.on_close` 只在 `session.executing`（即 `_cancel is not None`）时才等待停止。`_cancel` 在 P4 阶段结束后就被清空，而字幕搬运（`_move_companions`）和 GUI 的“重试字幕”都在这之后、在 `to_thread` 中运行。在这些阶段关窗，会走“预览阶段”分支：`future.cancel()`，然后 `_finish_close` 停掉事件循环并销毁窗口。但工作线程是非守护线程，会继续运行。
- **FACT（D8 `close_companions`，真实 `OrganizerApp` + Tk）**：窗口在 +4.573 s 销毁之后，又有 4 个字幕被移动（最后一个在 +8.269 s），进程在 +8.307 s 才退出；日志保持 `started`。
- **FACT（D8 `close_journal`）**：日志写入（这里人为拉长到 1 s）与 `self._cancel = token` 之间存在空窗，在这期间关窗：窗口在 +1.185 s 销毁，之后仍有 1 个视频被移动（+2.189 s），字幕滞留。真实环境中这个空窗只有日志 fsync 的时间（毫秒级），但机制相同。
- 对照组 `close_p4` / `stop` 正确：在途条目完成、字幕补完、日志 finished 之后才销毁窗口，之后没有任何移动。
- **修复建议**：只要处于整理阶段（`phase == "organize"`），关窗就一律走“请求停止 + 等待 future 完成”；在写日志之前就设置 `_cancel`；`_finish_close` 不能在还有执行协程的情况下停掉事件循环。

### G2D-04（P3）库调用方不经 `asyncio.Runner` 驱动时，中断不会转为停止

- **FACT（D10，`scripts/d_rawloop.py`）**：用 `asyncio.new_event_loop()` 加 `run_until_complete(session.execute(...))`，在 +1.5 s 触发中断。调用方在 +1.51 s 拿到 `KeyboardInterrupt`，之后又有 4 次移动（+2.03 到 +5.09 s）。原因是 `KeyboardInterrupt` 在事件循环代码中抛出，执行协程没有被取消，令牌从未置位。程序退出时还出现了 `RuntimeError: no running event loop`（workflow.py:246 处的等待）。
- EL-023 写的是“任何到达事件循环的中断都先请求停止”，这个说法只在 `asyncio.run` / `Runner` 下成立（开发者的测试也只覆盖了这种情况）。CLI 与 GUI 不受影响。
- **修复建议**：在文档中写明，必须用 `asyncio.run` / `Runner` 驱动，或者在中断时调用 `request_cancel()`；另外，`aclose()` / `__aexit__` 中先 `request_cancel()` 并等待执行线程结束。

### G2D-05（P3）核验与补完的遗留缺口

- extrafanart 目录及其文件不在 `artifacts` 中，只缺这些时仍报告 `completed`。extrafanart 子目录里的残留临时文件也不会被列出。
- “待补字幕”的判定条件是“源在且目标不在”：
  - 字幕目标位置已经有用户文件时（D12 `target_exists`），这个字幕不再被报告，源处的字幕被静默略过。用户文件没有被覆盖（正确），但核验没有给出冲突提示。
  - 字幕“已复制但源未删”时也不报告。
- `finish_companions` 不比对原始身份（日志没有记录）。D12 `source_replaced`：崩溃之后用户在同一路径保存了另一个文件，这个文件被当作字幕移进影片目录。没有覆盖、没有删除，但违反了“预览后变化即跳过”的原则。

### G2D-06（P3）待核验日志无法区分“正在运行”与“已崩溃”

- **FACT（D8 时间线）**：整理进行中，GUI 的 `_check_pending` 把本次运行自己的 `started` 日志当成“上次未正常结束的整理记录”弹出警告。我的测试在启动后 0.17 s 就开始整理，所以才触发；但第二个程序实例随时都会看到同样的提示。
- **INFERENCE**：第二个实例可以对一次仍在运行的整理执行 `--finish-companions` / `--clean-incomplete`。P4 的身份复核会让正在运行的那一方安全失败，不会丢数据，但核验结果和恢复动作都是基于一个尚未结束的状态。
- **修复建议**：日志中记录 PID 与进程启动时间，或者使用锁文件；对正在运行的日志只显示“进行中”，不提供恢复动作。

## 3. 回归检查（无新问题的部分）

- `tests/app_v1` 35 / 35 通过。原 G2 的安全矩阵测试全部仍然通过（跨卷、强制结束、ACL、占用、长路径、重复执行）。
- E7（预览后视频被修改 / 删除 / 替换）：仍然是零写入；替换进来的文件完好。
- `finish_companions` 没有覆盖（D12：目标已存在时不动），也没有删除任何未经校验发布的源文件（复用同一个无替换传输原语）。
- 命令行第一次 Ctrl+C 之后，结果正确显示“已取消 N”。被取消的条目属于 DEFERRED，不会被自动重试。

## 4. 放行条件

1. G2D-01：`clean_incomplete` 不再按附属文件名删除，并补充用户文件同名的反例测试（必须修）。
2. G2D-02：PARTIAL 条目的字幕处理不能阻断续传，或者报告不能再写“可重试”。
3. G2D-03：整理阶段关窗一律等待完成。
4. G2-06：对“正常结束但留下 PARTIAL 残留”的运行，要么让核验能列出，要么修改报告和 GUI 文案，不再承诺跨会话可以续传 / 可以核验。

G2D-04 至 G2D-06 可以作为已知局限，写入发布说明。
