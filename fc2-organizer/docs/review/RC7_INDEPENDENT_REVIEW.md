# FFCC 1.0.0rc7 独立评审报告

- 评审范围：`git diff d79891c..HEAD -- fc2-organizer`（HEAD = 1b1aa9d，只看 src 与 tests；忽略文档 / 台账）
- 日期：2026-12-02；评审员：独立评审（未参与编码），未修改任何产品代码、未联网、未打开图片、未触碰 ffcc-release。
- 环境：CPython 3.14 dev venv，`PYTHONUTF8=1 -p no:cacheprovider`，在 `fc2-organizer\` 下运行。

## 运行的命令与计数

| 命令 | 结果 |
|---|---|
| `pytest tests/app_rc7 tests/app_rc6 tests/app_rc5 tests/app_rc3 tests/app_v1 tests/amane_batch tests/contract tests/unit/orchestration` | **1931 passed, 1 failed**（4 分 07 秒）。失败项：`tests/amane_batch/test_amane_batch_scope_gate.py::test_closed_tests_changed_only_in_the_authorised_commits`（见 R7-01） |
| 自写模糊测试 `fuzz_fold.py`（30 万个随机拼接名） | `fc2_recognition_text`：幂等、不丢失原有识别、已识别名的“第一个番号”不变、已识别单号名不会变成多号；对 40 万字符的病态名无性能问题 |
| 自写名称表 `names.py`（约 55 个名字） | 见 R7-02 / R7-06 |
| 自写实验 `test_exp.py`（Lab，真实 P4 链路 + 脚本化来源） | A/B 名、混合名、逐字节相同、先 A 后 B、先 A/B 后 C、旧布局作源、同目录多作品、嵌套目录、目录名像图片、共享目录归属漂移 |
| `bench_images.py`（扁平目录 N 个影片 + 图片） | 见 R7-03 |
| `tk_check.py`（离屏 Tk 窗口 700x320） | 滚动条布局正常（见 GUI 一节） |

## 结论：**PASS WITH FINDINGS**（无 P0；无数据丢失 / 覆盖；有 1 个门禁红灯与 2 个 P2）

## 发现

| ID | 级别 | 位置 | 摘要 |
|---|---|---|---|
| R7-01 | **P2**（发布门禁红） | `tests/amane_batch/test_amane_batch_scope_gate.py:107-108` | 作用域门禁的“其它测试目录”白名单正则只列到 `app_rc6`，没有 `app_rc7`；新增的 `tests/app_rc7/*` 使 `test_closed_tests_changed_only_in_the_authorised_commits` 失败。同一提交里新增的 ALLOWED 与红孪生测试已放行 app_rc7，但这一处漏改。 |
| R7-02 | **P2** | `src/fc2_organizer_app/sidecar_images.py:find_images`；调用点 `workflow.py:508` | 每个条目都重新 `listdir` 整个目录、对目录里**每一张图片**做 fold + 正则（`_numbers_in`），在“扁平目录里很多影片 + 很多图片”时预览为 O(条目数 × 图片数)。实测：1000 个影片各配 1 张编号图片，仅 `find_images` 就 11.4 秒；2000 个影片（667 张图）23 秒；500 个影片 1.1 秒；N 翻倍约 ×4。默认每轮预览 1000 条、上限 2000，真实的“一个大下载目录”会让预览明显卡顿（rc6 没有逐条列目录）。无数据风险。 |
| R7-03 | **P2** | `sidecar_images.py:42-46`（`dedicated` 判定）、`workflow.py:508` | “专用目录”判定取决于**此刻磁盘上**还剩哪些视频，而不是这一批的内容：同目录两部作品 X、Y + 一张无号 `cover.jpg`，第一轮只整理 X（或分批窗口把 X、Y 分到两轮，或用户只勾选 X），X 的影片搬走后目录里只剩 Y，第二轮 Y 被判为“专用目录”，`cover.jpg` 被当成 Y 的封面移入 Y 的作品目录。已复现（`test_ownership_depends_on_what_is_already_moved`：第一轮 `companions = {}`，第二轮 `{0: [('image','FC2-2385026-poster.jpg')]}`，库中 `FC2-2385026/FC2-2385026-poster.jpg`）。结果：图片归属错误（不丢失、不覆盖，但进了别的作品目录，且用户没有办法事先选择）。同一类状态依赖还有 R7-04。 |
| R7-04 | P3 | `sidecar_images.py:42-43`（`bool(videos)`）、`workflow.py:386-393`（`preview_retry`） | 续传 / 重试轮：影片已入库、源已不在（`film_in_library`）时，目录里没有视频，`dedicated=False`，无号图片被静默放弃——而第一轮的提示是“影片已入库但附属文件未完成：图片在续传完成后移动”。已验证：视频在时 `find_images` 返回 `['cover.jpg']`，视频已移走后返回 `[]`。有号图片不受影响；崩溃补完（`finish_companions`）按日志记录路径移动，不受影响。 |
| R7-05 | P3 | `recognition.py:fc2_recognition_text`（无 PPV 的空格形式，`count >= 6`） | 无 PPV 的空格形式接受任意 6–8 位数字，日期 / 序号会变成番号：`FC2 20231105 holiday.mp4` → `FC2-20231105`（会去查询来源，可能错配到一个真实的别的作品）；`FC2-PPV-1234567 FC2 7654321.mp4`（标题里带 “FC2 + 数字”）原来识别为 1234567，现在判为“多个番号”被阻塞（安全但是回归）。文档已声明 6 位门槛；建议无 PPV 的空格形式至少要求 7 位，或要求数字后紧跟分隔符且不是 8 位日期。 |
| R7-06 | P3 | `recognition.py:_SPACES = " \t　"` | 不识别 NBSP（U+00A0）、窄不换行空格等：`FC2 PPV 4565638.mp4` 仍是“未识别”（从网页复制的文件名常见）。数字后紧跟 NBSP 是识别的（`FC2PPV 4565638 .mp4` 识别），因此只是漏识别，不会错识别。另外：数字后字母后面紧跟中文 / 任何 Unicode 字母数字（`FC2-PPV-2385025A中.mp4`）不折叠，保守但与“字母+空格+中文”的结果不一致。 |
| R7-07 | P3 | `report.py:213-219,245`、`gui.py:610-612`、`cli.py:323`、`journal` 核验文字 | 图片失败时用户可见的文案仍写“字幕”：GUI/CLI “有 N 个字幕未完成……重试字幕吗？”、核验“字幕仍在原处”、`COMPANION_TEXT[SKIPPED_FILM_NOT_DONE]`；`retryable_companions` 把图片也算进去。成功移动的图片在结果行里没有任何记录（只在预览的“资料缺口”列写“将移动同目录图片”，该列语义是“缺口”）。 |
| R7-08 | P3（设计取舍，提示） | `sidecar_images.py` 归属规则 | “专用目录”只看目录**直接**包含的视频：`pack/FC2-A.mp4` + `pack/banner.jpg` + `pack/sub/FC2-B.mp4` 时，`banner.jpg` 被当成 A 的图片移走（可能是整包的横幅）。旧布局库目录（`FC2-123\FC2-123.mp4 + poster/fanart/thumb.jpg`）作为源整理到新库时，旧的 `poster.jpg` 等被搬成 `<名>-poster.jpg`（与 P4 新写的 `poster.jpg` 并存，Kodi 取其一）。无设置项可关闭本功能。 |

## 分项说明

### 1. 识别折叠 `fc2_recognition_text`
- 前提保持：折叠结果再交给冻结的 Phase 1 语法；`fc2_number.py` 零 diff；`recognition.py` 无 `re`（contract 测试通过）。
- 模糊测试（30 万串，含 `FC2/ppv/空格/全角空格/制表符/ß/ǅ/ﬃ/非 BMP/全角数字/1–9 位数字/单字母`）：无幂等性违例；没有“原本能识别、折叠后丢失”；没有“原本已识别、折叠后第一个号码变化”（构造的“FC2 PPV 4565638 FC2-PPV-1234567.mp4”这类会变成**两个**不同号码，被 `distinct_numbers` 阻塞，不会整理）。
- 名称表：`FC2 12345 xx`、`FC2PPV 1234567890`、`FC2-2024A`、`FC2PPV 4565638A1`、`NOFC2 1234567`、`1FC2PPV 4565638`、`FC2-PPV-2385025AB` 均不识别；`FC2PPV 4565638E3` 不识别；`FC2PPV 12345678`（8 位）识别。末尾单字母：`…4565638H.mp4`、`…4565638X-1.mp4` 也识别（任意 ASCII 字母，不限 A/B；设计如此）。
- 性能：40 万字符的 `FC2 `/`FC2-`/长空白/长数字等病态串均 < 0.2 s，未发现 O(n²)。
- 应用层一致性：`_canonical_number`、`number_of`、`distinct_numbers`、`segment_suffix`、`segment_info`、`_numbers_in`、`cmd_scan`、GUI `scan`、`rescrape.scan_library` 都经过同一个 `fc2_recognition_text`；没有发现“扫描里识别、规划里不识别”的位置。`rescrape.py:153` 与 `library_work_directories` 对**库目录名**仍直接用冻结语法（库目录名由本软件生成，规范），无问题。
- 分段：`FC2-PPV-2385025A/B`（内容不同）→ 同一作品 `-1/-2`，已实测；A 与 `-1` 混用 → 整组阻塞并说明；A/B 逐字节相同 → 阻塞；先单独整理 A，之后另一批的 B → `preflight` 阻塞（目标已存在），源保留；A+B 整理为 `-1/-2` 后又来 C → 同样 `preflight` 阻塞。`FC2-PPV-2385025A-1`、`…A (1)` 折叠后按原有分段规则处理。未发现数据丢失路径。

### 2. 影片旁边的图片
- 逐项验证：只在影片 `EXECUTED + SUCCESS` 之后移动（`done`）；PARTIAL / 未入库只产生 `SKIPPED_FILM_NOT_DONE`，图片保留；同一传输原语（O_EXCL 临时文件、不覆盖、校验后才删源）；链接 / 目录 / 非常规文件被 `plan_transfer` 拒绝（目录名为 `folder.jpg` 已实测不移动；符号链接因本机无权限未能实测，代码路径同字幕）；目标均带影片主名前缀，不会与 P4 的 `poster.jpg/thumb.jpg/fanart.jpg/extrafanart` 冲突（实测并存）；扩展名大小写被规范为小写；他人番号的图片、同时含两个番号的图片不移动（实测）；根目录里的无号图片不移动（实测）；同号多文件（A/B、`-1/-2`）图片只附到第 1 项一次（`seen_images`）；40 张上限整体放弃；Windows 260 检查包含图片目标（`plans` 已含 `image_plans`，目标名最长约 13 个字符，在标题预算的 27 字符余量内）；崩溃补完 / `verify_run` / 日志 `kind: image` 实测通过；`_retry_companions` 对 image 按记录目标重建计划，不依赖影片主名。
- 未发现覆盖、源丢失、跨作品搬运（同一轮内）的路径。缺陷见 R7-02 / 03 / 04 / 07 / 08。

### 3. GUI 滚动条
- `attach_scrollbars` 把表格与两个滚动条放进只含它们的容器（`table_frame` / 新增的 `holder`），不存在 pack 与 grid 混用。离屏 700x320 窗口实测：纵向、横向滚动条都在容器内可见，`xview=(0.0, 0.52)` 说明横向可滚动。`test_scrollbars…` 在无显示时 `skip`，本机有显示，实际运行通过。

### 4. 既有行为回归
- 标题名（rc6）+ 图片：图片目标用 `final_media_path` 的主名（含标题），长标题由 260 检查覆盖；rescrape、`settings_key`、`-1/-2` 规则、字幕匹配（`scan_companions`）未改动，对应套件全部通过。

## 未能验证
- 符号链接 / 目录联接的图片（本机创建符号链接无权限，测试 `skip`）；
- 真实跨卷图片搬运、杀毒占用、磁盘满；
- GUI 的真人交互（只做了离屏几何检查）；
- 全量测试（按要求只跑指定套件；另一进程在跑全量）；
- R7-04 的续传场景只做了函数级验证 + 代码阅读，没有构造出真实的 P4 PARTIAL 续传全过程。

## 建议修复（不改动产品代码，仅建议）
1. R7-01：把 `app_rc7` 加入 `test_amane_batch_scope_gate.py` 第 107 行的正则。
2. R7-02：按目录缓存 `list_names` / 视频集合 / 每张图片的番号列表（一次扫描一个目录，`scan_companions` 已是这样做的）。
3. R7-03 / R7-04：把“专用目录”判定改成基于**本批预览输入**（该目录中所有被扫描到的视频条目，含未选择 / 已移走的），或把“目录里剩余视频”改成“发现阶段的快照”；至少在目录里曾有不同番号的视频时（本批其它条目、或日志）不归属无号图片。
4. R7-05：无 PPV 的空格形式提高到 ≥7 位并排除 8 位日期样式。
5. R7-07：图片使用独立文案（“图片未移动”）并在结果行里列出已移动的图片数。
