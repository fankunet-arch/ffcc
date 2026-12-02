# RC12 评审与交付说明（1.0.0rc12）

依据：《FFCC 1.0.0rc11 审计报告》（结论：不建议发布 rc11）与《FFCC rc12 修复任务卡》（F1–F10，TC-01–TC-15）。

## 范围对照

| 任务卡 | 审计项 | 本版 | 实现 / 测试 |
|---|---|---|---|
| F1 | P1-1 | 已做 | `trickfp.compare`：按时间对齐 + 时长比；校准表 `RC12_F1_CALIBRATION.md`；`tests/app_rc12/test_rc12_dedup.py` 校准测试用真实指纹 |
| F2 | P1-1 | 已做 | `dedup.resolve_group`：能单独成片优先、被包含的从不归档、全带后缀不去重；`report._side_destination` 预览去向与执行一致 |
| F3 | P1-2 | 已做 | `archive.in_archive_dir`；`archiving.filter_discovery`；`rescrape.scan_library` |
| F4 | P2-1 | 已做 | `archiving._is_residue` / `STANDARD_NAMES` / extrafanart；删除“全部 moved”条件 |
| F5 | P2-2 | 已做 | 写明的分段组也比画面，`contained` / 疑似 → 提醒“疑似以前整理成假分段” |
| F6 | P2-3 | 已做 | `cli._one_window` 只有待确认时询问并归档；`workflow.archivable_count`；GUI 按钮 |
| F7 | P2-4 | 已做 | `archive.ArchiveLog`：pending → rename → 结果行；`ArchiveLogError` 停止归档；undo 处理 pending；CLI 退出码 2 / GUI 错误框 |
| F8 | P2-5 | 已做 | `mediainfo._read_mkv` / `_read_ts`；`dedup.quality_known` 读不出 → 待确认 |
| F9 | P3 | 已做 | `mvhd` 0 / 全 1 → 未知；纯数字番号文件名；副本 / 待确认各占一行（`DUPLICATE` / `HOLD`） |
| F10 | P3 | 已做 | `engines.RetryingEngine`（15 秒后重试一次）；预览 / 结果缺口写明 |

TC-01–TC-14 对应 `tests/app_rc12` 中以 `test_tcNN_` 开头的用例（TC-01–TC-06、TC-13 用审计镜像的真实指纹、真实时长 / 分辨率）；TC-15 是审计镜像全量实测（见 `docs/acceptance/evidence/RC12_EVIDENCE/`）。

审计镜像第一次全量实测（构建 f698324）发现：多分段组的提醒只在预览里、结果报告里丢失（EL-101，P3，不影响文件去向）。已在应用层 `report.result_rows` 补上，新增 `test_the_dedup_warning_of_the_preview_is_kept_in_the_result`（3 个真实番号，修复前 3 个失败、修复后通过），重新构建后重新做全量实测。

## 发布门禁与实测结果（交付构建 98677dd）

| 门禁（任务卡） | 结果 | 证据 |
|---|---|---|
| 1. 全量回归 + 新增测试 | 通过：10,014 passed / 40 skipped / 0 failed（rc12 新增 107 个，含 EL-101 的 3 个） | `RC12_REGRESSION_utf8_98677dd.txt` |
| 发布包门禁 G1–G8 | 全部通过 | `RC12_RELEASE_GATE_RESULT.json` |
| 2. 审计镜像全量实测 + 三方对照 | rc12：970 条，SUCCESS 906 / BLOCKED 56 / FAILED 7 / PARTIAL 1（rc10 904 / 67 / 7，rc11 897 / 58 / 15） | `RC12_LIVE_FULL_RUN_REPORT.md`、`RC12_LIVE_40_three_way.md` |
| 3. 守恒 0 丢失、undo-archive 100% 还原 | 丢失 0；902 / 902 项、1,226 / 1,226 个文件还原，内容不同 0 | `RC12_LIVE_21`、`RC12_LIVE_33` |
| 预览去向与执行一致 | 986 / 986 行一致 | `RC12_LIVE_34_*` |
| 4. CHANGELOG 不写未验证阈值 | 阈值只引用校准表（171 对，实测值） | `RC12_F1_CALIBRATION.md` |

PARTIAL 1 条（4593459）是来源图片下载超时，影片已全部入库。未修的 P3 两条（残留文件夹归档子目录、无番号条目预览状态码）见实测报告第 5 节。
发布包里的本文件与 CHANGELOG 是构建时的版本（没有本节）；本节随后续的证据提交加入，不改动任何程序代码。

## 不变量

* 核心包零改动（scope gate 红孪生 `test_rc12_changes_only_the_application_layer`）。
* 归档仍只做同卷 `os.rename`、从不覆盖；每一步先写记录再移动；记录写不进去 → 不移动并停止。
* “被包含”（完整版和它的分段）从不归档；保留者在有完整文件时一定是完整文件；读不出画质时不按大小定。
* 预览里写的去向与执行结果一致：保留的那条不执行时，副本写“留在原处”，执行时也确实不动（`test_preview_does_not_promise_archiving_when_the_kept_item_will_not_run`）。

## 被取代的旧用例（行为按审计 / 任务卡改变）

* rc11 `test_fingerprint_matches_the_same_film_in_another_encode_and_rejects_another_film`：`trickfp.similarity` 删除，改用 `trickfp.compare`（相同画面 → version、10 个十分位；不同画面 → segment）。
* rc11 `test_fingerprint_without_enough_frames_is_no_verdict`：太短的影片 `compare` 返回 `kind=None`（不下结论）。
* rc11 中段相似度（8%–15% → 待确认）的用例：rc12 没有这一档，弱而分散的一致只提醒（`test_a_weak_but_spread_match_is_only_warned_about`）。
* rc11 “已写明的 cd 分段组不比画面”：改为比画面、只提醒、从不去重（`test_a_declared_cd_set_is_compared_but_never_deduplicated`）。
* rc11 `test_two_versions_of_one_film_end_with_one_in_the_library_and_the_other_archived`：结果里副本多了自己的一行（`DUPLICATE`，已归档）。
* rc3 `test_b04_statuses_are_consistent_across_rows_csv_json_and_journal`、rc4 `test_two_byte_identical_segments_of_one_work_stay_blocked_with_the_copy_hidden`、
  rc5 `test_identical_unsuffixed_copies_keep_one_and_archive_the_duplicate`：重复副本多了自己的一行（`DUPLICATE`）；rc4 那一行的去向是“留在原处”（保留的 -1 是单个分段、不执行）。统计数不变。
