# FFCC 1.0.0rc5 独立审查报告

* 审查范围：`git diff 548cacb..cb67a14 -- fc2-organizer`（548cacb = 已交付 rc4；cb67a14 = rc5），25 个文件，+1237 / -78
* 审查检出：`C:\Users\ctgVD\.claude\jobs\0ed502ad\tmp\review-cb67a14`（只读，未修改任何产品代码，未提交 / 推送）
* 日期：2026-12-01
* 审查者：独立审查（未参与编写 rc5）
* 环境：Windows 11，开发 venv CPython 3.14.10 / Pillow 12.3.0，`PYTHONUTF8=1`，`-p no:cacheprovider`

## 0. 执行的命令与结果

| 命令 | 结果 |
|---|---|
| `python -m pytest -p no:cacheprovider -q tests/app_rc5 tests/app_rc4 tests/app_rc3 tests/app_v1 tests/amane_batch/test_amane_batch_scope_gate.py` | **273 passed**（48 s），输出见 `pytest_main.txt` |
| 其余测试目录（`tests` 去掉上述四个应用层目录，`-x`） | 见第 5 节（`pytest_full.txt`） |
| `exp_multipart.py`（真实 P4 链路，tmp 目录，合成文件） | E1 / E2 / E3 / E4 / E5 复现，输出 `exp_multipart_out.txt` |
| `exp_crash.py`（模拟 P4 发布后、改名前进程崩溃，再“核验 / 补完”） | 复现 R5-01 |
| `exp_hidden_rows.py`（第 1 段取不到元数据时报告的行数） | 复现 R5-05 |
| `exp_settings.py` / `exp_g8.py`（G8 门禁配置在 rc5 下的加载结果与自检判定，网络为模拟） | 复现 R5-02 |
| `exp_live.py`：真实联网，共 **4 个**纯文本请求，间隔 ≥ 3.5 s，不取图片 | ppvdatabank FC2-4918854 成功；javarchive FC2-4824605 搜索 + 文章成功；fc2db FC2-4824605 在本机网络返回正常页面（非验证页），`is_challenge_page=False` |

所有脚本与输出都在 `C:\Users\ctgVD\.claude\jobs\0ed502ad\tmp\review5-scratch\`。

## 1. 结论

**FAIL**：有 1 个 P1、3 个 P2。

P1（R5-01）出在 rc5 明确要求的恢复路径上：P4 发布后、改名前中断，用“核验中断的整理 → 补完”恢复时，第 2..N 段的字幕会被改名成第 1 段的字幕（`-cd3.zh.srt` 变成 `-cd1.zh.srt`），而核验随后报告 `COMPLETED`。这是错误放置，同时报告了虚假的成功。

“不覆盖、不丢源文件”这两条在我的全部实验中都成立：没有发现覆盖，也没有发现源文件丢失。Core / P4 零改动，V-SCOPE 门禁通过。

## 2. 发现

| ID | 严重度 | 位置 | 缺陷 | 具体场景 | 证据 | 建议修复 |
|---|---|---|---|---|---|---|
| R5-01 | **P1** | `src/fc2_organizer_app/journal.py:494-496`（`_finish_companions` 字幕分支） | 补完时，字幕的目标后缀用**整部作品的** `target_media_path`（`-cd1`）的主名长度从记录的目标名中截取，再挂到 `-cd1` 下。第 2..9 段的字幕因此被搬成第 1 段的字幕。 | 作品有 3 段，第 3 段有 `FC2-X-3.zh.srt`。P4 发布 `FC2-X.mp4` 后进程崩溃（改名失败后会话结束也一样）。用户执行“核验 → 补完”后，字幕落在 `FC2-X\FC2-X-cd1.zh.srt`（应为 `-cd3.zh.srt`），结果是 `moved`，再次核验为 `completed`。如果第 1 段本身也有 `.zh.srt`，则第 3 段的字幕报“冲突”，留在原处（不覆盖）。 | `exp_crash.py` 输出：`finish: [... ('FC2-1700901-3.zh.srt', 'moved')]`；`LIB after: ... 'FC2-1700901/FC2-1700901-cd1.zh.srt' ...`（没有 `-cd3.zh.srt`）；`verify after: completed`。原因：日志中的 companion 只记录 source / target / kind，没有记录所属分段的媒体路径。会话内的 `_retry_companions` 用 `plan.target_media_path`（各段自己的目标），所以是正确的；只有跨会话补完出错。rc5 测试 `test_an_interrupted_multipart_organize_is_verified_and_finished` 的第 2 段没有字幕，所以没有发现。 | 字幕的 companion 记录所属媒体目标（例如 `"media_target": c.target_media_path`），补完时用它；或者对任何 companion 都直接按记录的 `target` 用 `plan_transfer(kind="subtitle")` 搬运（与分段一样）。补一个测试：第 2/3 段带字幕，崩溃后补完。 |
| R5-02 | P2 | `tools/rc4_release_gate.py:226-240`（G8）× `src/fc2_organizer_app/settings.py:168-171` | G8 写入的 `settings.json` 只列出 3 个 Core 来源（fc2db 指向不存在的主机、javdb / av123 停用），用来制造“所有来源不可达”。rc5 读取旧配置时会自动追加 `ppvdatabank`、`javarchive` 并启用，于是自检会去连接这两个真实网站，G8 的前提不再成立，G8 必然判 FAIL。 | 在能访问 ppvdatabank 的网络上：network 结论为 PASS（“真实联网正常：可用来源 ppvdatabank”），自检退出码为 0。ppvdatabank 没有测试作品时：summary 为“程序可以联网，但没有来源返回可用数据”。两种情况都不满足 G8 的 `network FAIL 且含“无法连接任何来源网站”`。 | `exp_settings.py`：加载后来源为 `fc2db_net(unreachable) / javdb off / av123 off / ppvdatabank True / javarchive True`。`exp_g8.py`（网络模拟）：两种情况下 `G8 predicate ... False`。rc5 未重跑门禁（CHANGELOG 只说 G6 增加多分段样本）。 | G8 的配置显式列出 5 个来源并停用 ppvdatabank / javarchive（或让这两个也指向不可达主机）；修改后实际跑一次完整门禁。 |
| R5-03 | P2 | `src/fc2_organizer_app/workflow.py:392-404, 431-439`；`multipart.py:analyse` | 第 2..N 段不交给 P4，也不经过应用层的逐条检查。rc3 F03（文件名含多个不同番号 ⇒ 无法确定作品，不整理）只检查第 1 段，被隐藏的分段可以带着第二个番号被整理进本作品。 | `FC2-PPV-1700401-1.mp4` + `FC2-PPV-1700401-2 FC2-PPV-2800402.mp4`：第 2 段被移成 `FC2-1700401\FC2-1700401-cd2.mp4`，报告为“成功 2 / 2 段已入库”。对照组 E1b 中，第 1 段带两个番号时整组被阻塞。 | `exp_multipart.py` E1 / E1b 输出。 | 在 `analyse`（或 `_reason`）中对每个成员调用 `distinct_numbers`：只要有一个成员含多个番号，整组不算完整分段组，并写明原因。 |
| R5-04 | P2 | `src/fc2_organizer_app/report.py:262-268`（`result_rows`） | 多分段作品的已入库段数在 P4 执行失败时也把第 1 段算作“已入库”：`target` 在 `-cd1` 与 P4 发布路径都不存在时取 `final`，于是 `moved + 1`。 | P4 执行第 1 段失败（例如预览后目标目录被创建，或第 1 段源文件被移走），媒体库是空的，3 个源文件都在原处。报告状态为 FAILED，但“缺口”写“多分段作品：**1 / 3 段已入库**”，目标显示 `FC2-X-cd1.mp4`。用户可能据此认为第 1 段已入库，从而删掉源文件。反过来，P4 PARTIAL（`FC2-X.mp4` 已发布但未改名）时又会少算一段（显示 0 / N）。 | `exp_multipart.py` E2：`RESULT ... FAILED | 失败 | FC2-1700501-cd1.mp4 | 多分段作品：1 / 3 段已入库`，`LIB []`；E3 同理。 | 只在实际存在时计数：`(1 if lexists(final) or lexists(published) else 0)`；两者都不存在时目标列显示空或“未入库”；第 1 段仍为 `<番号>.<ext>` 时如实写“第 1 段已入库，未改名”。 |
| R5-05 | P3 | `report.py:160-176`；`workflow.py:403`（`multipart_targets` 只在 READY 时建立） | 完整分段组被折叠成一行后，第 1 段不是 READY 时（取不到元数据、P4 阻塞、F03 阻塞等），第 2..N 段在预览和结果报告中**完全不出现**，那一行也不说明这是 N 段作品。 | 4 个文件（3 段作品 + 1 个普通作品），3 段作品取不到元数据：报告只有 2 行，第 2、3 段的文件名在报告中找不到。Owner 的真实情况（fc2db 受限、作品取不到资料）正是这种。 | `exp_hidden_rows.py`：`discovered files: 4`，`preview rows: 2`，`result rows: 2`。E1b 同样只有 1 行。 | 只要 `part_sets` 中有该条目，就在原因或缺口中写“多分段作品共 N 段：<文件名…>，整组未整理、源文件保留”，与状态无关。 |
| R5-06 | P3 | `src/fc2_organizer_app/multipart.py:30-32`（`_INFO_RE` 接受 `(k)`） | 浏览器重复下载的命名 `X (1).mp4`、`X (2).mp4` 被当成完整的 2 段作品，整理为 `-cd1` / `-cd2`。rc4 文档原本把 `(1)` 列为“可能是重复副本”。 | 用户已把原文件 `X.mp4` 移走，只剩 `X (1).mp4` 和 `X (2).mp4`（同一份内容）：媒体库中出现一部“2 段”作品，播放器会连续播放两遍。 | `exp_multipart.py` E5：`SUCCESS ... 多分段作品：2 / 2 段已入库`。 | 完整分段组不接受纯括号写法 `(k)`（只接受 `-k` / `_k` / `cdk` / `partk` 等）；或者成员大小完全相同时判为疑似重复，不整理。 |
| R5-07 | P3 | `src/fc2_organizer_app/workflow.py:543-568`（`_move_companions`）；`companions.py:254` | 某一段在执行时搬运失败（源变化 / 冲突），其余段照样搬入，媒体库中留下有缺口的分段序列（例如 `-cd1`、`-cd3`），Kodi / Jellyfin 会把它当成完整作品连续播放。另外，分段失败的说明文字是“源字幕已变化或不存在”（分段是视频）。 | 预览后第 2 段被改写，结果为 PARTIAL；媒体库有 `cd1`、`cd3`，`cd2` 留在源目录。报告如实写了 PARTIAL，可以重试，所以只记 P3。 | `exp_multipart.py` E4。 | 执行 P4 前先对第 2..N 段重新做身份快照，有任何一段变化就整组不执行；或者按序号搬运，遇到第一个失败就停止后续段。失败说明按 `plan.kind` 区分文字。 |
| R5-08 | P3 | `tools/rc4_release_gate.py:162-164`（G5）；`engines.classify_source_result` × `source_javarchive` | ① G5 要求所有自检项都为 `PASS`；rc5 引入 `WARN` 后，只要有来源受限（例如在 Owner 那样的网络上 fc2db 受限），G5 就判 FAIL，而产品本身并没有问题。② JavArchive 从不取图片，所以它的“来源测试”永远是“可访问，但返回数据不完整（缺标题或图片）”，设置页和自检会长期显示误导性的结论。 | 门禁机网络中 fc2db 返回验证页时，G5 FAIL；用户在设置页测试 javarchive 时看到“不完整”。 | 代码阅读（G5 判定式；`classify_source_result` 的 `complete` 要求有图片）。 | G5 接受 `WARN`，同时把 warning 写进门禁证据；对“仅标题”的兜底来源，测试结果按“只要求标题”判定，或者单独说明。 |

## 3. 各审查项结论

### 3.1 多分段整理（multipart / workflow / journal / report / rescrape）

* 识别（`analyse` / `_reason`）：缺段、重复序号、写法不一致、不同目录、不同扩展名、有不带后缀的同号文件、从 0 开始，这些情况都会阻塞，并按序号排序。rc5 测试矩阵与我的阅读结论一致。问题在于隐藏成员没有经过 F03 检查（R5-03），以及 `(k)` 写法有误判的风险（R5-06）。
* 执行：第 1 段交给 P4。P4 要求目标目录不存在（`preflight` 的 `TARGET_DIRECTORY_EXISTS` / `directories` 的 `TARGET_CONFLICT`），所以 `-cdK` 不会和已有文件冲突。`rename_part_one` 先检查 `lexists`，再用 Windows `os.rename`，不会覆盖。第 2..N 段经 `plan_transfer` → `move_companion`（身份复核、ENOENT 才写、传输原语校验后才删源）。只有 SUCCESS 才改名并搬运；PARTIAL 时不动 P4 拥有的目录（保护续传清单）。在 E2 / E3 / E4 / 崩溃实验中，源文件都没有丢失，也没有发生覆盖。
* 报告：在 P4 失败时多分段段数统计出错（R5-04）；第 1 段不是 READY 时其余段不可见（R5-05）。
* `next_window`：同号文件会被并入同一轮，剩余数计算正确。
* RunResult / merge / retry：多分段状态都被携带下来；会话内的 `retry_companions` 先补改名，再按各段自己的目标路径搬运，逻辑正确。
* 日志与崩溃恢复：`published_media_path` 使“已发布未改名”被正确识别为 `COMPLETED_WITH_GAPS`，补完时先改名再搬运分段（`exp_crash.py` 中分段恢复正确）。但字幕分支有 R5-01。
* rescrape `_multipart_layout`：完整的 `<番号>\<番号>-cd1..N` 布局只列第 1 段，不会被判成重复；不完整布局回到单文件规则，判为“不在整理布局中”（不处理，偏保守）。没有发现写错位置的情况（NFO / 图片路径按番号生成）。

### 3.2 Cloudflare 验证页（challenge.py）

* 判定需要同时满足两点：页面开头 4000 字符内的 `<title>` 以验证页标题开头，并且有 Cloudflare 标记（任意标记或 `server: cloudflare`）。只添加 `cf-mitigated: challenge` 头，由 Core 已有规则判为 BLOCKED；不重试、不执行脚本、不改 UA / Cookie，没有绕过行为。
* 实测：fc2db 真实作品页（本机网络，200，`server: cloudflare`，含 Turnstile）的 `<title>` 是**卖家写的作品标题**（不是测试夹具中的 `[FC2-PPV-…] … | FC2DB`），`is_challenge_page=False`，解析成功。
* 残余风险（未列为发现）：经 Cloudflare 提供的作品页，如果卖家标题恰好以 “Please wait” / “One moment, please” 开头，会被误判为受限。Core 对 “Just a moment” 本来就有同样的问题，概率很低。注意：测试夹具 `FC2DB_REAL` 的标题格式与真实页面不同，没有覆盖“标题就是作品名”的真实情形。

### 3.3 新来源（ppvdatabank / javarchive / sources / engines / settings）

* PPVDataBank：要求商品编号 `aid` 与请求的番号一致，否则返回 INVALID_RESPONSE；缩略图只接受同一番号的 `ppvdatabank.com/article/<digits>/img/thumb.*`。实测 FC2-4918854 的标题、日期、时长、卖家、缩略图都解析正确。
* JavArchive：搜索确实是模糊的（实测搜索页有 12 处链接含目标番号，同时混有大量其它作品的链接）。`article_path` 要求路径中是 `FC2-?PPV-<digits>-`，完全一致（不会把前缀相同的番号当成同一部）；文章页的 `<h1>` 番号不一致时返回 INVALID_RESPONSE。文章 URL 只由同一站点的相对路径拼成，不跟随下载或外部链接，不取图片。实测 FC2-4824605 的 2 个请求都成功，只取到标题。
* `FallbackEngine`：只在常规结果 `metadata is None` 时查询兜底来源，有测试覆盖。兜底成功时返回的结果只有 javarchive 的 source_results（常规来源的受限原因不会出现在该条目中），这是设计取舍，不列为发现。
* settings：旧配置在末尾追加新来源，已有来源的启用状态、地址、顺序不变，读取时不改写文件。标题优先级固定为 fc2db_net → ppvdatabank → 其它 → av123 / javarchive，符合需求。副作用是 R5-02。

### 3.4 selfcheck / 发布门禁

* `CheckResult.verdict` 增加了 WARN，`ok` 不变，汇总 `ok` 只看 `ok is not False`，没有问题。
* 门禁：G8 被 settings 合并破坏（R5-02，确定会 FAIL）；G5 不接受 WARN（R5-08）。G6 的多分段样本检查了 `-cd1..cd3` 的字节一致、源文件已移走，以及没有残留 `<番号>.mp4`，逻辑正确（需要真实联网，本次未执行）。

### 3.5 测试

* `tests/app_rc5` 覆盖了识别矩阵、Owner 批次、改名失败后重试、中断后补完（第 2 段没有字幕，漏掉了 R5-01）、rescrape、验证页红孪生、ppvdatabank、兜底引擎。
* `tests/app_rc4` 的调整（完整 -1 / -2 改成“缺第 2 段”；默认来源表增加两个来源）与 Owner 裁决一致，不是在削弱原有约束：仍然验证不完整的组被阻塞，且原因含“缺第 2 段”。
* 缺少的测试：分段字幕的跨会话补完（R5-01）、隐藏分段含多个番号（R5-03）、P4 失败时的段数（R5-04）、G8 在 rc5 配置合并下的行为（R5-02）。

## 4. 未能验证的内容

* 没有运行发布门禁（需要构建好的发布包 + 安装；按要求不碰 `ffcc-release`），G5 / G6 / G8 的结论来自代码阅读和模拟。
* 没有在 Owner 的网络上复现 “One moment, please...” 验证页（本机网络拿到的是 fc2db 正常页面）。验证页识别只用合成页面验证。
* 没有运行 GUI；GUI 中多分段的展示（行数、选择）只根据 report 层推断。
* 没有验证 ppvdatabank 对不存在作品返回 404，也没有验证 javarchive 对未收录作品的结果（为控制请求数）。
* 没有做真实的跨卷（EXDEV）分段搬运和断电级崩溃；崩溃是在进程内模拟的（`_move_companions` 抛异常后日志停在 `started`，再按“新进程”解除活动登记）。

## 5. 其余测试目录

命令：`python -m pytest -p no:cacheprovider -q -x --ignore=tests/app_rc5 --ignore=tests/app_rc4 --ignore=tests/app_rc3 --ignore=tests/app_v1 tests -k "not network and not live"`

结果：**8877 passed, 41 skipped, 262 deselected**（566 s）。262 个被 `-k` 排除的是带 network / live 关键字的用例，本次未运行。加上第 0 节的 273 个，没有失败的测试。所有发现都是现有测试没有覆盖到的场景。
