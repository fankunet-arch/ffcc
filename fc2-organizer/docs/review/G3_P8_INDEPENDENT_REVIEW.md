# G3 Phase 8 发布独立审核报告（FC2 Organizer 1.0.0rc1）

| 项 | 内容 |
|---|---|
| 审核者 | independent review agent (G3), no authorship of the code（独立审核代理；未参与本代码的编写） |
| 被审提交 | `8bc01379792f69d84d55808c166bfdf82485122b`（分支 `claude/v1-final`） |
| 工作树状态 | 审核开始时不干净：`LESSONS_LEARNED.md` 有未提交修改，`docs/acceptance/evidence/PHASE8_RC1_50ID/` 未跟踪。审核进行中又出现两个未跟踪文件（并行工作产生）：`tests/app_v1/test_app_amane_scale.py`（创建于 20:47，晚于本审核的 pytest 运行）与 `docs/review/G2_P7_INDEPENDENT_REVIEW.md`（20:54）。以上均不属于被审提交，本审核未把它们作为被审对象 |
| 日期 | 2026-11-30 |
| 环境 | Windows 11 Pro 10.0.26300，Windows PowerShell 5.1.26100，CPython 3.14.10（`venv-ffcc-dev`），系统区域设置 GBK（cp936），无管理员权限 |
| **结论** | **FAIL** |

结论说明：

* 作为**正式 V1.0 发布**：FAIL。G1 / G2 门禁尚未开始（G3-02，P0），阻断发布的 Owner 事项 OD-1 / OD-6 未签署；安装 / 卸载脚本在非空安装目录中会删除用户文件（G3-01，P1）。
* 作为 **1.0.0rc1 候选**：修复 G3-01 并处理 P2 项后，可再做一次 G3 delta；业务闭环本身（扫描 → 预览 → 确认 → 整理 → 结果 → 导出 → 核验）在 GUI 与 CLI 中都可达。

本报告中 **[事实]** = 本审核亲自运行命令或读到代码行得到的结果；**[推断]** = 基于事实的判断；**[未知]** = 没有证据。

---

## 1. 本审核实际执行的命令与结果

| # | 命令 / 操作 | 结果 |
|---|---|---|
| R1 | `PYTHONUTF8=1 python -m pytest -q -p no:cacheprovider tests/app_v1` | **[事实]** `18 passed in 11.39s`（security 5 + workflow 6 + P7 文件安全 7；运行时 `test_app_amane_scale.py` 尚不存在） |
| R2 | `python tools/build_v1_release.py --out ...\g3\build1 --app-only --allow-dirty` | **[事实]** 成功；`package_sha256 = c122138d0032b0c7759b623ef3d729632d494c435e99028625195d0618771b36`，`dirty: true` |
| R3 | 同一命令输出到 `...\g3\build1b`（同 label、同提交） | **[事实]** `package_sha256 = 7b167534825b35c1749fb4b77a86552e0b7f1c8d1d773a4ce6cc2a3ddfcab500` —— **与 R2 不同**（见 G3-08） |
| R4 | 同一命令 `--label 1.0.0rc1-g3b` 输出到 `...\g3\build2` | **[事实]** 成功；`e901089017a5c741fc6a0274a9a6934f84e0ee83b448bb069e125b44ad44ddfe` |
| R5 | `python tools/verify_v1_install.py --release-a build1 --release-b build2 --work ...\g3\cycle --out ...\g3\cycle.jsonl`（运行一次；运行前后均确认开始菜单无 `FC2 Organizer.lnk`） | **[事实]** **16/16 PASS**；`windows_powershell = 5.1.26100.9818` |
| R6 | 实验 exp1：安装目录预先存在用户的 `previous\my-movie-previous.mp4`、`current\my-movie-current.mp4`、`keep.txt`，执行 build1 的 `install.ps1 -InstallRoot <该目录> -NoShortcut`，再执行 `uninstall.ps1` | **[事实]** 安装 exit 0，`previous\my-movie-previous.mp4` **被删除**，用户的 `current` 被改名为 `previous`；卸载 exit 0 并打印“你的媒体文件与媒体库未被改动”，此后目录只剩 `keep.txt`——**两个用户文件都已丢失**（G3-01） |
| R7 | 实验 exp2：安装 build1 → 启动 GUI（pythonw，临时 FFCC_HOME）→ 在 GUI 运行时用 build2 升级 | **[事实]** 升级 exit 0，`current = 1.0.0rc1-g3b`、`previous = 1.0.0rc1`，GUI 正常退出（exit 0） |
| R8 | 解压的随附运行时：`PYTHONPATH` / `PYTHONHOME` 指向无效目录后打印 `sys.path` 与 flags | **[事实]** `sys.path` 只有 `runtime\Lib`、`runtime\DLLs`、`vendor`、`app`；`isolated=1`、`ignore_environment=1`、未导入 `site` —— `._pth` 隔离有效 |
| R9 | 解压包的 `ffcc-cli.cmd scan <目录>`，目录中有 `FC2-PPV-1234567 ♡ canción ñ.mp4`，标准输出重定向到文件，无任何 `PYTHON*` 变量 | **[事实]** `UnicodeEncodeError: 'gbk' codec can't encode character '\u2661'`，exit 1（G3-04） |
| R10 | `ffcc doctor` 标准输出重定向（cp936，无 `PYTHON*` 变量） | **[事实]** 在 `cli.py:132` 打印 `✓` 时 `UnicodeEncodeError`（G3-04） |
| R11 | 临时 home 中造一个 `state=started` 的执行日志，连续两次 `ffcc verify --mark-reviewed` | **[事实]** 两次都“已标记为已核验”，之后 `pending_runs()` 仍返回该日志，文件名变为 `run-…reviewed.reviewed.json`（G3-03） |
| R12 | 临时 home 写入非法 `settings.json`，分别用随附 `python.exe` 与 `pythonw.exe` 执行 `-m fc2_organizer_app gui` | **[事实]** python.exe 打印“错误：无法读取配置文件”exit 1；**pythonw.exe 约 2 秒后 exit 1，没有任何对话框**（G3-05） |
| R13 | 开发 venv 启动 GUI，`FFCC_HOME` = 临时目录，`FFCC_GUI_SMOKE_EXIT_MS=3000` | **[事实]** exit 0，约 4 秒 |
| R14 | CLI 配置实验（临时 home）：`--token-stdin`（管道）、`--source-url bogus=...`、全部 `--disable`、`--mode amane --amane-url http://192.168.1.5:8000`、amane 模式对 `127.0.0.1:9` 预览 | **[事实]** token 保存且不回显；未注册来源被拒绝；“至少需要启用一个来源”；非本机 http 地址**保存成功**、到使用时才报错；预览报“无法连接 Amane 宿主或认证失败（connection）” |
| R15 | `normalize_fc2_number` 对 10 种文件名 | **[事实]** `FC2-PPV-1234567`、`fc2ppv-1234567`、`FC2PPV_1234567`、`fc2-1234567`、`fc2ppv1234567`、带前缀 `[abc]` 均识别为 `FC2-1234567`；`fc2ppv 1234567`、`FC2 PPV 1234567`、纯数字不识别 —— 与 USER_GUIDE 第 6 节一致 |

未执行（按任务限制）：50-ID 网络门禁、任何外部元数据网站访问、完整发布（含 `amane-plugin/`）构建、真实 Amane 宿主。

---

## 2. D1 检查表（用户不改源码即可完成的能力）

| 能力 | GUI | CLI | 备注 |
|---|---|---|---|
| 选择源目录与目标目录 | ✓ 输入框 + “选择…”（`gui.py:118-124`），记住上次路径 | ✓ `scan/preview/organize <source> --library`，`config --library` | GUI 拒绝“媒体库位于源目录之内”（`gui.py:227`），CLI 无此检查（G3-13） |
| 配置 Amane 宿主 | ✓ 设置对话框：模式 / 地址 / token（掩码）/ 写入确认（`gui.py:401-416`）；**无“清除 token”** | ✓ `--mode/--amane-url/--token-stdin/--clear-token/--ack-metadata-writes` | 非本机 http 地址可保存，使用时才失败（G3-13） |
| 配置元数据来源 | △ 只能启用 / 停用来源、并发、超时；**不能改来源地址** | ✓ `--enable/--disable/--source-url/--concurrency/--source-deadline` | G3-13 |
| 扫描 | ✓（在 Tk 主线程同步执行，大目录会卡住界面） | ✓ `scan` | G3-13 |
| 批量获取元数据 | ✓ “② 获取元数据并预览” | ✓ `preview` / `organize` | |
| 任务状态 / 进度 | △ 元数据阶段有进度条；**整理阶段状态栏被“正在获取元数据 N/N”覆盖**；重试轮计数错误 | △ 只有开始一行与最终汇总，没有过程进度 | G3-06 |
| 整理预览 | ✓ 表格 + 详情 | ✓ 逐条打印 + 自动导出 CSV/JSON | |
| 确认 | ✓ `askyesno` | ✓ `[y/N]`（`--yes` 仅脚本） | |
| 失败原因 | ✓ “原因”列 + 选中行详情 | ✓ “原因：” 行 | |
| 重试失败项 | △ 只覆盖 P4 可重试项；**字幕等关联文件失败（“部分成功”）无法重试** | △ 同左 | G3-07 |
| 查看与导出结果 | ✓ 表格 + “导出结果” + 自动导出 | ✓ 自动导出到 `<home>\reports` 并打印路径；**输出重定向时可能崩溃** | G3-04 |
| 中断核验 | ✓ 但“标记为已核验”无效 | ✓ `verify`，`--mark-reviewed` 无效 | G3-03 |
| 启动失败可见性 | ✗ 配置文件损坏时 pythonw 静默退出 | ✓ 打印错误 | G3-05 |

结论：D1 的全部能力在 GUI 与 CLI 中**都可达**，但进度、关联文件重试、核验标记、错误可见性四处不完整（均为 P2）。

---

## 3. D3 检查表（安装 / 升级 / 卸载）

| 项 | 结果 | 依据 |
|---|---|---|
| 全新安装（经 install.cmd → PowerShell 5.1） | PASS | R5 `fresh-install` |
| 依赖安装 / 检查 | PASS | 构建后自检（`build_v1_release.py:181-188`）、安装前自检（`install.ps1:48-50`）、启动时 `runtime_problems()`；R5、R8 |
| 官方 Amane 插件安装 | 未由 G3 验证 | 按任务只构建了 `--app-only`；插件安装是 Amane 界面中的手工步骤（`INSTALL_UPGRADE_UNINSTALL.zh-CN.md` §6），证据只有 P5-C2 |
| 配置初始化 | PASS | R5 `config-init`、R14 |
| 启动 / 退出（CLI、GUI） | PASS | R5 `cli-version`、`gui-start-exit`；R13 |
| 升级已有环境 | PASS | R5 `upgrade`；R7（GUI 运行中升级） |
| 配置保留 | PASS | R5 `config-preserved-after-upgrade/uninstall` |
| 安装失败恢复 | PASS（已注入的两个点） | R5 `after-check`、`during-swap`；第 5 步（切换后的快捷方式 / 安装记录）失败未覆盖（G3-14） |
| 卸载 | PASS（干净的默认目录）/ **FAIL（非空目录）** | R5 `uninstall`；R6 |
| 包完整性 | PASS（SHA-256 校验，篡改被拒绝）；**可复现性 FAIL** | R5 `tampered-package-rejected`；R2 vs R3（G3-08）；只是完整性校验，不是来源认证（G3-14） |
| 升级 / 卸载绝不删除用户媒体或媒体库 | **FAIL** | R6（G3-01）；验证工具只在专用空目录中测试，从未覆盖“安装目录内已有用户文件” |
| `._pth` 隔离 | PASS | R8 |
| 随附 CPython 的许可证文件 | 部分 | `runtime/LICENSE.txt` 存在，但不含 OpenSSL / Tcl/Tk / zlib / SQLite / expat / mpdecimal / zstd 等的许可文本（G3-09） |

---

## 4. 兼容矩阵超范围声明检查（D4）

逐行核对 `docs/user/COMPATIBILITY_MATRIX.md` 中每个 SUPPORTED：

| 行 | 声明 | 证据核对 | 判定 |
|---|---|---|---|
| Windows 11 Pro x64 | SUPPORTED；依据“安装循环 16/16（`PHASE8_INSTALL_CYCLE_*.jsonl`）” | **[事实]** 仓库中没有任何 `PHASE8_INSTALL_CYCLE_*` 文件（全仓 grep 只命中矩阵本身）。G3 的 R5 独立复现 16/16 | 结论成立，**引用的证据不存在**（G3-10a） |
| 随附 CPython 3.14.10 | SUPPORTED；“启动时检查，不一致拒绝运行” | **[事实]** `runtime_check.py:14,20` 只比较 `(3, 14)`，任何 3.14.x 都通过 | 运行时本身成立；“不一致拒绝运行”对补丁版本**不成立**（G3-10c） |
| 其他 3.14 补丁版本 | UNSUPPORTED | 代码并不拒绝；EL-006 称其为 `UNVERIFIED` | 文档自相矛盾（G3-10c） |
| 依赖 httpx 等 5 项 | SUPPORTED（固定） | `runtime_check.py:15,22-29` 逐个精确比较；构建时 `build_vendor` 同样检查 | 成立 |
| 本地 NTFS 同盘 | SUPPORTED | `tests/app_v1/test_p7_filesystem_safety.py`（R1 中全部通过）、`PHASE7_FS_SAFETY_EVIDENCE_20261130.jsonl` | 成立 |
| 跨盘（回环 SMB） | SUPPORTED | PHASE7 jsonl 中 `cross_volume` 三次 success；R1 中 `share_dir` 用例通过（未跳过）。jsonl 本身不记录卷 / 共享路径 | 成立（证据粒度偏粗） |
| `LongPathsEnabled = 0` | SUPPORTED | PHASE7 `beyond_max_path` 三次、EL-011 | 成立 |
| SC-01 / SC-02 来源插件 | SUPPORTED（19/19） | `P5_C2_COMPATIBILITY_MATRIX.json` `status[0..1] = SUPPORTED` | 成立 |
| SC-03 / SC-04 来源插件 | SUPPORTED | 同上 `status[2..3]` | 成立 |
| SC-03 / SC-04 批量集成 | SUPPORTED（V-HOST 43/43） | **[事实]** `P6_C1_HOST_MATRIX.json` `summary = {total 43, pass 43}` 是**两个宿主合计**：v0.15.0 20 项、v0.18.0 20 项、共享 3 项 | 结论成立，“每个宿主 43/43”的写法夸大计数（G3-10d）；且这是 `fc2_amane_batch` 对受控上游夹具的门禁，不是打包后的 GUI/CLI 对真实来源的端到端验证（[推断]，P3 说明） |
| `av123` / `fc2db_net` 可用；多来源 49/50 | SUPPORTED | **[事实]** 引用的 `PHASE8_50_ID_GATE_DIAGNOSTIC_20261130T181254Z` 是 **diagnostic** 运行（文件自述 “does NOT replace the primary result”），代码 `21a088a`、工作树不干净。被审提交上的 primary 运行（`PHASE8_RC1_50ID/PHASE3_50_ID_GATE_PRIMARY_20261130T194156Z`，`8bc0137`、干净，数字相同）在仓库中**未跟踪** | 数字一致，但正式依据不在被审提交中（G3-10b） |

未发现把明确未验证的组合标为 SUPPORTED 的情况（Windows 10、长路径开启、FAT32/exFAT、NAS、冻结桌面版批量集成都标为 UNVERIFIED / BLOCKED）。问题集中在**证据引用与执行力度的措辞**上。

---

## 5. 发现（Findings）

严重度：P0 = 发布阻断；P1 = 发布前必须修复；P2 = 应当修复；P3 = 说明 / 建议。

### G3-01（P1）安装 / 卸载在非空安装目录中删除用户文件

* **[事实] 代码**：`install.ps1:39` 对任意 `-InstallRoot` 直接 `New-Item -Force`，不检查目录是否为空或是否为本软件的安装；`install.ps1:58` 无条件 `Remove-Item -Recurse -Force $previous`，`install.ps1:59` 把已有的 `current` 改名为 `previous`；`install.ps1:91` 随后写入 `install.json`。`uninstall.ps1:17-20` 只要有 `install.json` 就递归删除 `current` 与 `previous`，不核对它们是否是本软件的版本目录。
* **[事实] 复现**（R6）：安装目录中预先放用户的 `previous\my-movie-previous.mp4` 与 `current\my-movie-current.mp4`。安装后前者已被删除、后者被移入 `previous`；卸载后两者都不存在，脚本仍打印“你的媒体文件与媒体库未被改动”。
* **影响**：违反合同 D3“卸载 / 升级绝不删除用户媒体或媒体库”，并给出虚假的安全声明。触发条件是用户用 `-InstallRoot` 指向一个已有 `current` / `previous` 子目录的位置（文档 §2 明确鼓励自定义位置，例如 `D:\Apps\FFCC`）。默认位置 `%LOCALAPPDATA%\Programs\FFCC` 下不会触发。[推断] 发生概率低，但后果是不可恢复的数据删除，且 `install-cycle` 验证工具从未测试这种情况。
* **修复建议**：① 安装时，`InstallRoot` 已存在时只接受“空目录”或“含本软件 `install.json` 的目录”，否则拒绝；② 删除 / 改名 `previous`、`current` 之前确认其中的 `VERSION.json` 的 `product == "FC2 Organizer"`，否则拒绝并说明；③ 卸载同样逐目录核对；④ 验证工具增加“安装目录含用户文件”的负例。

### G3-02（P0，治理）G1 / G2 未进行，阻断发布的 Owner 事项未签署

* **[事实]** `docs/review/V1_GATE_RECORD.md`“后续门”表：G1（Phase 6 完整集成）、G2（Phase 7 真实整理与文件安全）、G3 均为“未开始”；`docs/review/` 中没有任何 `G1_*` / `G2_*` 报告。同一文件写明 `GOV-R5R3-CRED: ACCEPTED-LIMITATION — PENDING OWNER RATIFICATION（Owner 签署前不得发布 / G3）`。`V1_OWNER_DECISIONS.md` 中 OD-1（阻断发布）“待签署”、OD-6 生产试用（阻断发布）“待安排”。
* **[事实]** ERROR_LEDGER 中 EL-011、EL-014、EL-015、EL-017、EL-018、EL-020 等的关闭条件写的是“待 G1 / G2 核对”。
* **[事实]** 审核进行中，工作树出现未跟踪的 `docs/review/G2_P7_INDEPENDENT_REVIEW.md`（同一提交 `8bc0137`），其结论行为“FAIL（2 个 P1，4 个 P2，6 个 P3；无 P0）”。G3 没有审核该报告的内容；它说明 G2 正在进行且尚未通过。G1 仍没有任何记录。
* **影响**：本次 G3 是在前置门禁缺失的情况下进行的；即使所有代码问题修复，候选也不能被标为正式 V1.0。CHANGELOG 已如实写“候选版本；未经 Owner 生产验收”，这一点是诚实的。
* **修复建议**：完成并记录 G1、G2；Owner 签署 OD-1、安排 OD-6；之后再做 G3 delta。若 G1 / G2 已在仓库外完成，需把报告提交进 `docs/review/` 并更新 `V1_GATE_RECORD.md`。

### G3-03（P2）“标记为已核验”无效，中断提示永远重复

* **[事实]** `journal.py:88` 用 `glob("run-*.json")` 找日志，`run-xxx.reviewed.json` 同样匹配；`cli.py:225` 与 `gui.py:344` 只改名、不改 `state`，文件内容仍为 `"started"`。R11：两次 `--mark-reviewed` 后日志仍是 pending，文件名变为 `.reviewed.reviewed.json`。
* **影响**：每次启动 GUI 都弹出“发现上次未正常结束的整理记录”，`doctor` 一直警告；用户无法在软件内结束核验流程。不涉及媒体文件。
* **修复建议**：标记时原子写入 `state = "reviewed"`（或移到 `journal/reviewed/`），并让 `pending_runs` 只认 `state == "started"` 且排除已标记文件；增加测试。

### G3-04（P2）CLI 输出被重定向 / 管道时在非 UTF-8 代码页下崩溃

* **[事实]** 随附运行时因 `._pth` 处于隔离模式（`ignore_environment=1`，R8），`PYTHONUTF8` / `PYTHONIOENCODING` 不生效；cli 用普通 `print` 输出。R9：随附 `ffcc-cli.cmd scan` 对含 `♡` 的文件名、输出重定向时 `UnicodeEncodeError`、exit 1；R10：`doctor` 只要重定向就在 `✓`（`cli.py:132`、`145`）处崩溃。
* **影响**：中文 Windows（GBK）用户把 `preview` / `organize --yes` / `doctor` 的输出写入日志文件或管道时会得到 traceback；FC2 文件名与标题常含 `♡`、emoji、韩文等 GBK 外字符。[推断] 预览阶段的打印在执行之前，因此不会造成半途整理；但 `organize` 结果行打印（`cli.py:196-197`）在导出报告（`cli.py:201`）之前，结果阶段崩溃会丢失本轮的 CSV/JSON 报告（执行日志仍在）。验证工具 `cli()` 用 `errors="replace"` 解码且只检查 `"1234567"`，因此没有发现。
* **修复建议**：在 `main()` 开头 `sys.stdout.reconfigure(errors="backslashreplace")`（stderr 同样处理），或在 `ffcc-cli.cmd` 中使用 `-X utf8`；把 `✓/×/→` 换成 ASCII 或保证可编码；先导出报告再打印；增加“cp936 + 重定向 + 非 GBK 文件名”的测试。

### G3-05（P2）GUI 在配置文件损坏时静默退出

* **[事实]** `OrganizerApp.__init__` 调用 `load_settings`（`gui.py:63`），`SettingsError` 一直传到 `cli.main`，由 `print(..., file=sys.stderr)` 输出（`cli.py:296-298`）；开始菜单快捷方式使用 `pythonw.exe`（`install.ps1:80`），没有控制台。R12：pythonw 约 2 秒后 exit 1，没有任何对话框。[推断] amane 模式下 token 文件格式非法时 `_refresh_mode`（`gui.py:161`）中的 `read_token` 同样会在启动时抛出 `SettingsError`，结果相同。
* **影响**：用户双击快捷方式后“什么也没发生”。`run_gui` 只对运行时 / 依赖问题弹对话框（`gui.py:459-463`）。
* **修复建议**：`run_gui` 捕获 `SettingsError` 并以对话框显示，提供“恢复默认配置（先备份原文件）”；`_refresh_mode` 中容错显示“token 文件格式非法”。

### G3-06（P2）进度与状态显示不准确

* **[事实]** `_poll_progress`（`gui.py:207-216`）只要 `busy` 且 `pending_total` 非零就每 250 ms 覆盖状态栏为“正在获取元数据：已完成 N / N”；`pending_total` 在整理（`on_organize`）时不清零，因此“正在整理（请勿关闭窗口）……”在 250 ms 内被覆盖，整理阶段没有任何进度。重试时 `pending_total = retryable`（`gui.py:306`），而 `ProgressEngine` 的计数在同一会话内累计（`engines.py:35-43`），显示的“已完成”会大于总数。CLI 在元数据阶段只打印一行开始信息（`cli.py:174`），直到全部完成才输出。
* **影响**：D1“查看任务状态 / 进度”只部分满足；整理阶段的“请勿关闭窗口”提示被覆盖（退出时仍有确认框，`gui.py:350`）。
* **修复建议**：整理时清零 `pending_total` 并显示执行阶段文本（或按 P4 结果逐条计数）；重试前记录计数基线；CLI 每完成若干条打印一次进度。

### G3-07（P2）关联文件（字幕）失败不可重试；用户说明与实际状态不符

* **[事实]** 影片成功但字幕未移动时，结果状态为“部分成功”（`report.py:109-110`）；该条目的 P4 `retry_kind` 为 none，不计入 `retryable`，“重试失败项”按钮不可用（`gui.py:173`）、CLI 不提示重试（`cli.py:203`）。`OrganizerSession.retry_companions`（`workflow.py:228-239`）没有被 GUI、CLI 或任何测试调用（全仓 grep 只命中定义处）。
* **[事实]** `USER_GUIDE.zh-CN.md:26`：“状态栏中的‘部分成功（未完成，可续传）’表示影片已整理但个别附属文件（例如某张图片）未完成，可以用「重试失败项」补齐”——代码中不存在这个状态名；“部分成功”（字幕问题，不可重试）与“未完成（可续传）”（P4 PARTIAL，可续传）是两个不同状态（`report.py:111-112`）。
* **修复建议**：在重试流程中接入 `retry_companions`（含确认），或在说明与结果中明确“字幕需手工处理”；改正用户说明；增加测试。

### G3-08（P2）发布 zip 不可复现，且带入构建期 .pyc

* **[事实]** R2 与 R3（同提交、同 label、同构建机）的 zip SHA-256 不同。逐项比较：1311 个条目，366 个内容不同，全部是 `__pycache__/*.pyc`（runtime 171、app 117、vendor 78）。原因：`build_v1_release.py:181-188` 的构建后自检用随附运行时导入应用与依赖，在 `package/` 内写出字节码，之后 `zip_dir`（`build_v1_release.py:191`）把它们一起打包；`copy_tree` 跳过 `__pycache__` 的意图因此失效。`FIXED_TIME`（`build_v1_release.py:42`）表明作者意图是确定性打包。
* **[推断]** 这些 .pyc 记录的是构建时复制出的源文件 mtime，而解压后的 .py mtime 是 `FIXED_TIME`，因此它们在用户机上会失效并被重新生成——带入它们没有收益。
* **影响**：任何人无法通过重建来验证发布物与提交一致；包体增大。安装时的 SHA-256 完整性校验不受影响。
* **修复建议**：自检加 `-B`（隔离模式下环境变量无效，命令行选项仍有效），或在打包前删除 `__pycache__`，或在副本上自检；增加“两次构建哈希相同”的检查。

### G3-09（P2）第三方许可证声明不完整

* **[事实]** 部署包中只有 `runtime/LICENSE.txt` 与 7 个 vendor 包 dist-info 中的许可证文件。`runtime/LICENSE.txt`（35407 字节）中第三方部分只包含 bzip2 与 libffi；而包中实际随附 `libcrypto-3.dll` / `libssl-3.dll`（OpenSSL 3，Apache-2.0）、`tcl90.dll` / `tcl9tk90.dll` / `libtommath.dll`（Tcl/Tk 9.0）、`zlib1.dll`、`sqlite3.dll`、`pyexpat.pyd`（expat）、`_decimal.pyd`（mpdecimal）、`_zstd.pyd`、`_lzma.pyd`（xz），在包内找不到它们的许可文本；本产品自身也没有 LICENSE / NOTICE。
* **附带（P3）**：随附了 `_testcapi.pyd`、`_testinternalcapi.pyd`、`_ctypes_test.pyd` 等十余个仅供 CPython 自测的扩展模块。
* **修复建议**：增加 `THIRD_PARTY_NOTICES.txt`（可从 CPython 文档“Licenses and Acknowledgements for Incorporated Software”整理）；排除 `_test*.pyd`；补充产品许可证。

### G3-10（P2）兼容矩阵的证据引用与措辞问题

* **a [事实]** Windows 11 行引用的 `PHASE8_INSTALL_CYCLE_*.jsonl` 不在仓库中。（G3 的 R5 复现 16/16，结论本身成立。）
* **b [事实]** 来源行引用的 50-ID 证据是 diagnostic 运行（`21a088a`、工作树不干净、自述不替代 primary）；被审提交上的 primary 运行只存在于未跟踪目录 `PHASE8_RC1_50ID/`。
* **c [事实]** “其他 Python 版本（含 3.14 其他补丁版本）UNSUPPORTED”“启动时检查，不一致拒绝运行”——`runtime_check.py:20` 只比较 `(3, 14)`；EL-006 又称其他补丁版本为 `UNVERIFIED`，两处不一致。
* **d [事实]** SC-03 / SC-04 各写“V-HOST 43/43”，证据为两个宿主合计 43（各 20 + 共享 3）。
* **修复建议**：提交安装循环 jsonl 与 primary 50-ID 证据并改正引用；让运行时检查比较 `(3, 14, 10)`（或把文档改为“3.14.x 接受、3.14.10 已验证”）；把 43/43 改为“各 20/20，合计 43/43”。

### G3-11（P2）发布构建静默缺少验收报告

* **[事实]** `DOC_FILES` 包含 `docs/review/V1_FINAL_ACCEPTANCE_REPORT.md`（`build_v1_release.py:136`），但该文件在被审提交中不存在；构建器对不存在的文档直接跳过（`build_v1_release.py:205-206`），不报错。`CHANGELOG.md:15` 指向该报告作为已知局限的出处。
* **修复建议**：非 `--app-only` 构建时缺少任何 `DOC_FILES` 应失败；补齐验收报告或改正 CHANGELOG 引用。

### G3-12（P2）用户入口没有自动化测试

* **[事实]** 被审提交中 `tests/app_v1` 共 18 项：workflow 6、P7 文件安全 7、安全 / 依赖 5（静态检查）。（审核期间出现的未跟踪 `test_app_amane_scale.py` 是 amane 模式的 500 项工作流测试，同样不覆盖 CLI / GUI 入口。）`cli.py`、`gui.py`、`settings.py`、`report.py` 导出、`journal` 的标记流程都没有测试。G3-03、G3-04、G3-05 都是用最简单的入口用例就能发现的问题。
* **修复建议**：至少增加 CLI 子命令的子进程测试（含 cp936 重定向）、settings 读写 / 损坏、journal 标记、GUI 构造（`FFCC_GUI_SMOKE_EXIT_MS`）与对话框路径的测试。

### G3-13（P3）入口细节

* GUI 设置不能修改来源地址，也不能清除 token（CLI 可以）。
* CLI 不检查“媒体库位于源目录之内”（GUI `gui.py:227` 检查）；P4 也没有此检查（grep `src/fc2_organizer` 无对应逻辑）。[推断] 不会造成覆盖，但重复扫描已整理的文件。
* GUI 扫描在 Tk 主线程同步执行（`gui.py:242`），大目录 / 网络共享会卡住界面。
* `config` 接受非本机 http 的 Amane 地址，直到使用时才报错（R14）。
* `doctor` 在内置模式只列出来源，不检测可达性（`cli.py:144-145`），而用户说明写“检查……元数据来源 / Amane 连接”。
* 默认配置启用了矩阵中标为 BLOCKED 的 `javdb`。

### G3-14（P3）安装脚本健壮性

* [推断] 切换完成后第 5 步（读取 `VERSION.json`、创建快捷方式）失败时，脚本以错误退出且不写 `install.json`，之后 `uninstall.ps1` 会以“不是由本软件安装的”拒绝卸载。
* `-NoShortcut` 时仍打印“开始菜单「FC2 Organizer」”（R6 输出）。
* 卸载无条件删除开始菜单的 `FC2 Organizer.lnk`，不核对它指向的是否是本 `InstallRoot`。
* `SHA256SUMS` 与 zip 在同一目录、无签名：只能防损坏，不能证明来源；说明文档不应暗示更强的保证。
* 切换失败且回滚改名也失败时，提示“原有安装保持不变”并不准确（旧版本在 `previous\`）。

### G3-15（P3）凭据处理说明

* [事实] token 以明文保存在 `<home>\amane_token`，ACL 继承（用户 / SYSTEM / Administrators，R14），文档未说明是明文。界面掩码显示、不回显、不写入报告 —— 符合 D-CRED 的意图；D-CRED-1..3 只是 AST 静态检查（R1 通过）。
* [事实] OD-1 的理由写“凭据只在启动时构造一次”，实际每个 `OrganizerSession` 构造一次（每次 GUI 预览、每次 `doctor` / `preview`，`engines.py:91`、`gui.py:266`）。建议改正 OD-1 的表述，避免 Owner 在不准确的前提下签署。

### G3-16（P3）错误台账的时效性

* 未发现标为 FIXED / CLOSED 但实际未修复的条目；台账总体如实记录了现象、根因和无效的修复尝试（如 EL-005、EL-011）。
* 过时条目：EL-001 仍写“最终修复提交：待定”“待 G0”（G0 与 G0 delta 已完成，P6 已实现）；EL-004 产品部分仍为“OPEN（Phase 7）”，而 EL-011 已实现长路径预检；EL-007 仍为“OPEN（待 Phase 7 真实文件测试与 G2）”，而 PHASE7 证据已存在；索引行与正文状态需同步。
* EL-019（FIXED-UNVERIFIED，写明“G3 核对”）：G3 确认——R5 的 `fresh-install` 经 `install.cmd` 从 PowerShell 7 父进程启动 5.1 并通过；可以关闭。
* G3-01..G3-12 应作为新条目写入台账。
* `LESSONS_LEARNED.md` 在工作树中有未提交修改（阶段总结 B / C / D），不属于被审提交。

---

## 6. 发现汇总

| ID | 严重度 | 一句话 |
|---|---|---|
| G3-01 | P1 | install/uninstall 删除或移动非空 InstallRoot 中用户的 `previous` / `current`，并虚假声明媒体未改动 |
| G3-02 | P0 | G1 / G2 未开始，OD-1 / OD-6 未签署，按门禁记录不得发布 |
| G3-03 | P2 | “标记为已核验”无效（glob 匹配 `.reviewed.json`、state 不变），中断提示永久重复 |
| G3-04 | P2 | 随附 CLI 在 cp936 下输出重定向 / 管道时 `UnicodeEncodeError`（`♡`、`✓`） |
| G3-05 | P2 | 配置文件损坏时 GUI（pythonw）静默退出，没有对话框 |
| G3-06 | P2 | 整理阶段状态栏被元数据进度覆盖；重试计数错误；CLI 无过程进度 |
| G3-07 | P2 | 字幕失败（“部分成功”）不可重试，`retry_companions` 未接入；用户说明状态名与语义错误 |
| G3-08 | P2 | 发布 zip 不可复现（自检写入 366 个 .pyc 并被打包） |
| G3-09 | P2 | OpenSSL、Tcl/Tk、zlib、SQLite 等第三方许可证未随附；附带 CPython 自测模块 |
| G3-10 | P2 | 矩阵引用不存在的安装循环证据、diagnostic 50-ID 证据；补丁版本检查措辞不实；43/43 计数夸大 |
| G3-11 | P2 | 构建器静默跳过缺失的 `V1_FINAL_ACCEPTANCE_REPORT.md`（CHANGELOG 引用它） |
| G3-12 | P2 | CLI / GUI / settings / journal 标记 / 报告导出没有自动化测试 |
| G3-13 | P3 | GUI 缺来源地址 / 清除 token；CLI 缺目录重叠检查；GUI 同步扫描；doctor 不检测来源；默认启用 BLOCKED 的 javdb |
| G3-14 | P3 | 切换后步骤失败无 install.json、`-NoShortcut` 提示、快捷方式误删、仅完整性校验 |
| G3-15 | P3 | token 明文存储未说明；OD-1 中“只构造一次”表述不准确 |
| G3-16 | P3 | 错误台账部分条目过时；EL-019 经 G3 确认可关闭 |

## 7. 附：本审核产物位置（均在临时目录，未写入仓库）

* 构建：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\build1`、`build1b`、`build2`
* 安装循环：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\cycle.jsonl`
* 实验脚本：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\scripts\`（`zipdiff.py`、`lic.py`、`lic2.py`、`journal_probe.py`、`norm.py`、`mx.py`）
* 实验目录：`exp1`（G3-01）、`exp2`（GUI 运行中升级）、`rt`（解压的随附运行时）、`gbksrc` / `gbkhome`（G3-04）、`jhome`（G3-03）、`badhome`（G3-05）
