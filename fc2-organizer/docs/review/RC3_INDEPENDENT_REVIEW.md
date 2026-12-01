# FFCC 1.0.0rc3 独立功能审核报告

- 审核对象：`929a713a5835f4c3d1da58d2bd439711bb79ea18`（分支 `claude/v1-final`），基线 rc2 `f4b1524abab18b510500fbf3f30913ab6d686388`
- 审核检出：`C:\Users\ctgVD\.claude\jobs\fd04f65b\tmp\review-929a713`（`git worktree add --detach`，只读使用；未修改开发者工作区，未提交 / 推送，未触碰 ffcc-release，未联网，未访问真实媒体库）
- 审核日期：2026-12-01
- 探针目录：`C:\Users\ctgVD\.claude\jobs\fd04f65b\tmp\review\probes\`
- 结论：**PASS WITH CONDITIONS**（0 个 P0、0 个 P1、2 个 P2、11 个 P3；条件见第 5 节）

---

## 1. 实际运行的命令与结果

所有命令都在 `review-929a713\fc2-organizer` 目录、`PYTHONUTF8=1`、Python = `ffcc-c2-work\venv-ffcc-dev\Scripts\python.exe`（CPython 3.14.10）下执行。

| # | 命令 | 结果 |
|---|------|------|
| 1 | `python -m pytest tests/app_rc3 -q -p no:cacheprovider` | **64 passed**（27.5 s） |
| 2 | `python -m pytest tests/app_rc3 tests/app_v1 -q --tb=no` | **107 passed**（38.4 s）——变异基线 |
| 3 | `python -m pytest -c pyproject.toml --rootdir . <probes>\probe_r3_b05_consumed_preview.py -s` | 2 passed（= 缺陷 R3-01 复现成功） |
| 4 | `... probe_r3_rescrape.py -s` | 3 passed（S1 文件安全确认有效；S2/S3 = 缺陷 R3-02 复现成功） |
| 5 | `... probe_r3_locks.py -s` | 5 passed（L1/L2 确认有效；L3/L4 = R3-03；L5 = R3-04） |
| 6 | `... probe_r3_misc.py -s` | 5 passed（M1..M5 = R3-05 / R3-06 / R3-07 / R3-08 / R3-09 复现成功） |
| 7 | `... probe_r3_companions.py -s` | 2 passed（B02 边界确认有效；“2–3 个字母即语言码” = R3-10） |
| 8 | `... probe_r3_journal_identity.py -s` | 2 passed（target_identity / target_real 机制本身有效） |
| 9 | `... probe_r3_dpapi.py` | 4 passed（DPAPI 往返、迁移、篡改密文失败路径不泄漏、1000 次往返） |
| 10 | `python <probes>\reviewer_mutations.py <fc2-organizer>`（审核者自己的 12 个红孪生，tests/app_rc3 + tests/app_v1，排除依赖 docs 的 f02 测试；基线 102 passed） | 6 个变红（有守护），6 个全绿（X01 X02 X03 X07 X09 X11 无守护；X10 属纵深防御）——见第 4 节 |

说明：探针文件都是 pytest 文件，断言的是**缺陷存在时的观测结果**（因此“passed”= 复现成功）。开发者修复后，这些断言应当失败，届时请把断言改为期望的正确行为（每个文件头部写明了期望与实际）。

---

## 2. 发现

### R3-01（P2）B05“预览阶段重试”失败或被停止后，界面保留一个已被消费的预览：“整理 / 重试”仍可用，点击即报未预期错误并留下 started 执行记录

- 位置：`src/fc2_organizer_app/gui.py:586-600`（`on_retry` 的 `run is None` 分支），`src/fc2_organizer_app/workflow.py:244-249`（`skip_execution`），`workflow.py:321-347`（`execute` 在 P4 拒绝前已写日志）
- 机制：B05 路径先 `skip_execution(round_)`，它调用 P4 `execute(selection=())`，P4 在参数检查后**登记该预览已执行**（`PREVIEW_EXECUTIONS`）。随后 `preview_retry` 若失败（前置检查失败、来源异常、资源上限）或被用户“停止”（`future.cancel()`），`_show_retry_preview` 不会执行：`self.round` 仍是那个已被消费的预览，`self.run` 为 None，`preview_valid()` 为真。
- 复现：`probes\probe_r3_b05_consumed_preview.py`
  - 用例 1：预览（1 个可整理 + 1 个元数据失败）→ 打开前置检查失败 → 点“重试失败项”（报错）→ 关闭故障 → 点“整理”。
  - 用例 2：同样的预览 → 点“重试失败项”，在元数据获取期间点“停止” → 点“整理”。
- 期望：重试失败 / 停止后，要么旧预览仍可执行，要么被丢弃并提示重新预览；不应写出执行记录。
- 实际：“整理”与“重试”按钮均可用；确认框照常显示“将把 1 个可整理的影片…”；执行时界面弹出“发生未预期错误：OrchestrationConsumedError … 请使用核验中断的整理”；`journal\` 中留下 `state=started`、1 个条目的记录（当前进程登记为可续传，核验列表看不到，直到下一次预览后才以 NOT_STARTED 出现）；再点“重试失败项”同样报 OrchestrationConsumedError。只有重新预览才能恢复。没有文件被移动（文件安全不受影响）。
- 级别理由：“停止”是正式支持的操作，一次网络故障即可进入此状态；影响可靠性与正常使用，不造成数据损失 → P2。
- 建议修复：
  1. `on_retry` 的 B05 分支把“空选择执行”作为独立的状态转换：`skip_execution` 返回后（在 GUI 主线程）立即令 `self.round = None`、`self.run = previous`（或 `self.base_run = previous` 并保持“重试”可用），使后续失败 / 停止时界面处于“有结果、可重试”的一致状态；或在 `_drain` 的失败 / 取消路径上对 B05 任务调用 `_discard()`。
  2. `OrganizerSession.execute` 在写 `RunJournal` 之前检查预览是否已被消费（或捕获 `OrchestrationConsumedError` 后把刚写的记录标记为未开始 / 删除，并转换为中文 `WorkflowError`）。
  3. 增加以上两个用例的回归测试。

### R3-02（P2）批量重刮把 P4 必定创建的（可为空的）`extrafanart\` 当作“缺失”：这类影片永远不“完整”、每次“仅补缺失 / 仅补图片”都联网却什么也不写，结果原因文字错误

- 位置：`src/fc2_organizer_app/rescrape.py:115-118, 169`（扫描以“非空目录”判断 extrafanart 存在），`:174-179`（`needs_work`），`:275-277`（已存在的目录又被刻意跳过），`:302-303`（原因文字）
- 背景：P4 执行器按合同在**零张 extrafanart 时也创建 `extrafanart\` 目录**（`fc2_organizer/execution/directories.py:120-122`）。因此凡是来源没有提供 extrafanart 的影片，整理后都有一个空的 `extrafanart\`。
- 复现：`probes\probe_r3_rescrape.py::test_s2_*`、`::test_s3_*`
  - S2：来源不提供 extrafanart 的影片正常整理（SUCCESS）→ 扫描：`missing=('extrafanart',)`、`complete=False` → “仅补缺失”：联网 1 次、状态 NOT_STARTED、原因“需要补的文件在扫描之后已经出现，未覆盖”；第二次运行完全相同（每次都联网）。
  - S3：已有空 `extrafanart\`（例如其它刮削器留下）→ 同上。
- 期望：模块说明承诺“已完整的条目不联网直接跳过”；扫描统计应反映真实缺口；原因文字应如实。
- 实际：真实媒体库中大量（来源无 extrafanart 的）影片被计入“缺附属文件”，每次重刮都对它们发起元数据与图片请求，且永远无法补上（空目录被刻意跳过）；原因文字与事实不符（目录在扫描时就存在）。不覆盖、不删除——文件安全不受影响。
- 级别理由：在大媒体库上造成大量无意义联网（与“低频、不做无意义请求”的设计目标相抵），统计与原因误导用户 → P2。
- 建议修复：扫描时把“存在的普通 extrafanart 目录”（无论是否为空）视为已存在（`existing["extrafanart"] = _is_plain_dir(path)`），只有目录完全不存在才算缺失；或把 extrafanart 从“完整性”判定中移出（作为可选项单独模式处理）；`_apply` 中区分“扫描时已存在”与“扫描后出现”两种原因文字；补一条“来源无 extrafanart → 整理 → 重刮不联网”的回归测试。

### R3-03（P3）目录锁按路径字符串计算：同一目录的别名 / 子目录 / 不同 TEMP 互不排斥

- 位置：`src/fc2_organizer_app/locks.py:25-32`；调用方 `workflow.py:322`、`rescrape.py:329-332`、`gui.py:895`（重刮以“扫描目录”而非媒体库根加锁）
- 复现：`probes\probe_r3_locks.py::test_l3_*`、`::test_l4_*`
  - L3：子进程持有 `library` 的锁时，本进程仍能取得 `library-alias`（指向同一目录的 junction）与 `library\FC2-1`（子目录，例如在重刮窗口中选择媒体库中的一个目录）的锁。
  - L4：子进程 `TEMP` 不同（不同 Windows 账户、便携启动器改了 TEMP）时，两个进程可同时取得同一媒体库的锁。
- 期望：模块说明称“同一时刻只允许一个 FFCC 进程改动同一个媒体库”。
- 实际：通过映射盘 / UNC / junction / 8.3 短名 / 子目录 / 不同 TEMP 可绕过。由于 P4 与 materialize 都不覆盖既有文件，后果是重复写入尝试与冲突报告，而非数据损坏（推断）。
- 建议：键用 `os.path.realpath` 规范化（并可加卷序列号 + 目录文件 ID）；锁文件放在与用户无关的位置（如被锁目录本身的 `.ffcc-lock`，或 `%ProgramData%`）；重刮锁定其所属媒体库根（或同时锁扫描目录与其各级父目录中的已知媒体库）；在用户文档中说明局限。

### R3-04（P3）恢复动作（补完字幕 / 清理未完成目录）不取目录锁，与 locks.py 的说明不符

- 位置：`src/fc2_organizer_app/journal.py:425-505`；`locks.py:7` 写明“会改动文件的操作（整理、字幕重试、**恢复动作**、批量重刮写入）加锁”。
- 复现：`probes\probe_r3_locks.py::test_l5_*`：另一进程持有媒体库锁时，`clean_incomplete` 仍删除临时文件与目录（返回“已删除本软件的 1 个临时文件与空目录”）。
- 影响：与正在整理同一媒体库的另一实例并发执行恢复动作；由于清理只删 `.fc2tmp-<32hex>.part` 且只处理 DIRECTORY_ONLY 条目，实际破坏面很小（推断）。
- 建议：用执行记录中的 `library_root`（及条目源目录）包一层 `directory_lock(..., purpose="恢复")`，取不到锁时返回中文拒绝原因。

### R3-05（P3）图形界面“核验中断的整理”：一个损坏的记录使所有记录的补完字幕 / 清理中止；随后“标记已核验”把未处理的有效记录也标记掉

- 位置：`src/fc2_organizer_app/gui.py:644-657`（列表推导对全部 pending 调用 `finish_companions` / `clean_incomplete`，无逐条容错）
- 复现：`probes\probe_r3_misc.py::test_m1_*`：`journal\` 中一个内容为 `{` 的记录（排在前面）+ 一个“影片已入库、字幕仍在原处”的有效记录 → 点“核验”，所有询问回答“是”。
- 实际：弹出“恢复动作未完成（JSONDecodeError）”，有效记录的字幕**没有移动**；接着询问“是否标记为已核验”，回答“是”后有效记录 `state=reviewed`，以后不再提示，字幕永远留在源目录。命令行 `cmd_verify` 有 `entries` 判空保护，不受影响。
- 建议：逐个记录 try/except，跳过无法读取的记录；只把成功处理（或用户确认）的记录标记为已核验；失败的记录在结果中列出。

### R3-06（P3）来源测试的 60 秒最短间隔只在测试完成并记录后才生效：测试进行中连点会重复请求

- 位置：`src/fc2_organizer_app/gui.py:1079-1115`、`engines.py:247-253`
- 复现：`probes\probe_r3_misc.py::test_m2_*`：测试耗时 1 秒期间连点 3 次“测试” → 对同一来源发出 3 次请求。若测试期间关闭对话框，`_wait` 的 `self.top.after` 在已销毁的窗口上失败，结果不被记录，间隔也随之失效。
- 建议：测试开始时即记录“进行中 / 开始时间”或禁用该来源的“测试”按钮直到完成；结果记录不依赖对话框仍存在。

### R3-07（P3）预览报告 JSON 的 `summary.status_counts` 不含 READY

- 位置：`src/fc2_organizer_app/report.py:241-243`（`STATUS_CODES` 不含 READY；条件 `code in counts or code != "READY"` 恒为真，属无效代码）
- 复现：`probes\probe_r3_misc.py::test_m3_*`：1 个可整理条目的预览，`status_counts` 全为 0，合计 0。
- 建议：预览报告统计包含 READY（或用独立的预览状态集合）。

### R3-08（P3）“未归属 / 歧义”字幕在整理结果中完全消失

- 位置：`src/fc2_organizer_app/workflow.py:137-144`（`RunResult` 不携带 `unattributed_companions` / `ambiguous_companions`），`report.py:214-238`
- 复现：`probes\probe_r3_misc.py::test_m4_*`：`FC2-PPV-1500011.chs&eng.srt` 在预览中被报告为“标记无法识别”；整理后结果行为 SUCCESS、字幕 / 资料缺口列为空，结果 CSV / JSON 中没有该字幕的任何信息，字幕留在源目录。界面只在预览阶段选中条目时显示。
- 建议：把两类列表带入 `RunResult`，在结果行的“资料缺口”中注明“有 N 个字幕未自动移动（原因…）”，或在结果汇总中列出。

### R3-09（P3）结果出来后修改“设置”中的来源再点“重试失败项”：重试轮仍用旧配置，生成后立即失效，状态栏却提示去点“整理”

- 位置：`src/fc2_organizer_app/gui.py:267-281`（`_session_matches_fields` 只比对目录，不比对配置），`:570-608`
- 复现：`probes\probe_r3_misc.py::test_m5_*`：整理后（1 成功、1 元数据失败）改来源配置 → “重试”仍可用 → 重试预览“可整理 1”，但“整理”不可用；状态栏文字“确认无误后点击“③ 确认并整理”执行重试轮”。
- 建议：配置改变后禁用结果上的重试并说明原因（或用新配置重建会话后再重试）；重试预览失效时状态栏给出明确提示。另：在重试预览阶段修改目录会直接丢弃 `base_run`（之前的执行结果），且不经 `_discard_ok` 确认、不调用 `abandon()`（记录在下一次扫描 / 预览前不出现在核验中）——建议一并处理。

### R3-10（P3）字幕“标记白名单”实为“任意 2–3 个字母”

- 位置：`src/fc2_organizer_app/companions.py:102`
- 复现：`probes\probe_r3_companions.py::test_edges`：`c.cut.srt` 被当作语言标记归属并改名为 `<目标>.cut.srt`；同理 `.old.` `.bak.` `.raw.` 等。只影响同主名的字幕（不会归属到别的作品），故为 P3。
- 建议：语言部分使用显式的 ISO 639-1 / 639-2 代码表（加常见地区子标签），与合同“白名单”一致。

### R3-11（P3，测试有效性）三项 rc3 声称的安全机制没有任何测试守护

审核者红孪生（`probes\reviewer_mutations.py`，见第 4 节）把下列机制植错后，`tests/app_rc3` + `tests/app_v1` 全绿：
- X01 `clean_incomplete` 的“实际位置（target_real）与整理时不同 → 拒绝”（EL-034 的一半）；
- X02 执行结束时记录 `target_identity`（EL-031：跨卷整理时识别同大小替换只靠它；现有测试只走 `source_identity` 同卷回退）；
- X03 `OrganizerSession.abandon()` 释放记录（EL-032：现有测试直接调用 `release_active`，没有经过会话 / 界面）；
- X07 `clean_incomplete` 的“源文件与记录不一致 → 跳过”（全仓库测试中没有任何用例触发该分支）；
- X09 CSV 转义中 `+ - @ \t \r` 前缀（现有测试只用 `=`）；
- X11 字幕“最长主名属于不在本批的视频 → 不归属”（UNATTRIBUTED_OUTSIDE；现有测试只覆盖等长歧义）。

机制本身经 `probes\probe_r3_journal_identity.py` 验证有效（真实整理后删除 source_identity，同大小替换 → TARGET_REPLACED；junction 改指向 → 清理拒绝）。建议把这两个探针与“预览后重新扫描 → 记录出现在核验中”的界面用例收入 `tests/app_rc3`，并加入 `tools/rc3_mutation_check.py`。

### R3-12（P3，阅读确认）重刮窗口：扫描后修改目录输入框再点“处理”，处理的仍是旧扫描目录，确认框不显示目录

- 位置：`src/fc2_organizer_app/gui.py:873-916`（`root_dir = self.scan.root`；`dir_var` 改变不使扫描失效；确认框只写条目数）
- 影响：只会在表格所示的旧目录中补缺失文件（不覆盖），属 B01 同类的显示 / 执行不一致，P3。
- 建议：`dir_var` 改变即清空扫描（或禁用“处理”按钮），确认框写出目录。

### R3-13（P3，阅读确认）命令行分批整理：后续批次中用户取消时退出码为 0，丢失前面批次的失败码

- 位置：`src/fc2_organizer_app/cli.py:248-252`（`if code is None: return 0`）
- 建议：取消时返回 `2 if 2 in codes else 0`。

---

## 3. 已确认有效的部分

文件安全（审核重点 1）：
- **批量重刮只创建、不覆盖、不删除、不移动视频**：`probe_r3_rescrape.py::test_s1_*` 覆盖扫描后出现的 NFO / poster / extrafanart 文件、extrafanart 为文件 / 为指向别处的 junction、候选稿已存在（生成 `-2`）、refresh 模式全量——所有既有文件字节与 mtime 不变，junction 目标目录未写入任何文件，视频全部原位。写入只经 `materialize_artifact`（O_EXCL + 不可替换发布）与 `os.mkdir`。同号 / 不在布局中 / 无法识别番号的条目被 BLOCKED。
- **clean_incomplete**：只删除 `.fc2tmp-<32hex>.part` 常规文件，拒绝重解析点目录与“实际位置改变”的目录（探针验证 junction 改指向被拒绝）；源身份比对（同卷 / 旧记录按大小）正确；P4 同卷改名保留文件号与 mtime（`execution/transfer.py` 使用 `os.rename`），所以崩溃前未写 `target_identity` 时的同卷回退不会误报。
- **finish_companions**：身份不符则跳过；复用 `move_companion`（不覆盖）。
- **companions 新归属算法**：目录内全部常见视频参与竞争，不在本批的同名视频使字幕不归属；歧义报告；`..`、超长、非白名单标记拒绝（`probe_r3_companions.py`）。未发现把字幕归属到别的作品的路径。
- 执行日志：真实整理写出 `source_identity / target_identity / target_real`；同大小替换报 TARGET_REPLACED；损坏 / 形状非法的记录被识别为无法读取；`mark_reviewed` 拒绝本会话 / 其它运行进程可续传的记录（现有测试 + M07 红孪生）。

其它：
- 预览绑定（B01）：路径 / 媒体库 / 配置改变使预览失效；新预览前丢弃旧预览；任务中路径输入被禁用（现有测试 + 红孪生 M01/M02/X06）。仅 R3-01（B05 失败路径）与 R3-09（重试与配置）例外。
- 锁（locks.py）：同进程第二个句柄被拒绝（L1）；持锁进程被强制结束后锁被操作系统释放（L2）；重刮与整理在同一路径上互斥。
- 状态码（B04）：GUI / CLI / CSV / JSON / 日志使用同一 `result_rows` → `status_counts`；未发现把未完成判成 SUCCESS 的映射（EXECUTED+SUCCESS 且字幕全部移动、来源提供的图片全部下载成功才是 SUCCESS；PARTIAL / CANCELLED / NOT_SELECTED 映射正确）。
- 线程（审核重点 6）：Tk 调用都在主线程（worker 结果经 `events` 队列由 `_drain` 处理；RescrapeWindow / SettingsDialog 用 `after` 轮询 future；`_RemovalSampler` 只读 lstat、只写整数属性）。未发现工作线程直接调用 Tk。
- DPAPI（F04）：ctypes 调用参数正确（`LPCWSTR` 描述、`CRYPTPROTECT_UI_FORBIDDEN`、`LocalFree` 释放输出缓冲）；往返 1000 次无异常；旧明文自动迁移；篡改密文 / 不同熵 → 中文 SettingsError，消息与异常链中无 token（`probe_r3_dpapi.py`）。
- CSV 转义（E04）：`= + - @ \t \r` 前缀加单引号；同秒导出不覆盖（JSON 以 `x` 模式创建）。
- `tests/app_rc3` 中抽查的测试没有发现断言落空或 mock 掉被测机制的“假绿”；`tools/rc3_mutation_check.py` 的 13 个门禁设计合理（同一测试在正确实现下为绿）。不足见 R3-11。

---

## 4. 审核者红孪生结果（`probes\reviewer_mutations.py`）

基线：`tests/app_rc3 + tests/app_v1`（排除依赖 docs 目录的 2 个 f02 测试）102 passed。“守护测试”= 植错后变红的测试。

| 编号 | 植错的机制 | 结果 | 守护测试 |
|------|-----------|------|---------|
| X01 | `clean_incomplete` 的 target_real（实际位置）比对 → 失效 | **全绿（无守护）** | — |
| X02 | `RunJournal.finish` 不写 `target_identity` | **全绿（无守护）** | — |
| X03 | `OrganizerSession.abandon()` 不释放记录 | **全绿（无守护）** | — |
| X04 | NOT_READY 的阻塞原因不再映射为 BLOCKED | 红 | test_rc3_status::test_b04_statuses_are_consistent_across_rows_csv_json_and_journal |
| X05 | `skip_execution` 的空选择改为 `selection=None`（会执行全部可整理条目） | 红 | test_rc3_gui_flows::test_b05_mixed_preview_retry_keeps_ready_items_and_merges |
| X06 | 预览有效性不再比对配置键 | 红 | test_rc3_gui_flows::test_b01_settings_change_invalidates_the_preview |
| X07 | `clean_incomplete` 的源身份 / 大小比对 → 失效 | **全绿（无守护）** | — |
| X08 | `finish_companions` 的字幕身份比对 → 失效 | 红 | app_v1/test_app_interruption::test_g2d_05_finish_companions_skips_a_different_file_at_the_same_path |
| X09 | CSV 转义只剩 `=`（`+ - @ \t \r` 不再转义） | **全绿（无守护）** | — |
| X10 | 重刮“计划目录与现有目录一致”检查 → 失效 | 全绿（推断无法通过正常布局触发：扫描已要求目录名 = 番号，属纵深防御） | — |
| X11 | B02“最长主名属于不在本批的视频 → 不归属”改为归给批内视频 | **全绿（无守护）**——现有测试只覆盖等长歧义；该路径由 `probe_r3_companions.py`（b.zh.srt）验证有效 | — |
| X12 | 旧明文 token 读取时不迁移 | 红 | test_rc3_f_items::test_f04_legacy_plaintext_token_is_migrated_on_read |

结论：X01、X02、X03、X07、X09、X11 所对应的机制没有测试守护（并入 R3-11）。这些机制在当前实现中经审核者探针验证是有效的，但回归时不会被发现。

---

## 5. 结论

**PASS WITH CONDITIONS**

- 未发现 P0：没有任何路径会覆盖、删除、移动用户文件或错误位置的文件（重刮、清理、补完字幕、字幕归属都经探针验证）。
- 未发现 P1。
- 条件（建议在 rc3 定版前完成）：
  1. 修复 R3-01（B05 失败 / 停止后的已消费预览），并补回归测试；
  2. 修复 R3-02（extrafanart 空目录导致的永久“缺失”与重复联网），并补回归测试；
  3. 为 R3-11 列出的三项机制补测试并纳入红孪生门禁。
- P3 项（R3-03..R3-10、R3-12、R3-13）可在 rc3 内修复或作为已知局限写入用户文档 / 发布说明（尤其 R3-03 锁的局限、R3-05 核验对话的行为）。
