# Phase 7 真实文件系统整理：设计说明（工作包 C；G2 审核输入）

```text
合同      : FFCC-FINAL-20261130 工作包 C（C1–C4）
实现      : src/fc2_organizer_app/（workflow / companions / journal / report）
复用      : P4 BatchOrchestrator.preview / execute / preview_retry / merge_retry（CLOSED，零修改）；
            P4 execution.transfer.transfer_media（字幕搬运；只读复用其 U2 代码路径）
测试      : tests/app_v1/test_app_workflow.py、tests/app_v1/test_p7_filesystem_safety.py
证据      : docs/acceptance/evidence/PHASE7_FS_SAFETY_EVIDENCE_20261130.jsonl
```

## 1. 业务闭环与所有权

```text
scan(discover_media，只读) → preview(P4 preview；元数据引擎 = 内置 Core 或 Amane P6 引擎) → 字幕计划 + 长路径检查
→ 用户确认 → 执行日志（started）→ P4 execute（同步执行器在工作线程）→ 字幕搬运（影片 SUCCESS 之后）
→ 执行日志（finished）→ 结果报告（JSON / CSV）→ 可选：P4 preview_retry → execute → merge_retry
```

* 不新建执行系统：建目录、改名、移动、NFO / 图片物化、不覆盖、跨卷校验、断点续传全部由 P4 执行器完成。
* 应用层只做：组装、字幕（关联文件）、执行日志与中断核验、长路径预检、报告与交互。
* 预览与执行一致（F13）：执行只接受同一个 P4 预览对象，P4 在执行前对每个条目重新做 preflight（源身份、目标冲突）。

## 2. 字幕 / 关联文件（EL-007）

* **归属**：只看视频源所在目录（不递归）；文件名必须为 `<视频主名><后缀>`，后缀是 `.<扩展名>` 或 `.<标记>.<扩展名>`（标记 ≤ 32 字符）；扩展名 ∈ {srt, ass, ssa, vtt, sub, idx, sup, smi}；匹配多个视频时取主名最长者，最长者不唯一 ⇒ **歧义，不归属**（预览中列出）。
* **计划**：预览时对每个 READY 条目建立计划（源路径、目标路径 = 目标媒体主名 + 原后缀、源身份快照）。
* **执行**：只在该影片 P4 执行结果为 SUCCESS 之后；先重新取源身份并与计划比较（变化 ⇒ `SKIPPED_CHANGED`）；目标必须确认不存在（ENOENT），否则 `CONFLICT`、绝不覆盖；然后调用 P4 的 `transfer_media`——与视频相同的 O_EXCL 临时文件、fsync、不覆盖发布、发布后校验、校验通过才删源、跨卷 EXDEV 自动复制。
* **失败语义**：影片未成功 ⇒ 字幕保留原处（`SKIPPED_FILM_NOT_DONE`）；字幕失败 ⇒ 该条目报告为“部分成功”、字幕保留在源处；“已发布但源未删除” ⇒ `PUBLISHED_SOURCE_KEPT`（两处都有，安全但需人工删源）。字幕可单独重试（`retry_companions`）。
* **为什么不改 P4 计划模型**：P4 执行器只接受“全新目标目录 + 单一媒体 + 生成产物”，计划 / 清单 / 预检 / 检查点 / 诊断都按单一媒体冻结；而 `transfer_media` 只读取计划的三个路径属性（`transfer.py:350-352`），可以原样复用其安全语义而不修改 CLOSED 代码。代价：字幕不在 P4 的执行检查点里，进程崩溃时由执行日志核验（第 3 节）覆盖。

## 3. 执行日志与中断后核验（C3）

* 执行前原子写入 `journal/run-*.json`（`state = started`；每个将执行条目的源 / 目标 / 源大小 / 字幕计划），结束后原子替换为 `finished`。
* 下次启动（CLI `verify` / GUI 启动提示）列出仍为 `started` 的日志，**只读**核验每个条目的磁盘状态：`not_started` / `completed` / `published_source_kept` / `directory_only` / `target_size_mismatch` / `source_and_target_missing` / `unknown`，并给出逐条指引；残留 `.fc2tmp-*.part` 临时文件被列出、不自动删除。
* 不声称自动回滚：P4 是“只前进、不覆盖”的执行器；进程退出后的恢复方式是“核验 → 按指引处理 → 重新扫描”，已完成条目因源已移走 / 目标目录已存在而不会被重复整理。

## 4. 长路径（EL-011）

`LongPathsEnabled = 0` 时，预览对每个 READY 条目计算最长计划路径（媒体 / NFO / 图片 / extrafanart 文件 / 字幕，以及 P4 在目标目录内建立的 45 字符临时文件）；≥ 260 ⇒ 该条目被排除出执行并在预览 / 结果中给出明确原因；同批其它条目照常整理。

## 5. 文件安全矩阵（C2）

| 场景 | 结果 | 方式 |
|---|---|---|
| 同盘移动 | PASS（完整、源移走） | 真实 NTFS |
| 跨盘移动 | PASS（`transfer_mode = cross_volume`，目标哈希 = 源，之后才删源；字幕同样跨卷） | 本机回环 SMB 共享的专用子目录（真实 EXDEV） |
| 目标已存在 | PASS（`target_conflict`，用户文件不变） | 真实 |
| 目标目录不可写 | PASS（`directory_create_failed errno=13`，源与字幕完整） | 真实 ACL deny |
| 文件被占用 | PASS（`media_transfer_failed errno=13`，源完整） | 真实打开句柄 |
| 磁盘空间不足 | BLOCKED（需管理员创建小卷）；由 P4 的 ENOSPC 注入测试覆盖执行器行为 | — |
| 网络目录中断 | BLOCKED（需管理员停止共享）；由 P4 的 errno 注入测试覆盖 | — |
| 程序异常退出 | PASS（复制 192 MB 途中强制结束进程：源完整，核验为 `directory_only` + 残留临时文件被报告） | 真实 TerminateProcess |
| 重复执行 | PASS（源已空；再放入同号文件 ⇒ 预览阻塞，不覆盖） | 真实 |
| 字幕归属 | PASS（不串入其它作品；歧义不归属；无关字幕保留） | 真实 |
| 多轮批次冲突 | P4 preflight 在执行前重新验证源身份与目标冲突（CLOSED P4 测试 S-10 / S-11） | 复用 |
| 路径变化 | PASS（预览后被修改的字幕 ⇒ 跳过；P4 对媒体做同样的源身份复核） | 真实 |
| 超长路径 | PASS（明确原因，未超限条目照常） | 真实 |

所有破坏性测试只使用 `tmp_path` 与回环共享中的一次性子目录（合成文件），测试结束删除；没有接触任何正式媒体库。
