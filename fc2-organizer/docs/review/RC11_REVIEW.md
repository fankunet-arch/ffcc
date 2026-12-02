# RC11 评审与交付说明（1.0.0rc11）

依据：《FFCC 1.0.0rc10 彻底审核报告》（@dani）。Owner 指示：“建议修改并出RC11”。

## 范围对照

| 报告项 | 本版 | 说明 |
|---|---|---|
| A1 同片不同版本 | 已做 | `trickfp.py` 画面指纹 + `dedup.py` 判定；阈值 15% / 8% / 100 格；没有缩略图时提醒而不拦下（差异见 CHANGELOG） |
| A2 `-cdN` 回归 | 已做 | `multipart.trailing_info`：末尾关键字后缀；末尾纯数字仅整组 1..N 时认 |
| A3 广告 / 样片 | 已做 | 无番号文件名 + 时长 < 3 分钟（MP4 / MOV 读 `moov`）→ 待确认 |
| B2 / B5 / C1 / C2 `_FFCC` 与“去向”列 | 已做 | `archive.py`（移动 / 记录 / 还原）、`archiving.py`（整理后归档、残留判定）、报告 / GUI / CLI / CSV |
| B3 日文标题 | 已做 | `FallbackEngine` 标题升级；核心校验失败则保留原结果 |
| B6 / B7 / C4 / C5 | 已做 | 见 CHANGELOG |
| B1 / B4 / C3 图片合并与库内去重 | 推迟 | 重复副本的图片随副本进入 `_FFCC\重复`，不丢失 |
| 效率 1 元数据缓存 | 推迟 | 核心模型无序列化接口、缓存有写错 NFO 的风险 |
| 效率 2–4 | 部分 | 去重时每个文件最多完整读一遍；并发默认值核查后不是矛盾 |

## 不变量

* 核心包零改动（scope gate 红孪生 `test_rc11_changes_only_the_application_layer`）。
* 归档只做 `os.rename`（同卷）：目标存在时加 ` (2)`，从不覆盖；链接 / 特殊文件不动；不在源目录内的路径拒绝；记录写不进去不影响整理。
* 主影片没有整理成功时，重复副本不归档；被排除（单个分段、多个番号、路径过长等）的条目同样不归档它的副本。
* 已处理残留只认固定类型，且名字里不能有别的作品的番号；无番号的图片保持 rc7 的规则（不动）。

## 被取代的旧用例（行为按审核报告改变）

* rc5 `test_identical_unsuffixed_copies_…`、rc8 `test_three_copies_of_the_same_two_parts_…`：逐字节相同的重复文件由“整组阻塞”改为“留一份整理、副本归档”。
* rc4 `test_two_byte_identical_segments_…`：留下的 `-1` 仍是单个分段 → 阻塞，重复的 `-3` 不再单独出现、也不归档。
* rc3 `test_b04_…`：BLOCKED 覆盖改由未识别番号和单个分段提供。
* rc5 `test_fallback_is_used_only_when_…`：兜底来源现在也会在“只有英文标题”时被查询。
