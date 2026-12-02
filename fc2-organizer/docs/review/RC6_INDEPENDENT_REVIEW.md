# FFCC 1.0.0rc6 独立评审报告

- 评审范围：`git diff 309fd5e..5bc19d7 -- fc2-organizer`（rc5 → rc6；26 个文件，+799/-99）
- 评审日期：2026-12-02；评审者未参与实现；只读，未修改产品代码，未联网，未打开任何图片
- 评审检出：`...\tmp\review-5bc19d7`（detached）；Python 3.14.10 / Pillow 12.3.0（dev venv）

## 运行的命令与结果

| 命令（`PYTHONUTF8=1`，在 `fc2-organizer\` 下，`-p no:cacheprovider`） | 结果 |
|---|---|
| `pytest -q tests/app_rc6 tests/app_rc5 tests/app_rc4 tests/app_rc3 tests/app_v1 tests/amane_batch/test_amane_batch_scope_gate.py` | **309 passed**（49.9 s） |
| `pytest -q tests/unit/planning tests/unit/execution tests/unit/orchestration tests/unit/diagnostics tests/contract tests/unit/publication tests/unit/materialization`（CLOSED 包相关单元与架构契约测试） | **4349 passed, 36 skipped**（186 s） |
| 临时实验脚本（scratch 目录 `expA2/expB/expC/expD/expE/expF.py`，全部用 tmp 目录与脚本化来源） | 见各发现的“证据” |

## 结论：PASS WITH FINDINGS（无 P0 / P1）

没有发现数据丢失、覆盖、静默丢文件的路径：所有失败路径源文件都保留；崩溃 / 续传（`verify`、`finish_companions`、`published_media_path` 改名补完）在带标题目录与 `-N` 分段下实测可用；`_check_layout` 的放宽没有打开洞；范围门禁确实把 CLOSED 包的改动限制在 4 个文件。
发现 2 个 P2（均为边界条件下的功能 / 健壮性缺陷）与 5 个 P3。

## 发现

| ID | 级别 | 位置 | 摘要 |
|---|---|---|---|
| R6-01 | P2 | `workflow.py:142-146`（`title_budget`）+ `workflow.py:463-474` | 标题预算公式不覆盖“目录内 P4 临时文件 / extrafanart 临时文件”这条最长路径：媒体库路径约 170–190 字符（且未启用长路径）时，带标题模式下整条被判“路径过长”阻塞，而旧的只用番号布局本来可以整理；没有逐条回退 |
| R6-02 | P2 | `covers.py:36-37`，调用点 `workflow.py:603`、`rescrape.py:361` | `poster_from_thumb` 只吞 `TargetExistsError` / `OSError`；材料化原语的其它 `MaterializationError`（`ArtifactPublishError` / `ArtifactWriteError` / `TemporaryCreateError` …，如杀毒软件占用、磁盘写满）会穿透：整理在影片已移动之后抛异常、字幕与其余分段留在源处、日志未收尾；批量重刮则整个任务抛出，所有条目的结果丢失 |
| R6-03 | P3 | `diagnostics/validation.py:324-329`（CLOSED，零 diff） | 冻结的 `diagnostics.check_plan` 仍硬编码 `库根\<番号>` 布局，会拒绝所有带标题的计划（实测 `DiagnosticsIntegrityError`）。目前应用层 / 编排层没有调用方，所以是潜在问题：任何将来把执行结果送进 diagnostics 的人都会踩到，且按门禁不能改 |
| R6-04 | P3 | `planning/paths.py:100`（`display_base`） | 只清理 Windows 非法字符与 C0 控制符；双向控制符（U+202E 等）、零宽字符、C1 控制符、孤立代理项原样进入目录名 / 文件名。来源网站标题不可信，U+202E 可使目录名在资源管理器中显示被反转（`FC2-1 ab‮gpj.exe`）。不是路径安全问题（路径校验仍通过），是显示欺骗 / 不可见字符 |
| R6-05 | P3 | `multipart.py:86-108`、`workflow.py:354` | `analyse()` 在 `async preview` 内同步执行，同号无后缀文件大小相同时做 `filecmp.cmp(shallow=False)` 全量比较（重复下载的大文件要读完两份）。事件循环被占用期间无法响应停止请求。本机热缓存下 2×600 MB 只要 0.22 s，冷盘 / 网络盘上会更久；未能在此环境测出冷盘耗时 |
| R6-06 | P3 | `multipart.py:128-140`（无后缀编号分支） | 无后缀同号分支不要求同目录、同扩展名（有后缀分支要求）。实测 `d1\FC2-PPV-1800001.mp4` + `d2\FC2-PPV-1800001.mkv` 被整理为同一作品的 `-1.mkv` / `-2.mp4`。同一作品的不同画质 / 重新编码版本会被当作“两段”；这是 Owner 要求的行为的自然外延，但预览行没有提示“来自不同目录 / 不同格式” |
| R6-07 | P3 | `rescrape.py:359-364`；`report.py` 缺口文案 | ① 重刮补封面是纯本地复制，但仍要先联网取元数据，元数据全失败时（`FAILED`）本地已有的 `thumb.jpg` 也不会复制成 `poster.jpg`；② 封面已由缩略图复制出来时，报告仍写“来源未提供 poster”，用户容易误以为封面缺失（测试把这条文案固定了） |

### R6-01 详述

- 现象：`title_budget` 用 `N = (259 - L - 27) // 2`（`L` = 库根长度）限定名字长度，只覆盖 `库根\<名>\<名>-cd10.ext + 字幕后缀` 这条路径。但同一份检查（`workflow.py:466-470`）还检查 `目标目录\.fc2tmp-<32hex>.part` 与 `…\extrafanart\.fc2tmp-….part`，后者长度为 `L + N + 59`。当 `L ≥ ~169` 时 `L + N + 59 > 259`，而 `title_budget` 仍给出 ≥ 8 的预算（直到 `L ≈ 190` 才回退为 0）。
- 实测（`expA2.py`，`LongPathsEnabled` 置为 0，库路径用 tmp 目录构造，标题 60 字符 / 8 字符，同一部影片分别以 `name_with_title=True / False` 预览）：

  | 库根长度 L | 标题长度 | 带标题 | 只用番号 |
  |---|---|---|---|
  | 171 | 60 | READY | READY |
  | 175 | 60 | **BLOCKED（261）** | READY |
  | 179 | 60 | **BLOCKED（263）** | READY |
  | 183 | 60 | **BLOCKED（265）** | READY |
  | 182 | 8 | **BLOCKED（261）** | READY |

- 影响：默认设置下，库路径较深的用户从 rc5 升级后，原本能整理的影片全部被阻塞（原因文案告诉用户缩短路径或启用长路径，可以绕开，不丢数据）。
- 建议：预算取 `min(媒体行, 临时文件行)`：`N ≤ 259 - L - 59`（extrafanart 临时文件）与现有 `2N + L + 11 + 余量 ≤ 259` 两者较小者；或在 `_attach_companions` 里对“带标题后过长而只用番号不过长”的条目逐条回退为只用番号计划（需要预览阶段重新规划，改动较大，故首选前者）。

### R6-02 详述

- 现象：`covers.py:36` 的 `except (TargetExistsError, OSError)`；`materialize_atomic_bytes` 的失败是 `MaterializationError` 的子类（`TemporaryCreateError` / `ArtifactWriteError` / `ArtifactPublishError` / `ArtifactCleanupError` / `InvalidTargetPathError` / `TargetInaccessibleError` …），它们**不是** `OSError`。
- 复现（`expC.py`）：把 `covers.materialize_artifact` 替换为抛 `ArtifactPublishError(13)`（模拟杀毒软件占住刚写入的文件）：两部各带一个 `.zh.srt` 的影片整理后，`session.execute()` 抛出 `ArtifactPublishError`；影片与 NFO、`thumb.jpg` 已入库，两个字幕仍在源目录，日志文件存在但没有 `finish`（没有收尾记录）。同样的替换下 `rescrape(..., mode="images")` 整体抛出，其余条目的结果全部丢失。
- 影响：不丢数据（影片已安全入库，字幕仍在源处，可由日志核验 / 补完动作恢复），但属于“封面这种可选附属动作的失败拖垮整轮整理 / 重刮”的错误隔离缺陷，且发生在影片已移动之后——用户看到的是异常而不是结果表。
- 建议：`poster_from_thumb` 改为 `except Exception`（或至少 `MaterializationError`）并返回 `None`；调用方已有“poster 缺失”的缺口文案可用。

### R6-03 ~ R6-07

证据见上表与第“各项变更”一节；建议：

- R6-03：在文档 / 门禁中登记“diagnostics 不支持带标题计划”，或在授权清单中增加该文件的最小放宽；当前无需修代码。
- R6-04：`display_base` 中把 Unicode 类别 `Cf`、`Cs`、`Cc`（C1）以及 U+2028/2029 也替换为空格（或删除）。
- R6-05：`await asyncio.to_thread(analyse, items)`；并对大小相同的文件先比较首尾若干 MB 再全量比较。
- R6-06：无后缀编号组至少在预览行写明“这些文件来自不同目录 / 不同格式”；或与有后缀分支一致，要求同目录、同扩展名，否则阻塞并写明原因。
- R6-07：封面复制不依赖元数据成功：扫描阶段发现“有 `thumb.jpg` 无 `poster.jpg`”时先本地复制；文案在封面由缩略图复制时改为“封面由缩略图复制”。

## 各项变更

### 1. 带标题名称

- **`_check_layout`（执行层）**：只放宽目录名一条规则。对照 `tests/app_rc6` 的 7 种组合与我的补充推演：嵌套路径（`<番号> a\b`）被 `_child_name` 拒绝；空标题（`<番号> `）被长度判断拒绝；缺空格（`<番号>x`）、前缀不是本番号、影片名 / NFO 名与目录名不一致均被拒绝；`base` 经 `validate_created_component`（非法字符、尾部点 / 空格、保留名）校验；`names` 两两大小写无关冲突检查保留。其余检查（图集、操作图、源路径、清单）未改。未发现新的洞。
- **冻结代码中其它按“只含番号”假设的位置**：全库 grep `canonical_number` / `target_directory`：执行器、预检、目录、材料化、seal（只哈希字段）、编排模型（只比较 `canonical_number`）都不依赖目录名等于番号，真实 P4 链路下的预览 / 执行 / 重试均通过。唯一例外是 diagnostics（R6-03，无调用方）。
- **标题清理**：Windows 非法字符 / 控制符→空格、空白折叠、去首尾点和空格、按 UTF-16 码元截断且不切代理对、截断后补“…”、清理后为空→只用番号；`validate_path_component` 在规划阶段再次校验。实测（`expB.py`）：`CON`、`x ...`、41 / 40 / 39 字符边界、`…` 连续、非 BMP 全部给出合法名；不足之处见 R6-04。保留名不会成为问题，因为名字总以番号开头。
- **同一番号不同标题 / 已有目录**：`library_work_directories` 只扫描库根一层（单次 `scandir`），不区分大小写比较（`casefold`）；`FC2-xxx`、`FC2-xxx 任意标题` 都算；已有目录与计划目录不同 → 该条 `multipart_blocked`，并出现在报告与 `excluded_indices` 中。实测：已有 `fc2-1800007 TITLE A A`（仅大小写不同）→ 被 P4 预检以“目标已存在”阻塞；已有 `FC2-1800021` / `FC2-1800021 Another Title` → 阻塞、源文件字节不变、库中不新增目录。号码为 `None` 的条目不会进入该分支（只处理 READY）。
- **路径长度**：见 R6-01（真实检查用的是实际路径长度，只有预算公式不一致）；`path_too_long` 排除逻辑保持有效。
- **崩溃 / 续传**：`expB.py` B2 把已整理的 `-1/-2` 作品人为恢复到“P4 刚发布 `<名>.mp4`、第 2 段与字幕仍在源处”的状态：`verify_run` 报 `COMPLETED_WITH_GAPS`（含“第 1 段尚未改名”），`finish_companions` 把第 1 段改名并移动第 2 段与两个字幕，结果 `COMPLETED`，源目录清空。
- **设置**：旧 `settings.json`（无字段）加载为 `True`；`settings_key` 含该项；CLI `config --name-with-title yes|no` 存在并显示；GUI 没有该开关（仅 CLI，文档已写）。

### 2. 同号无后缀、内容不同 → `-1` / `-2`

- 文件名顺序确定（`casefold` 基名，再 `normcase` 路径）；超过 20 个先阻塞（不读文件）；逐字节相同（大小相同才全量比较）整组阻塞并写明；读不了文件整组阻塞；有后缀与无后缀混合仍阻塞（B6）；3 个文件其中 2 个相同整组阻塞（B5）。
- 字幕：每段的字幕目标为 `<名>-K.<后缀>`（B1 中两个目录各自的 `.zh.srt` 分别跟随各自的影片）；`next_window` 按番号把同号文件放进同一轮。
- 重刮布局识别：`_PART_STEM` 用惰性 `.+?` 加整串锚定，标题自身以 `-1` 结尾时 `stem == dirname` 优先判为单文件，不会误判；`-cdN` 与 `-N` 都需要 N≥2 且序号连续、且不能同时存在 `<目录名>.<ext>`；仅以番号开头的目录名要求其后是空格才算作品目录。发现的唯一可疑点是用户自建的 `FC2-xxx 任意名` 目录与同名影片会被当作“已整理”并可被补写缺失文件（P3 级，未单列）。
- 见 R6-05、R6-06。

### 3. 封面

- `poster_from_thumb`：只在 `thumb.jpg` 是普通文件（`islink` 与 `isfile` 判断）、JPEG 魔数 `FFD8FF`、≤16 MB 且 `poster.jpg` 不存在（`lexists`）时才复制；写入走 O_EXCL 原语（不覆盖，竞争时 `TargetExistsError`）。整理路径中只在条目完全成功（`done`）之后调用，放在 `continue` 之前，符合预期。日志的 `artifacts` 清单未改变（poster 目标原本就在清单里，复制后反而更少“缺失”）。
- 缺陷见 R6-02、R6-07。

### 范围门禁

- `git diff --stat 309fd5e..5bc19d7 -- src/fc2_organizer` 只有 `execution/validation.py`、`planning/{paths,planner,policy}.py` 四个文件；`test_rc6_core_authorisation_is_exactly_four_files_and_nothing_else` 与 `ZERO_DIFF` 的负向前瞻正则按文件名放行这 4 个，其余（`execution/transfer.py`、`seal.py`、`planning/models.py`、`diagnostics/validation.py`、`fc2_metadata_core/*` …）仍为零 diff；309 个应用层 / 门禁测试通过。门禁按文件名而不是按内容授权，因此四个文件内的改动范围靠评审（本报告）而不是门禁保证；这四个文件的 diff 我逐行读过，仅含带标题策略。

## 未能验证的内容

- 真实 Windows `LongPathsEnabled=0` 下的真实路径创建（>259 字符的路径本机无法创建；R6-01 用 `long_paths_enabled` 打桩 + 预览阶段长度判断复现，未经真实执行器验证）。
- 冷盘 / 网络盘上同号大文件全量比较的耗时（R6-05）。
- GUI 界面（未启动 tkinter）；安装版 / 联网的 G6 门禁（无网络、不动 ffcc-release）。
- 全部 CLOSED 单元测试（约 2155 个）：只跑了与规划 / 执行 / 编排 / diagnostics / 契约相关的子集（见上表）；全量运行约需 40 分钟，被中止。
