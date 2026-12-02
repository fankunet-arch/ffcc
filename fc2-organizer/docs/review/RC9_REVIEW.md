# FFCC 1.0.0rc9 复核记录

**性质：实现者自查，不是独立评审。** rc9 没有另起评审员；下面是我对改动逐条做的核对和测试对应关系，供 Owner 或后续独立评审使用。

## 1. 改动范围

| 区域 | 文件 | 说明 |
|---|---|---|
| 封闭包（已授权文件） | `src/fc2_organizer/planning/paths.py` | 新增 `strip_leading_number`；`display_base` 在清洗标题后调用它。该文件自 rc6 起就在门禁授权清单里，rc9 没有新增授权文件。 |
| 应用 | `src/fc2_organizer_app/sidecar_images.py` | 新增 `is_thumbnail_sheet_name`（文件名主干为 1–3 位 ASCII 数字）；`find_images` 跳过这类名字。`find_images` 仍然不递归、只看文件名、不打开文件。 |
| 应用 | `src/fc2_organizer_app/__init__.py` | 版本 `1.0.0rc9`。 |
| 工具 | `tools/image_pairing/*` | 共用识别模块 `ffcc_sheet_detect.py`；配对工具支持拼图；新增 `ffcc_dirty_repair.py`、`start_dirty_repair.cmd`、README、测试。 |
| 测试 | `tests/app_rc9/`、`tests/app_rc7/test_rc7_images.py`、`tests/amane_batch/test_amane_batch_scope_gate.py` | 见 §3。 |
| 文档 | CHANGELOG、USER_GUIDE、ERROR_LEDGER（EL-090、EL-091）、LESSONS_LEARNED（RC9 一节） | 简体中文。 |

Amane 固定的 `fc2_metadata_core`：零差异（范围门禁测试覆盖）。

## 2. 逐条核对

**R9-1 拼图不当普通图片。** 根因是旧配对工具递归进了 `320 - 10x10`，又按“文件夹里的番号”把 `0.jpg…` 当普通图片配对，并按字符串顺序给它们编了 `-image<K>`。
应用侧的 `find_images` 本来就不递归，所以应用不会进 `320 - 10x10`；但根部散放的 `0.jpg` 会被当普通图片，rc9 把 1–3 位纯数字名排除。
权衡：Owner 真有名为 `1.jpg` 的截图，应用不会再移动它（留在原处，不丢失）；配对工具在有 Pillow 时按内容判断，可以搬。已在 CHANGELOG 和用户手册写明。

**R9-2 作品目录名重复番号。** 重复发生在标题（来自来源站）本身以番号开头。修在 `display_base` 这个唯一的命名点，所以目录名、文件名、NFO 标题以外的所有名字同时受益。
`strip_leading_number` 只在“开头 = 可选括号 + FC2（任意大小写）+ 可选 PPV + 与本作品番号**完全相同**的数字（整个 token）+ 收尾符号”时才去掉；数字不同、数字只是前缀（`22135970`）、标题中间出现番号都原样保留。表驱动测试覆盖这些用例。

**R9-3 修复工具的识别。** 拼图只按内容认：尺寸能被 10 整除、小图宽 100–1000、宽高比 1.0–2.6、拼接缝比 ≥ 3（真实拼图 6–34，普通图约 1）、空格检查；还要通过“最后一张之前不应有大片空格”的组校验。
在 Owner 给的 23 张真实拼图上全部识别；合成的平滑 3200×1800 图、普通照片、小图都被拒绝。偏安全的方向：识别不出来就不动（例如整张接近纯色的拼图会漏修，不会误改）。

**R9-4 修复工具的安全性。** 只改名 / 同盘移动；目标已存在则整项不处理；改目录名时先改里面的文件、最后改目录，中途失败就不改目录；每步写 CSV 日志；撤销按日志倒序，位置被占用的步骤跳过并说明。
往返测试（修复 → 重新扫描为 0 → 撤销 → 目录树与原样一致）在单元测试里和安装版实机里各做了一次。

## 3. 测试对应

| 测试 | 覆盖 |
|---|---|
| `tests/app_rc9/test_rc9_names_and_sheets.py` | `strip_leading_number` 表、`display_base`、工具与应用两处规则一致、`find_images` 跳过数字名且不下钻、实验室端到端（拼图留在源、无 `-image` 文件；目录 `FC2-2213597 Weekend Limited`） |
| `tests/app_rc7/test_rc7_images.py` | 旧用例的 `1.jpg` / `2.PNG` 改成 `shot1.jpg` / `shot2.PNG`（有意的行为变化，已在 CHANGELOG 注明） |
| `tools/image_pairing/test_ffcc_dirty_repair.py`、`test_ffcc_image_pairing.py` | 拼图识别（正例 / 反例）、5 张与 12 张还原（含字符串顺序映射）、顺序错误拒绝、已存在文件夹阻止、无 Pillow、目录改名与伴随文件、冲突、往返与撤销、GUI（假主循环） |
| `tests/amane_batch/test_amane_batch_scope_gate.py` | rc9 允许路径；`planning/paths.py` 只能是 rc6 已授权的那一个封闭文件 |

全量回归两种模式各 9841 项通过、41 跳过；范围门禁 2 项当时因未提交文件而失败，提交后重跑通过（详见状态文档）。

## 4. 已知风险（未消除）

1. 只支持 10×10 拼图；其它网格的拼图不会被识别，也就不会被修复或保护（应用侧靠“数字名”规则保护根部散放的，文件夹里的本来就不进）。
2. 修复工具恢复的位置是 `<作品目录>\320 - 10x10\`，没有 `.trickplay` 层；Jellyfin 是否沿用取决于其设置，未用真实 Jellyfin 验证。
3. 作品里拼图 > 10 张且原编号中间缺号、其余又都是满的：还原编号会错位，工具核对不出来（README 与手册已写明，要求预览抽查）。
4. 没有在 Owner 的真实库上跑过；真实库里的目录名形态可能比样本更多（例如标题里番号后面接的符号）。
5. 修复工具改目录名后，NFO 里的标题、整理日志里的旧路径不更新。
6. 没有独立评审；复核者应优先看 `strip_leading_number` 的边界（`paths.py`）和 `ffcc_dirty_repair.py` 的映射 / 撤销。
