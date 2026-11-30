# G2 独立审核：Phase 7 真实文件系统整理流程与文件安全

```text
结论          : FAIL（2 个 P1，4 个 P2，6 个 P3；无 P0）
审核者        : independent review agent (G2), no authorship of the code
审核提交      : 8bc01379792f69d84d55808c166bfdf82485122b（git rev-parse HEAD）
              工作区另有开发者未提交改动（LESSONS_LEARNED.md、tests/app_v1/test_app_amane_scale.py、
              docs/acceptance/evidence/PHASE8_RC1_50ID/），均不在 G2 范围内，未审核；范围内文件与 HEAD 一致。
范围          : src/fc2_organizer_app/{workflow,companions,journal,report}.py 及 cli.py / gui.py 的驱动方式；
              tests/app_v1/；docs/P7_ORGANIZE_DESIGN.md；PHASE7_FS_SAFETY_EVIDENCE_20261130.jsonl；
              P4 执行器（CLOSED）只读，用于判断应用层的假设。
日期          : 2026-11-30
实验目录      : C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g2\（scripts\ 为实验脚本，runs\ 为一次性合成现场）
              全部只使用合成小文件；未触碰 C:\smb、其它盘或任何真实媒体库；未联网（Lab 的 MockTransport + 脚本化来源）。
```

## 0. 结论摘要

文件层面的“不覆盖、不丢源”是成立的：P4 执行器的无替换发布、发布后校验、校验后才删源、执行前重新 preflight 在我所有实验中都守住了，
我没有找到任何会覆盖用户文件或丢失源文件的路径。

但合同里两条可验证要求没有做到：

1. **中断后核验会把未完成的条目报告为“已完成：无需处理”**（G2-01）。`verify_run` 只看视频本体，不看 NFO / 图片，也不看执行日志里已经记录的字幕计划。
   在“视频已移动、NFO 尚未写入”这一点崩溃时，核验给出 `completed / 已完成：无需处理`，而 NFO、海报、字幕都没完成，字幕被留在源目录且再也不会被扫描到。
2. **中断不会中断**（G2-02）。应用从不把 `CancellationToken` 交给 P4；CLI 的 Ctrl+C 与 GUI 的“仍要退出”都不能阻止 P4 继续整理剩余的全部条目
   （GUI 关窗后进程在无窗口状态下继续移动文件）。由于字幕搬运排在整个批次之后，整批字幕都被留在源目录，随后核验又全部报告为“已完成：无需处理”。

这两点叠加起来，正是合同所说的“取消 / 中断被报告为完成、状态不可核验”。因此判定 FAIL。

## 1. 运行的测试

| 命令 | 结果 |
|---|---|
| `python -m pytest -q -p no:cacheprovider tests/app_v1 -rs`（PYTHONUTF8=1） | **18 passed，0 skipped**，1.56 s。跨卷（回环 SMB）与强制结束进程两个用例都实际运行，没有被 SKIP |
| `pytest tests/unit/execution/test_execution_transfer_failures.py tests/unit/execution/test_execution_directories.py tests/unit/materialization/test_materialization_failures.py -k "ENOSPC or enospc or full or space or EIO or eio or read or write"` | 44 passed，181 deselected（用来核实开发者引用的 P4 errno 注入覆盖确实存在且能通过） |

## 2. 安全矩阵逐行评估

| # | 场景 | 评估 | 依据 |
|---|---|---|---|
| 1 | 同卷移动 | CONFIRMED | `test_full_loop_moves_video_artifacts_and_subtitles_and_keeps_unrelated_files`（真实 NTFS tmp_path）；P4 Windows 用 `os.rename` = 不带 REPLACE_EXISTING 的 MoveFileExW（transfer.py:271-280） |
| 2 | 跨卷移动 | CONFIRMED | `test_c2_cross_volume_move_verifies_content_before_removing_source` 本次实际运行（0 skipped）；证据第 1/7/13 行 `transfer_mode=cross_volume`；目标哈希 = 源 |
| 3 | 目标已存在 | CONFIRMED | 预览后、执行前占用目标 ⇒ `create_directory/target_conflict`，用户文件不变（证据第 2 行）；字幕层 `move_companion` 只在 ENOENT 时继续（companions.py:156-160），发布本身也不替换 |
| 4 | 目标不可写 | CONFIRMED | 真实 icacls deny ⇒ `directory_create_failed errno=13`，源与字幕都在（证据第 3 行） |
| 5 | 文件被占用 | CONFIRMED（附 G2-06） | 源完整；但 P4 已建好目录 ⇒ PARTIAL。该残留目录跨会话无法续传、也没有指引，见 G2-06 |
| 6 | 磁盘满 | BLOCKED-justified | 不用管理员权限做不出真实的小卷（VHD / 配额 / RAM 盘都需要管理员；填满现有盘不可接受）。引用的 P4 ENOSPC 注入是真实存在的：test_execution_directories.py:232（建目录）、test_materialization_failures.py:89（产物写入）、test_execution_transfer_failures.py:299（媒体写入），都能通过。应用层自己的写入（执行日志 `finish`、报告导出）没有覆盖，见 G2-11 |
| 7 | 网络中断 | BLOCKED-justified（附 G2-12） | 停掉共享确实需要管理员。P4 的 EIO 注入真实存在（transfer_failures 162/269/275/350 等：源 fstat / read / fsync）。Windows 的 WinError 64 映射为 errno 22（EINVAL，已实测），P4 按“所在阶段”分类，不依赖具体 errno，所以这些注入能代表真实网络错误。不过有一种不需要管理员的近似办法没有尝试，见 G2-12 |
| 8 | 程序异常退出 | **NOT CONFIRMED** | 唯一测过的崩溃点（跨卷复制途中）结果正确。另一个崩溃点（媒体已移动、产物未写）核验给出 `completed / 无需处理`（实验 E1），见 G2-01 |
| 9 | 重复执行 | CONFIRMED | `test_c2_rerun_never_reorganizes_or_overwrites` |
| 10 | 字幕 | CONFIRMED（归属核心规则）；有例外 | 歧义不归属、最长主名优先、子目录不归属、大小写不敏感都已实测（E6）。例外：G2-04（PARTIAL 时留在源目录）、G2-07（未被发现的同名分段 / 标记段是另一个番号）；中断时整批滞留见 G2-01/02 |
| 11 | 预览后路径变化（re-preflight） | CONFIRMED | 字幕：`test_subtitle_changed_after_preview...`；媒体：实验 E7（追加内容 / 删除 / 同大小替换 ⇒ 分别 `source_changed / source_missing / source_changed`，零写入，替换进来的文件完好） |
| 12 | 超长路径 | CONFIRMED（附 G2-08） | 实验 E5：最长计划路径 259 ⇒ 不标记且执行 SUCCESS；260 ⇒ 被排除。45 字符的临时文件名与 transfer.py:68-69 / atomic.py:62-63 一致。例外：非 BMP 字符导致计数偏小，见 G2-08 |
| 13 | 取消 / 中断 | **NOT CONFIRMED** | 界面上没有取消入口；Ctrl+C 与关闭窗口都不会停止 P4（实验 E3 / E3b），见 G2-02 |
| 14 | 预览 = 执行 | CONFIRMED | 执行使用同一个 P4 预览对象；F13 断言；日志条目取自预览 |
| 15 | 只重试合格项 | CONFIRMED（附 G2-06 / G2-09） | P4 `preview_retry` 默认范围 = 除 NONE 以外的所有类型（retry.py:84）；E2 中 RESUME 正确完成；测试验证了只重试失败项 |

## 3. 发现

### G2-01（P1）中断后核验只看视频本体，把未完成的条目报告为“已完成：无需处理”

- **FACT**：`journal.verify_run`（journal.py:115-139）只对 `source_path / target_media_path / target_directory` 做 lstat；条目里的 `companions`（workflow.py:204-205 已写入日志）从未被读取；NFO / 图片也不在日志里。
- **FACT（实验 E1，`scripts/exp_crash_after_media.py`）**：子进程在 P4 进入 NFO 单元时 `os._exit(9)`，这时媒体已经移动。`ffcc verify` 输出
  `[completed] …FC2-PPV-1000811.mp4 → …FC2-1000811.mp4  已完成：无需处理。`；实际磁盘状态：库里只有 `FC2-1000811/FC2-1000811.mp4`，没有 NFO / poster / fanart / thumb / extrafanart，
  字幕 `FC2-PPV-1000811.srt` 仍在源目录，而日志里明明记录着它的计划。
- **FACT（E3）**：Ctrl+C 之后，5 个条目全部核验为 `completed / 无需处理`，5 个字幕全部留在源目录。
- **INFERENCE**：视频离开源目录之后，重新扫描再也找不到这些字幕（`find_companions` 只看本批视频所在目录）；库里的条目因为目标目录已存在而被 preflight 阻塞，NFO 也无法补齐。用户既没有工具路径可以恢复，又被明确告知“无需处理”。
- 设计说明第 2 节写着“字幕不在 P4 的执行检查点里，进程崩溃时由执行日志核验（第 3 节）覆盖”——这个说法与代码不符。
- **修复建议**：日志记录每个条目的完整计划产物（NFO / 图片 / extrafanart 路径与字幕计划）；`verify_run` 逐项核验，产物或字幕缺失时给出新状态（例如 `media_only` / `companions_pending`），并给出具体指引（列出留在源目录的字幕和应移动到的目标路径；能做到的话，提供“补搬字幕”的只追加操作）。`COMPLETED` 只在全部计划效果都存在时才给出。

### G2-02（P1）中断（Ctrl+C / 整理中关闭窗口）不会停止 P4；整批字幕被跳过

- **FACT**：`OrganizerSession.execute` 有 `cancel` 参数，但 cli.py:194 / 209 和 gui.py:290 / 319 都不传；GUI 没有取消按钮。P4 只在“准入”时检查取消（orchestration/execute.py:205、277）。
- **FACT（E3，`scripts/exp_interrupt.py`，与 CLI 相同的 `asyncio.run` 驱动方式）**：每个媒体传输放慢到 1 s，在 t=1.5 s 发出 Ctrl+C。之后 P4 继续移动全部 5 部影片（最后一次在 t=5.10 s），`KeyboardInterrupt` 到 t=5.11 s 才交回调用方（CLI 这时才打印“已中断”）。`_move_companions` 一次也没运行，5 个字幕留在源目录，日志保持 `started`。
- **FACT（E3b，`scripts/exp_gui_close.py`，直接使用 `gui._LoopThread` 并复现 `on_close` 的步骤）**：在 T+1.9 s“关闭窗口”之后，进程又在无窗口状态下移动了 4 部影片，最后在 T+5.6 s 退出；字幕全部留在源目录。原因是：`to_thread` 的工作线程不是守护线程，解释器退出时会等它跑完。
- **INFERENCE**：GUI 对话框写的是“现在退出可能中断整理（可稍后用‘核验’检查）”。如果用户立即重新打开程序并按核验指引操作（例如“删除只建立了目标目录的目录”），后台进程可能还在往这些目录里写。我没有构造出这样会丢数据的路径（P4 有身份复核），但核验结果在那段时间里会不断变化，并不可信。
- **修复建议**：CLI 与 GUI 都要创建 `CancellationToken`。CLI 在 SIGINT 时置位（停止准入、等待正在执行的条目结束），GUI 提供“取消”按钮，并在关窗时置位、等待工作线程结束后再退出。字幕改为“每个条目 SUCCESS 后立即搬运”，不要等整批结束后统一搬运。被取消的条目报告为“已取消”。

### G2-03（P2）“标记为已核验”无效：记录永远处于待核验状态

- **FACT**：cli.py:225 与 gui.py:344 用 `path.with_suffix(".reviewed.json")` 改名，得到 `run-…reviewed.json`，它仍然匹配 `pending_runs` 的 `glob("run-*.json")`（journal.py:88），而内容 `state` 仍是 `started`。
- **FACT（E4，`scripts/exp_mark_reviewed.py`）**：第一次 `--mark-reviewed` 之后，待核验列表是 `run-…-e7a442a8.reviewed.json`；第二次之后变成 `…reviewed.reviewed.json`。`doctor` 和 GUI 启动时的提示永远不会消失。
- **修复建议**：改写日志里的 `state = "reviewed"`（原子写），或者移到 `journal/reviewed/` 子目录；`pending_runs` 只认 `state == "started"`，并补充对应测试。

### G2-04（P2）P4 PARTIAL 且媒体已移动时，字幕被留在源目录，报告措辞与实际状态不符

- **FACT**：P4 单元顺序是 建目录 → 移动媒体 → NFO → 图片（execution/models.py:267-274）。`_move_companions` 只在 SUCCESS 时搬字幕（workflow.py:222）。
- **FACT（E2，`scripts/exp_partial_after_media.py`）**：NFO 单元失败（`target_conflict`）⇒ PARTIAL；媒体已经在库里、源已经删除；字幕状态是 `skipped_film_not_done`，报告行是
  `未完成（可续传） | 部分完成（已完成的步骤见结果，可续传） | FC2-PPV-1000801.zh.srt: 影片未完成，字幕保留原处`。
  报告里没有任何字段说明“影片已经移到库里”。report.py:111 的注释写着“源文件仍在”，与这一情况不符；原因文本说“已完成的步骤见结果”，但报告并没有列出已完成的步骤。
- 同一会话里 RESUME 能补齐（E2 第 2 轮字幕 `moved`）；但跨会话就不行（G2-06），这时字幕会和影片永久分离。
- **修复建议**：只要媒体效果是 `MEDIA_PUBLISHED + SOURCE_REMOVED`，就搬运字幕（字幕只依赖媒体，不依赖 NFO / 图片）；报告在 PARTIAL 时写明“影片已在目标 / 源仍在原处”，并列出缺失的产物。

### G2-05（P2）合并重试结果后，完全成功的条目被报告为“部分成功”

- **FACT**：`OrganizerSession.merge` 直接拼接两轮的 `companion_outcomes`（workflow.py:243），`_result_status` 只要发现任意一条非 MOVED 的记录，就判为“部分成功”（report.py:109-110）。
- **FACT（E2）**：重试后合并结果的 `outcome = success`，但这一行是 `部分成功 | FC2-PPV-1000801.zh.srt: 影片未完成，字幕保留原处; FC2-PPV-1000801.zh.srt: 已移动`。同一份报告里的批次结论和条目状态互相矛盾，旧的那条“字幕保留原处”也已经不成立。
- **修复建议**：合并时按 `(item_index, source_path)` 取最新一轮的结果，替换旧结果。

### G2-06（P2）“可续传”只在同一会话内成立；重启之后残留状态没有记录、也没有指引

- **FACT**：P4 的 RESUME 材料只存在于进程内（journal.py:7-8 也承认这一点）。这一轮的日志已经 `finished`，所以 `verify` 不会列出它。
- **FACT（E8，`scripts/exp_resume_cross_session.py`）**：源文件被占用 ⇒ `未完成（可续传）`，库里留下空目录 `FC2-1000881`，待核验日志为 0。新会话重新扫描并预览 ⇒ `阻塞 | 执行前检查未通过（目标已存在 / 源已变化等）`。导出的 CSV / JSON 仍然写着“可续传”，可程序重启后已经无法续传；没有任何地方告诉用户这个空目录是本程序建立的、可以删除。
- GUI 中，只要在出结果之后点击“扫描”或“预览”，就会把 `self.run`（续传材料）清空（gui.py:250、272），没有任何提示。
- **修复建议**：只要结果里含 PARTIAL / FAILED 且有效果，就保留这个日志（或在 `finished` 日志里标记 `needs_attention`），让核验能列出这些条目并给出指引；报告措辞改为“可在本次会话中续传”；GUI 在丢弃可续传的结果之前先确认。

### G2-07（P3）字幕归属：标记段未做校验

- **FACT（E6，`scripts/exp_attribution.py`）**：`FC2-PPV-1000851.mp4` 旁边有一个未被发现的分段 `FC2-PPV-1000851.cd2.rmvb`（`.rmvb` 不在 `DEFAULT_SUPPORTED_EXTENSIONS` 里），它的字幕 `FC2-PPV-1000851.cd2.srt` 被归属到第 1 段，会被搬成 `FC2-1000851.cd2.srt`，而第 2 段视频留在源目录。名称刻意构造的 `FC2-PPV-1000855.FC2-PPV-1000856.srt` 会被归属到 1000855。
- **INFERENCE**：后者在现实中很少见；前者（老的多分段下载）是可能出现的，但属于同一个番号。
- **修复建议**：标记段只接受语言 / 字幕标记的白名单格式（例如 2–8 位字母和 `-`、`forced`、`sdh`），或者拒绝含数字 / 番号的标记段；目录里存在任何同主名前缀的非字幕文件（不论扩展名）时视为歧义。

### G2-08（P3）长路径预检按码点计数，没有按 UTF-16 单元计数

- **FACT**：workflow.py:175-184 使用 `len(str)`。E5：库路径末尾是一个 U+1F600，`len()=189`、UTF-16=190，预检认为最长路径是 259 而没有标记；实际执行结果是 PARTIAL `materialize_extrafanart / artifact_temp_create_failed / errno 2`，这时媒体已经移动。这正是 EL-011 想避免的“以不准确的原因失败”。
- **修复建议**：按 `len(p.encode("utf-16-le")) // 2` 计算。

### G2-09（P3）字幕单独重试在界面上不可达

- **FACT**：`retry_companions`（workflow.py:228）没有被 cli.py / gui.py 调用。影片成功、字幕 CONFLICT / FAILED 时，`retryable` 为空，重试按钮不可用。设计说明第 2 节写着“字幕可单独重试（retry_companions）”。
- **修复建议**：在 CLI / GUI 中提供入口，或者修改设计说明，并在报告中给出手工处理的指引。

### G2-10（P3）报告措辞细节

- `EXECUTION_FAILED` 的文本固定为“执行失败（源文件保留）”。E7 中源已经被外部删除（`source_missing`）时也显示“源文件保留”。
- `CompanionStatus.FAILED` 的文本固定为“移动失败，源保留”。但在原子 rename 后发布校验不一致的情况下（transfer.py:204-217），字幕已经被改名到目标位置，`move_companion` 会把它归为 FAILED（companions.py:171-174）。
- CLI / GUI 的确认数量 `s.ready` 包含已被长路径排除的条目；被排除的条目在结果中显示为“未选择”（原因栏是正确的）。

### G2-11（P3）应用层的其它小问题

- CLI 缺少 GUI 已有的“库位于源目录内”检查（gui.py:227-228 有，cli.py 没有）。INFERENCE：P4 会因为目标已存在而阻塞，不会造成损失。
- 执行日志 `finish()` 或报告导出遇到 OSError（例如配置目录所在盘已满）时，CLI 的 `main` 不会捕获（cli.py:296 只捕获三类业务异常），会打印 traceback；日志保持 `started`，可以核验。
- 证据 JSONL 没有提交号 / 时间戳，同样的 6 个场景重复了 3 次，无法和具体提交对应起来。

### G2-12（P3）网络中断：存在不需要管理员权限的近似做法

- 用 `net use X: \\127.0.0.1\smb`（不需要管理员）映射盘符，在跨卷复制途中执行 `net use X: /delete /y`，可以强制断开本会话的句柄，近似模拟网络中断。我没有执行，因为这会触碰另一个项目所在的共享，不在授权范围内。应用层的 `UNKNOWN` 核验路径也没有测试。BLOCKED 的说法基本诚实（“停止共享需要管理员”是真的），但“只能这样做”不完全准确。

## 4. 已核实且无问题的点（FACT）

- 无覆盖：媒体（Windows `os.rename` 无替换标志）、产物、字幕（ENOENT 前置检查 + 同一个无替换发布原语）。实验中没有出现任何覆盖。
- 无源丢失：E1 / E2 / E3 / E3b / E7 / E8 中，源要么仍在原处，要么已经过校验并发布到目标；替换进来的同名文件（E7）没有被删除。
- 执行前重新 preflight：媒体在预览之后被修改、删除或替换，都会在建目录之前被拒绝（E7）。
- 长路径 259 / 260 边界正确（E5）；45 字符的临时文件名与 P4 一致。
- 日志写入是原子的（tmp + fsync + `os.replace`）；崩溃在写入途中时，原日志保持 `started`。
- 字幕归属：歧义不归属、最长主名优先、大小写不敏感、子目录不归属、`.idx/.sub` 成对（E6 + 现有测试）。
- 重试范围：只包含 retry_kind ≠ NONE 的条目（P4）；RESUME 在同一会话内能补齐（E2）。

## 5. 复现

所有实验脚本在 `C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g2\scripts\`：
`exp_crash_after_media.py`（E1）、`exp_partial_after_media.py`（E2）、`exp_interrupt.py`（E3）、`exp_gui_close.py`（E3b）、
`exp_mark_reviewed.py`（E4）、`exp_longpath.py`（E5）、`exp_attribution.py`（E6）、`exp_repreflight.py`（E7）、`exp_resume_cross_session.py`（E8）。
运行方式：`cd` 到该目录，设置 `PYTHONUTF8=1`，用 `venv-ffcc-dev` 的 python 运行。脚本只在 `runs\` 下建立一次性合成现场。部分实验通过包装 P4 函数来注入时序（放慢传输、在 NFO 单元前退出或制造冲突），没有修改仓库文件。

## 6. 放行条件

G2-01 与 G2-02 修复并补充回归测试之后，可以复审：至少覆盖“媒体已移动、产物未写时崩溃”“批次中途取消”“关窗时等待或取消”三种情况的核验与报告。G2-03 至 G2-06 建议在同一轮一起修复，因为它们都影响“中断 / 部分完成之后用户能否看清并处理实际状态”。
