# G2 第三轮复审（delta 3）：Phase 7 修复

```text
结论          : PASS WITH CONDITIONS（无 P0 / P1 / P2；新发现 2 个 P3；唯一条件为 G2-11 证据重新生成并绑定提交）
审核者        : independent review agent (G2), no authorship of the code
审核提交      : 867fe9c40599c05a61a3fc7c2ed052beed77df14
上一轮        : docs/review/G2_P7_DELTA2_REVIEW.md（e686199，PASS WITH CONDITIONS）
开发者处置    : ERROR_LEDGER.md EL-026（作为“声称”对待）
测试          : pytest -q -p no:cacheprovider tests/app_v1 → 41 passed，0 skipped（21.7 s）
实验          : 复跑 d2_probes.py、d_gui.py（4 种模式）、d_cli_ctrlc.py（真实控制台 Ctrl+C，1–4 次）；
              新增 d3_probes.py（Q1 PID 属于无法查询的系统进程、Q2 第二个进程对仍在运行的会话执行“补完字幕”、
              Q3 旧格式日志）。全部位于 C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g2\，只用合成文件；
              未触碰 C:\smb，未联网。
```

## 1. 条件项与上一轮未关闭项

| ID | 状态 | 证据 |
|---|---|---|
| G2D2-01 PID 复用隐藏崩溃（P2） | **CLOSED** | `d2_probes.py` P1：把 `owner_pid` 改成一个无关的存活进程后，记录仍被列出（创建时间不同 ⇒ `gone`）。`ffcc verify --finish-companions --mark-reviewed` 正常执行：字幕已补完，记录标为 reviewed。Q1（PID=4，查询被拒绝 ⇒ `unknown`）：记录照样列出，恢复动作被拒绝，“标记已核验”可以执行。journal.py `_owner_state` 同时比对 PID 和 `GetProcessTimes` 创建时间 |
| G2D2-02 会话内“补完字幕”阻断续传（P3） | **CLOSED（同一进程内）**；跨进程的残留见 G2D3-01 | P2：本会话的记录不再被 `pending_runs` 列出，`finish_companions` 返回空，续传预览为 `ready`。P3：会话内清理被拒绝，续传 `成功`，NFO / 图片补齐 |
| G2D2-03 停止请求在令牌建立前丢失（P3） | **CLOSED** | `d_gui.py close_journal`：在 +0.217 s 关窗（`executing=False`），窗口在 +1.290 s（人为拉长的日志写入结束后）关闭，**0 个文件被移动**，8 个源文件都在，日志正常结束。`preview` / `preview_retry` 会重置 `_stop_requested`；`execute` 的 finally 也会清零 |
| G2D-04 直接驱动事件循环的库调用方 | **ACCEPTED-LIMITATION，条件已满足** | `OrganizerSession` 的 docstring 已写明：必须用 `asyncio.run` / `Runner` 驱动；直接用事件循环的调用方必须先调用 `request_cancel()` |
| G2D2-04 文档不一致（P3） | **CLOSED** | CHANGELOG 第 9 行已改为“完全成功后字幕跟随；部分完成时留在原处，续传成功后再移动” |
| G2D-06 区分运行中 / 已崩溃 | **CLOSED** | 见 G2D2-01 / G2D2-02 的证据 |
| G2-11 证据缺少提交号 / 时间戳（P3） | **OPEN（条件）** | 开发者说明会在本次审核之后重新生成；目前 `PHASE7_FS_SAFETY_EVIDENCE_20261130.jsonl` 仍未更新 |
| G2-07 / G2-12 / G2D-05 的剩余部分 | ACCEPTED-LIMITATION（可接受） | 与上一轮相同：字幕标记段未校验；网络中断 BLOCKED；extrafanart 不核验；同大小的替换文件仍会被移动 |

## 2. 回归检查

- 命令行真实 Ctrl+C（按 1 / 2 / 3 / 4 次）：“结果 / 已中断”出现之后 0 次移动。按 1 次时结果为 `已取消 4`，日志正常结束；按 2 次及以上时日志保持 pending，可以核验。
- 图形界面 `close_p4` / `stop` / `close_companions` / `close_journal`：窗口关闭之后都是 0 次移动。
- `request_cancel()` 现在总是返回 True。CLI 第一次 Ctrl+C 的分支因此总会打印“收到停止请求”，而这个处理器只在 `_execute_with_stop` 期间安装，所以行为正确。
- `tests/app_v1` 41 / 41 通过。

## 3. 新发现

### G2D3-01（P3）另一个进程仍可以对“仍在运行的会话”留下的 `finished_incomplete` 记录执行恢复动作

- **FACT（`d3_probes.py` Q2）**：第一个会话在 PARTIAL（影片已入库）之后仍然打开。这时由第二个进程执行 `ffcc verify --finish-companions`：记录被列出，字幕被移进目标目录（`moved`）。之后第一个会话的续传预览为 `blocked / preflight_blocked`，库里只有 `.mp4 + .zh.srt`。
- **原因**：`run_is_active` 只对 `state == "started"` 检查所属进程；状态为 `finished_incomplete` 时，即使所属进程仍在运行（`_owner_state == "running"`），恢复动作也被允许。
- **影响**：需要用户同时开着 GUI，又在另一个窗口执行 CLI 核验（或者开了两个 GUI 实例）。不会丢失或覆盖文件，后果与 G2D-02 相同：附属文件再也补不上。
- **修复建议**：对 `finished_incomplete` 记录同样执行“所属进程仍在运行 ⇒ 拒绝恢复动作”（列出时可以标注“所属会话仍在运行”）。

### G2D3-02（P3）`unknown` 状态的提示措辞，以及旧格式日志

- **FACT（Q1 / Q3）**：所属进程无法查询（被拒绝访问）时，或者旧格式（schema 3）日志没有 `owner_created`、而它的 PID 当前存活时，状态都是 `unknown`。这时记录会被列出（正确），但恢复动作被拒绝，提示是“该整理仍在运行，未做任何操作”。这条提示对一次很可能已经崩溃的整理并不准确。只要那个 PID 一直存活（例如被系统进程复用，直到下次重启），用户就只能手工处理。
- **修复建议**：提示改为“无法确认该整理是否仍在运行（进程信息不可读）；请确认没有其它 FC2 Organizer 在运行后，用 `--force-unknown` 执行恢复动作”，或者给出手工处理指引。

## 4. 条件

1. **G2-11**：重新生成 Phase 7 证据（`FFCC_P7_EVIDENCE`），带上提交号和时间戳，并对应到最终发布提交。
2. 建议（P3，不阻塞）：G2D3-01、G2D3-02。
