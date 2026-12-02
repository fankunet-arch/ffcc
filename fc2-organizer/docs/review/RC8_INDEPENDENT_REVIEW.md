# FFCC 1.0.0rc8 独立评审报告

* 评审范围：`4db0369..HEAD`（重点 `f3e8965..HEAD`，即 rc8）的 `src` / `tests` / `tools`，外加协调者追加的 Owner 新规则提交 `41140f7`（"重复 = 大小相同且内容逐字节相同，文件名不参与"）。评审的检出是 41140f7（`cef0da7` 之上一个提交）。
* 日期：2026-12-02。评审者没有参与实现；没有修改产品代码，没有提交 / 推送，没有网络请求，没有打开图片，没有碰 8765 端口和 `ffcc-release`。
* 命令与结果（CPython 3.14 开发环境，`PYTHONUTF8=1 -p no:cacheprovider`，在 `fc2-organizer\` 下）：
  * `pytest tests/app_rc8 app_rc7 app_rc6 app_rc5 app_rc4 app_rc3 app_v1 amane_batch contract`（41140f7 之前、HEAD 在中途切换到 41140f7 时跑的第一遍）：**1179 passed**。
  * 同一组加上 `tools/image_pairing`，在 41140f7 上完整重跑：**1191 passed**，0 failed。
  * 另外自己写了 10 余个脚本（识别表 130 余条路径、Lab 端到端 7 个场景、`next_window`、`filecmp` 性能），脚本在 `review8-scratch\`（e1/e2/e3/x1..x8.py）。

## 结论：PASS WITH FINDINGS

没有 P0、没有 P1：没有发现覆盖、丢文件、跨作品误搬运后无法恢复的路径。全部是"预览后用户确认"之前就能看到的归属 / 排序类问题，源文件在阻塞与失败路径上都保留。有 2 个 P2（归属依据过宽、分段 / 样片排序），其余 P3。

## 发现

| ID | 级别 | 位置 | 缺陷 | 场景 / 证据 | 建议 |
|---|---|---|---|---|---|
| R8-01 | P2 | `recognition.py:207-245`（③ 文件夹回退）+ `multipart._reason` plain 分支 | 回退只看"文件名里识别不出番号"，不看文件名是否带着**别的编码或被语法拒绝的 FC2 写法**，也不区分样片 / 预告 / 其它视频。文件夹里的任何视频都被当作该作品的一段 | `D:/FC2-PPV-1111111/ABP-123.mp4`、`.../FC2-PPV-123456789.mp4`（9 位）、`.../FC2-PPV-4565638abc.mp4`、`.../FC2-PPV-1234.mp4`、`.../FC2-PPV-1234567FC2-PPV-7654321.mp4` 全部得到 `FC2-1111111`（e3.py）。Lab：`FC2-PPV-1111111 title/main.mp4 + sample.mp4` → 都 SUCCESS，库里 `-1.mp4` / `-2.mp4`（x1.py）。用户指南却写"不是 FC2 的文件识别不了是正确的"，与此矛盾 | 文件名里含 `FC2` 字样但语法不接受、或含其它 `字母-数字` 编码时不回退；回退得到的条目在预览里标"番号取自文件夹"，并默认要求勾选；对 `sample / trailer / 预告 / 样片` 一类名字不并入分段 |
| R8-02 | P2 | `multipart._reason` 末尾 + `_order_key`（`casefold(basename)`） | 说不清顺序的同号文件按**文件名字典序**编号，主片可能被排成第 2 段、样片排第 1 段；而且是纯字典序，没有自然序 | `FC2-PPV-2222223 sample.mp4` + `FC2-PPV-2222223.mp4` → 成员顺序 `[sample, 主片]`（空格 < `.`），即 `-1`=样片（x8.py）。`FC2-PPV-2222224 (trailer).mp4` + `FC2-PPV-2222224 title.mp4` 同样。无番号的分段名（文件夹来源）`part1/part2/part10` → `-1=part1, -2=part10, -3=part2`（x2.py 实测，用内容核对过）。Jellyfin/Kodi 会按 `-1 -2 -3` 顺序拼接播放 | 排序用自然序（数字段按整数比较）；"无后缀的完整名 / 名字最短的" 优先；plain 组在预览里逐行显示 `源文件 → -K`，并提示"顺序按文件名" |
| R8-03 | P2 | `recognition.py:225-227`（② 纯数字） | 6–8 位纯数字文件名无条件当番号。日期 / 编号类文件名会得到真实存在的番号并去查元数据 | `231105.mp4`（yymmdd）→ `FC2-231105`；`20231105.mp4` → `FC2-20231105`；`000123.mp4` → `FC2-000123`；`00000001.mp4` → `FC2-00000001`（前导 0 的号码不可能是真实 FC2 号）。`FC2-PPV-1111111/20231105.mp4` 也是 `FC2-20231105`，优先于文件夹里的真实番号。6 位 FC2 号确实存在，所以 `231105.mp4` 这类可能真的查到资料并出现在预览里 | 8 位且以 `19/20` 开头、或首位为 0 的纯数字不接受；6 位纯数字要求文件夹确认（和 5 位一样）；预览里标注"番号来自纯数字文件名"；CLI `--yes` 时对这类来源仍不自动执行 |
| R8-04 | P3 | `_folder_number`（`recognition.py:233-244`） | 第二番号检查只认"另一个带 FC2 前缀的番号"。区间 / 并列写法只取第一个，不放弃 | `FC2-PPV-3000000~3000100`、`FC2 PPV 1111111 2222222`、`FC2-PPV-1111111 & 2222222` 作为文件夹名，里面的无番号文件都归 `FC2-3000000` / `1111111`（e2.py / e3.py）。`FC2-PPV-1234567 FC2-PPV-1234567`（同一个号写两遍）反而放弃 | 文件夹名里除已识别番号外，还有 5–8 位独立数字串时放弃；同号重复写两遍视为同一个 |
| R8-05 | P3 | `workflow._attach_companions`（`find_images(item.source_path, …)`） | 多分段作品只给第 1 段所在目录找图片；其余分段所在目录的图片留在原处 | Lab：`FC2-PPV-6666666-1 t/` 与 `-2 t/` 各有 `cover.jpg` → 库里只有一份 `-poster.jpg`，`FC2-PPV-6666666-2 t/cover.jpg` 留在源（x7.py）。字幕是按分段各自处理的，图片不一致；也没有说明 | 对每个分段的目录都调用 `find_images`（去重），或在预览里说明"其余分段目录里的图片未移动" |
| R8-06 | P3 | `multipart._reason` | 为了判断重复，现在所有同号组（含干净的 -cd 组）都会做大小比较和逐字节比较；`filecmp.cmp` 在同步路径里，不可取消 | 不同内容的同大小文件在首个差异块就返回（2×512MB，末字节不同 0.23 s，热缓存）；内容相同的大文件要整个读完；硬链接同一文件被判重复并阻塞；被占用 / 下载中的文件现在会让 -cd 组整组阻塞为"无法读取"（rc7 以前不读文件）。Owner 新规则（41140f7）让这个检查成为唯一的重复依据，所以必须保留 | 对"同大小"才比较这点是对的；建议比较前先 `os.path.samefile` 判硬链接并给出专门原因；比较里记录已读字节，GUI 线程里应可取消；"无法读取"的原因里写出是哪个文件 |
| R8-07 | P3 | `workflow.segment_suffix` / `report.SEGMENT_TEXT` | 单个带后缀的文件仍按文件名猜"可能是重复副本"并阻塞，与 Owner 新规则（"文件名不参与重复判断"）的口径不一致。`FC2-PPV-4444444 (1).mp4` 单独出现 → 阻塞，源保留（x1.py X6） | 属 rc5 的单段裁决，未改；若新规则要贯彻到底，应改措辞（"无法确定是否完整"，去掉"重复副本"），或明确保留 | 文案调整；保留阻塞可以接受（库里已有同号作品时目标本来也会冲突，x4.py 实测安全） |
| R8-08 | P3 | `tests/app_rc5/test_rc5_multipart.py` | rc8 删除了 `test_a_window_never_splits_a_set`，没有替代；文件里 `next_window` 的 import 现在未使用。该保证（同号文件必须进同一窗口）现在更重要（路径感知、跨文件夹） | 我用 x6.py 验证过：带文件夹来源、纯数字来源的同号条目仍被拉进同一窗口（行为正确），但回归保护没了 | 补回测试，加上文件夹来源与纯数字来源两个变体 |
| R8-09 | P3 | `tools/image_pairing/ffcc_image_pairing.py` `move_one` | 跨盘分支：`os.rename(part, target)` 成功之后 `os.unlink(source)` 失败（源只读 / 被占用），`except OSError` 报"移动失败，源保留"，但目标其实已经存在（日志写 failed，且重新扫描会再复制一份为 `-image<K>`） | 代码推演（未用真实跨盘卷复现）。另外 `except OSError: pass` 把所有 `os.rename` 失败（含权限 / 占用）都当成跨盘，走复制路径 | 先判断 `errno == EXDEV` / `winerror 17` 才走复制；`unlink(source)` 失败单独报告"已复制，源未删除" |
| R8-10 | P3 | 同上 `execute()` | 循环里 `_sha256(entry.target)` 可抛 `OSError`，没有保护；异常会终止整次移动，剩余图片不处理，GUI（pythonw）下用户看不到任何提示；CSV 只有已处理到的行 | 代码推演 | 对 hash 失败降级为空串并继续；GUI 回调里包 try/except 提示 |
| R8-11 | P3 | 同上 `scan()` / `os.walk(source)` | 只用文本路径比较排除媒体库；目录联接（junction）指向媒体库时 `os.walk` 会进入（junction 不是 `islink`）。里面的 `poster.jpg` 等无番号图片按"目录名里的番号"配到自己的作品目录，会被改名为 `<名>-poster.jpg`（不覆盖，但搬动了库内文件） | 代码推演，需要用户把 junction 放进老目录，现实概率低 | 排除前对目录取 `realpath` / `os.path.samefile`；遇到重解析点不下降 |
| R8-12 | P3 | `_remaining_video_numbers` / README | 图片配对的"文件夹归属"只看该文件夹**直接**含的视频；其它作品的影片被整理走以后，剩下的无番号图片会判给文件夹名里的番号（与 R7-03 同类，已知歧义）。README 与工具运行时都没有把这个风险提示出来 | 与应用里 R7-03 相同的本质歧义 | README 增加一句；扫描表里"依据=目录名"的行默认不勾选 |

## 各改动小节

### 1. 识别（`recognition.py`）
* `fc3372316`、`(FC2)(407820)`：折叠幂等、不丢原有识别（`test_fold_stays_idempotent…` 6000 次模糊 + 我的 130 余条路径表）；`xfc…`、`fc 3372316`、`fc12345`、9 位均不识别，符合预期。`name[index+2:index+3] in _DIGITS[:2] + _DIGITS[3:]` 对空串为 `True`，靠后面的 `!= ""` 兜住，正确但脆弱，建议改写为显式判断。
* `fc2_path_recognition_text`：优先级 ①②③ 实现与文档一致；路径边界（尾部分隔符、盘符、UNC `\\server\share\…`、`/` 与 `\`、空名、点开头、无扩展名、`dot > 0`、`folders[-2:]` 在短路径上）都没有崩溃，结果符合预期（e1.py）。`D:/…/a/b/main.mp4`（三级）按两级限制不取。`1080.mp4`、`720p.mp4`、`12345.mp4`（无文件夹确认）正确不识别。风险在于**依据过宽**（R8-01、R8-03、R8-04），不是崩溃。
* 源目录自身及其上级目录的名字也会参与回退（函数只看到绝对路径）：例如把 `E:\FC2-PPV-3000000 备份\新` 选为源目录，里面所有无番号的视频都归 `FC2-3000000` 并按 `-1…-N` 合成一部作品（预览可见，需用户确认）。建议把回退限制在"源目录之内"（`_canonical_number` 拿不到 source root，应用层可以传）。
* 合约 / 冻结：`recognition.py` 只用 `os.path.basename`、不用 `re`；`tests/contract` 全部通过且是真实通过（AST 检查通过，不是靠漏洞）。Phase 1 语法 `fc2_metadata_core/normalize/fc2_number.py` 在 `4db0369..HEAD` 与 `f3e8965..HEAD` 零 diff。CLOSED 包 `orchestration` 里本来就授权改识别文件（rc7 已授权），rc8 沿用。
* 一致性：应用层里按名字取番号的位置（`workflow.distinct_numbers`、`workflow.segment_suffix`、`multipart.segment_info` / `_distinct_numbers`、`sidecar_images._numbers_in`、`rescrape`）都走同一个 `fc2_recognition_text`，因此"番号取自文件夹 / 纯数字"的文件在这些位置上是"无番号 / 无分段后缀"：只会 (a) 不触发"多个番号"和单段阻塞（`FC2-PPV-1111111/x_2.mp4` 单个文件被当整部作品整理），(b) 分段顺序按文件名排。没有发现会因此多搬或搬错的路径。`next_window`、`analyse`、P4 `recognize`、CLI/GUI scan 用的是同一个路径感知函数；执行后日志 / 恢复 / 重试用记录下来的路径与目标，不再重新推导番号。

### 2. 分段组（`multipart._reason` / `analyse`）
* 干净 -cd 组（同写法、1..N、同扩展名，可跨文件夹）、"一个无后缀 + 2..N"、其余 plain 编号、阻塞条件（多番号、逐字节相同、无法读取、> 20）都按文档工作。`next(i[0] for i in infos if i is not None)` 只在非 plain 分支调用，该分支必有至少一个带后缀成员，不会 `StopIteration`。排序用 `(casefold, normcase 路径)`，确定、与区域设置无关。
* 41140f7（Owner 新规则）：括号序号不再凭名字阻塞，`regular` 排除括号写法，内容不同则 `-1…-N`；内容相同由唯一的字节比较阻塞。实现与测试一致（`test_bracket_serials_with_different_content_are_organised_plainly`、`test_duplicate_is_decided_by_content_only_never_by_name`）。仍存在的"按名字猜重复"：只有 R8-07（单个文件）。`rescrape` 的 `duplicate` 状态是"库里同号出现多次，为避免写错位置"的安全阻塞，不是重复判断，不需改。`analyse` 的提示语"如果是重复文件，只保留一个"只在字节相同分支才出现，没问题。风险提示：浏览器重复下载中途中断的残缺文件（内容不同）现在会作为 `-2` 整理，完全由预览把关。
* 多次运行：先整理 `-1/-2`（→ `-cd1/-cd2`），后来再来同号文件 → `BLOCKED（preflight：目标已存在）`，源保留，库不变（x4.py 实测）。同一文件名出现在两个不同文件夹：按文件夹路径排序，确定；序号重复且内容不同走 plain。
* 计数 / 报告：plain 组扩展名不同时各自保留扩展名（`-1.mp4`、`-2.mkv`），第 1 段目标用第 1 段扩展名，一致。字幕按各分段自己的目录处理（实测 `-cd1.srt`、`-cd2.srt` 正确）；图片见 R8-05。

### 3. 测试编辑
* `tests/app_rc5/test_rc5_multipart.py`：把"阻塞"改为"plain 编号"、"不同目录不成组"改为"成 -cd 组"、"无后缀+分段混合阻塞"迁移到 app_rc8，都符合预期规则变化；`_items` 现在写真实文件（为了字节比较）。**删除了 `test_a_window_never_splits_a_set`，无替代（R8-08）**，这是唯一与规则变化无关的断言损失。
* `tests/app_rc4/test_rc4_segments_sources.py`：原"缺第 2 段"用例改成"字节相同的两段"，仍断言 BLOCKED + 文件字节不变 + 库为空，没有削弱；缺号的新行为由 app_rc8 覆盖。
* `tests/app_rc5/test_rc5_review_fixes.py`（41140f7）：R5-06 改为"括号序号内容不同 → plain 集合"，与新规则一致。
* `tests/amane_batch` 范围门禁：只增加了 rc8 路径，`rc8_adds_no_new_core_file…` 红孪生用例核实 Phase 1 文件仍零 diff。

### 4. 图片配对工具（次要）
* 安全面：不覆盖（`lexists` 检查 + 同盘 `os.rename`，Windows 上目标存在时拒绝）；目标名避开作品目录已有文件；跨盘先复制 → 比较大小与 SHA-256 → 改名 → 删源；`remove_empty_dirs` 只用 `os.rmdir`（非空必失败）且不越过 `source_root`；源在库内被拒绝，库在源内被剪枝；同一作品 > 40 张不动；库里作品目录不唯一不配。CSV 写 UTF-8 BOM，含 SHA-256。
* 问题见 R8-09..R8-12。没有测试覆盖跨盘分支（`tools/image_pairing` 10 项测试都在同一卷）。GUI 扫描在 UI 线程里同步执行，大目录会无响应（仅提示）。`index_library` 深度 3、不进入已识别的作品目录，嵌套作品不会重复计入。

## 未能验证
* 真实跨盘（不同卷）的图片移动，以及 `os.rename` 在占用 / 只读状态下的行为。
* 真实带宽 / 超大文件（> 数 GB）的 `filecmp` 耗时，只测了 2×512 MB 的热缓存情形。
* GUI（Tk）交互与 Windows 实机（路径长度 260 开关、UNC 共享的真实挂载）。
* 真实元数据来源：本评审禁止网络请求，纯数字 / 日期名是否真能查到资料，只能按"6 位 FC2 号存在"推断（R8-03 的严重度由此而来）。
* 未运行整个 `tests` 目录（另一进程在别的检出里做全量回归）。
