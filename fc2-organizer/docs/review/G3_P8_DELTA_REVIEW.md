# G3 Phase 8 delta 复核报告（FC2 Organizer 1.0.0rc2）

| 项 | 内容 |
|---|---|
| 审核者 | independent review agent (G3), no authorship of the code（独立审核代理；未参与本代码与修复的编写） |
| 被审提交 | `90375cbf1f168dbe5b90f2f4dece1f138743fc71`（分支 `claude/v1-final`，工作树干净；构建记录 `dirty: false`） |
| 基线 | G3 原审核 `8bc0137`（`docs/review/G3_P8_INDEPENDENT_REVIEW.md`） |
| 范围 | G3-01..G3-16 的修复（5296073 app 入口，90375cb 安装 / 发布物 / 文档）。2c38f72 / 2eba642 / 62a3907（P6）属于 G1，不在本次范围内 |
| 开发者处置 | `ERROR_LEDGER.md` EL-024：本报告只把它当作**声明**，逐项独立核对 |
| 日期 | 2026-11-30 |
| **结论** | **delta 范围：PASS WITH CONDITIONS**；**发布判定：仍为 FAIL / BLOCKED**（只因 G3-02 治理项，预期如此） |

结论说明：

* 唯一的 P1（G3-01，安装 / 卸载删除用户文件）已经关闭：我原来的复现以及伪造 install.json 的变体都被拒绝，用户文件逐字节不变。
* 仍未关闭的条件（P2）：G3-09（第三方许可证全文）、G3-10（rc2 安装循环证据没有提交）、新发现 G3D-01（残留的空 `.staging-*` 目录会让卸载永久失败）。
* G3-02 保持 OPEN。在 G1 / G2 通过、Owner 签署 OD-1 / OD-6 / OD-9 之前，rc2 不能标记为正式 V1.0。

**[事实]** = 本复核亲自运行或读到代码行；**[推断]** = 基于事实的判断。

---

## 1. 本复核实际执行的命令与结果

| # | 操作 | 结果 |
|---|---|---|
| D1 | `python tools/build_v1_release.py --out ...\g3\delta\build1 --app-only --allow-dirty` | **[事实]** `FFCC-1.0.0rc2-win-x64.zip`，SHA-256 `4fe9d8173e7411ad811dd0baa21879cb6e51c38f382d13d860b0de46be8cbb93`，`dirty: false` |
| D2 | 同一命令，输出到 `build1b`（同 label） | **[事实]** SHA-256 **相同**：`4fe9d817…cbb93` |
| D3 | 同一命令，`--label 1.0.0rc2-g3d`，输出到 `build2` | **[事实]** `551bc4ddf483aaf98d7a7e3bcdbc8c2501ff7f861fa1225456d4b0dbef3b23ed` |
| D4 | 检查 zip 内容 | **[事实]** 935 个条目；`.pyc` 0 个、`__pycache__` 0 个；没有 `_test*.pyd` / `_ctypes_test` / `xxlimited`；有 `THIRD_PARTY_NOTICES.txt` |
| D5 | `verify_v1_install.py --release-a build1 --release-b build2`（只运行一次；运行前后均确认开始菜单无 `FC2 Organizer.lnk`） | **[事实]** **20/20 PASS**（包括 4 个新增的所有权步骤），Windows PowerShell 5.1.26100.9818 |
| D6 | G3-01 复现 A：安装目录内有用户的 `current\家庭视频.mp4`、`previous\旅行.mp4`，没有 install.json | **[事实]** install exit 1（“不是空目录，也不是本软件的安装目录”）；uninstall exit 1；安装 + 卸载前后文件逐字节签名相同 |
| D7 | 复现 B：伪造 `install.json`（product = FC2 Organizer）+ 不属于本软件的 `current` / `previous` | **[事实]** install exit 1（“current 不属于本软件”）且没有改动；uninstall exit 0，两个用户文件都保留，只删除了伪造的 install.json |
| D8 | 复现 B2：伪造 install.json + 只有不属于本软件的 `previous` | **[事实]** install exit 1；用户文件保留 |
| D9 | 复现 E：已存在的空目录 → 安装 → 在安装目录中放入 `notes.txt` → 卸载 | **[事实]** 安装成功；卸载后只剩 `notes.txt`，并提示“已原样保留” |
| D10 | 复现 C：伪造 install.json **并且**在用户的 `current` 中伪造 `VERSION.json`（product = FC2 Organizer） | **[事实]** install exit 0，用户的 `family.mp4` 被改名移入 `previous\`（见 G3D-03：只有同时伪造两个所有权标记才会发生） |
| D11 | 复现 I：正常安装后，在安装目录中留下一个空的 `.staging-deadbeef` 目录，执行卸载两次 | **[事实]** 两次都 exit 1：`uninstall.ps1:39` 报 `Cannot bind argument to parameter 'Path' because it is an empty string`；第一次已删除 `current`，留下 `install.json` 与 `.staging-*`；之后每次重跑都同样失败（G3D-01） |
| D12 | 解压的 rc2 包：`ffcc-cli.cmd scan`（文件名含 `♡`、`ñ`）与 `doctor`，输出重定向到文件，cp936，没有任何 `PYTHON*` 变量 | **[事实]** 都是 exit 0；无法编码的字符输出为 `\u2661`、`\xf1`、`\u2713`；管道输出同样正常 |
| D13 | 解压的 rc2 包：`FFCC_HOME` 指向一个 `settings.json` 损坏的临时目录，按开始菜单的方式启动 `runtime\pythonw.exe -m fc2_organizer_app gui`（工作目录 = 安装目录） | **[事实]** 进程不退出；UI Automation 读到窗口“FC2 Organizer”、按钮“是(Y) / 否(N)”和正文“配置文件无法使用：无法读取配置文件 settings.json……是否把它改名为 settings.json.broken（保留，不删除）并以默认配置启动？”。在本环境中无法自动点击按钮，进程由我结束 |
| D14 | 开发 venv 中调用 `run_gui`，把 `askyesno` 改为返回“是”：① 损坏的 settings.json；② 同时已有旧的 `settings.json.broken`；③ amane 模式、settings 合法、`amane_token` 格式非法 | **[事实]** ① rc=0，改名为 `.broken` 后启动；② 旧备份被新文件**覆盖**（内容 `OLDER-BACKUP` 丢失）；③ 提示“配置文件无法使用：无法读取 Amane token 文件”，但处理方式是把**合法的** settings.json 改名，token 文件保持原样（G3D-02） |
| D15 | `journal_probe.py`（与原审核 R11 相同）：一个 `started` 日志，连续两次 `verify --mark-reviewed` | **[事实]** 第一次之后 `pending_runs()` 为空，文件名不变，内容 `"state": "reviewed"` |
| D16 | 直接调用字幕重试：目标已有同名字幕 → CONFLICT；不处理就重试；删除冲突文件后再重试 | **[事实]** `retryable_companions` = 1 → 仍为 conflict → 变为 moved，`retryable_companions` = 0；`.zh.ass` 不受影响 |
| D17 | CLI：`config --amane-url http://192.168.1.5:8000` / `https://amane.example` / `http://127.0.0.1:8000`；`preview <src> --library <src>\lib` | **[事实]** 第一个在保存时被拒绝（exit 1），后两个 exit 0；源 / 库相互包含时被拒绝 |
| D18 | `PYTHONUTF8=1 python -m pytest -q -p no:cacheprovider tests/app_v1` | **[事实]** `35 passed in 21.58s` |
| D19 | `git diff --stat 8bc0137..90375cb -- src/fc2_metadata_core src/fc2_organizer` | **[事实]** 没有输出，Core / P4 零改动（支持矩阵中“rc2 元数据引擎与 8bc0137 相同”的说法） |

所有实验都在 `C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\delta\` 下进行；没有访问真实 `%APPDATA%\FFCC`，没有访问 `C:\smb` 和外部元数据站点，也没有运行 50-ID 门禁。

---

## 2. G3-01..G3-16 处置核对

| ID | 原严重度 | 判定 | 证据与说明 |
|---|---|---|---|
| G3-01 | P1 | **CLOSED** | `install.ps1:46-61`：安装目录必须不存在、为空，或含本产品的 install.json；`current` / `previous` 必须含本产品的 VERSION.json，否则拒绝并且不做任何改动。`uninstall.ps1:31-38` 只删除含本产品 VERSION.json 的目录。D6–D9 与 D5 的 4 个新步骤全部通过；原来的复现（D6）用户文件逐字节不变。残留见 G3D-01（P2）与 G3D-03（P3） |
| G3-02 | P0 | **OPEN（预期）** | `V1_GATE_RECORD.md` 中 G1 / G2 / G3 仍为“未开始”。三份审核报告都已提交且都是 FAIL（846bdc5）；G1 / G2 delta 尚无记录；OD-1、OD-6、新增的 OD-9（设计权威变更，阻断）都未签署。在 G1 / G2 通过且 Owner 签署之前保持 OPEN |
| G3-03 | P2 | **CLOSED** | `journal.py` 改为按严格的 `_RUN_NAME` 匹配，并用 `mark_reviewed()` 原子写入 `state = "reviewed"`；D15；有测试 `test_g2_03_*` |
| G3-04 | P2 | **CLOSED** | `cli.py` 的 `_safe_console()` 设置 `errors="backslashreplace"`；D12 在 cp936 下验证（随附运行时、重定向与管道）；有测试 `test_g3_04_*` |
| G3-05 | P2 | **CLOSED**（有残留） | `gui.py` `run_gui` 捕获 `SettingsError` 后弹出对话框，并提供“改名保留后以默认配置启动”；D13 证实 pythonw 启动时出现对话框，D14① 证实选“是”的路径可用。残留：G3D-02（P3） |
| G3-06 | P2 | **CLOSED**（代码核对） | `gui.py` `_start` 按阶段记录计数基线，整理阶段用不确定进度条，`_poll_progress` 只在 metadata 阶段改写状态栏，因此“正在整理……可点击停止”不再被覆盖；重试轮以本轮开始时的计数为基线；`cli.py` 的 `_with_progress` 每 2 秒打印一次。没有做界面实操（不能访问外部来源） |
| G3-07 | P2 | **CLOSED** | GUI：`_update_buttons` 把 `retryable_companions` 计入，`on_retry` 先询问是否重试字幕；CLI：`_preview_or_organize` 在结果后询问字幕重试。D16 证实重试逻辑。USER_GUIDE §2 的状态表与 `report.py` `_result_status` 的状态文本一一对应（已逐条核对四种文本）。测试缺口见 G3-12 |
| G3-08 | P2 | **CLOSED** | D1 / D2 SHA-256 相同；D4 包内 0 个 `.pyc`；`build_v1_release.py` 的自检加 `-B`，`zip_dir` 排除字节码；`install.ps1:95` 自检也加了 `-B` |
| G3-09 | P2 | **PARTIAL（仍为 P2）** | 已修：`THIRD_PARTY_NOTICES.txt` 列出组件、实际版本与许可证名称；`_test*.pyd` 等已排除（D4）。未修：① OpenSSL（Apache-2.0 第 4(a) 条要求把许可证副本交给接收者）、Expat（MIT：许可声明必须随“所有副本”）、mpdecimal 与 zstd（BSD：二进制分发要在文档中复制声明）、zlib-ng、xz 只给了 URL，没有许可证全文。② 通知中 Tcl/Tk 的位置写为 `runtime/tcl/*/license.terms`，[事实] 包中没有这个路径；全文实际在 `runtime/tcl/libtcl9.0.4.zip → tcl_library/license.terms` 与 `libtk9.0.4.zip → tk_library/license.terms` 里。③ EL-024 的理由“构建环境不联网”不能成立：这些文本只需一次性提交进仓库（例如 `packaging/licenses/`），由构建器复制即可。**判定**：是否接受“名称 + URL”属于法律 / Owner 决定；按常见许可证条款，接受之前应视为不合规 |
| G3-10 | P2 | **PARTIAL（P2）** | 已修：`runtime_check.py:14,20` 精确比较 CPython `(3,14,10)`（同时检查实现名）；矩阵中的 43 改为“两宿主合计”；正式 primary 50-ID 证据已提交（`git ls-files` 列出 `PHASE8_RC1_50ID/*.json/.md`），矩阵引用正确；Core 零改动属实（D19）。未修：矩阵 Windows 11 行引用的 `PHASE8_INSTALL_CYCLE_20261130.jsonl` 是 **rc1** 的 16 步运行（`release_b = "1.0.0rc1"`，使用的是有 G3-01 缺陷的旧安装脚本），rc2 的 20 步结果没有提交。G3 本次 D5 取得了 20/20，结论成立，但证据应当提交并更新引用 |
| G3-11 | P2 | **CLOSED** | `build_v1_release.py` 在非 `--app-only` 构建时，缺少任何 `DOC_FILES` 都会失败；`docs/review/V1_FINAL_ACCEPTANCE_REPORT.md` 现已存在 |
| G3-12 | P2 | **PARTIAL（降为 P3）** | 新增 17 项测试（`test_app_interruption.py` 16 项 + `test_app_amane_scale.py` 1 项；18 → 35）：GBK 管道、config / verify / mark-reviewed 子进程测试、GUI 损坏配置（只测了选“否”的路径）、中断 / 停止等。仍无测试：`retry_companions` / `retryable_companions`（全仓 grep 测试目录 0 处）、GUI 选“是”的恢复路径、进度显示。主要缺陷已被覆盖，剩余缺口降为 P3 |
| G3-13 | P3 | **PARTIAL** | 已修：CLI 与 GUI 共用 `check_paths`（D17）；`config` 保存时就校验 Amane 地址（D17）；默认启用 `javdb` 已在矩阵中说明。未修（EL-024 记为已知局限）：GUI 不能改来源地址、不能清除 token；`doctor` 仍不检测来源可达性，而 `USER_GUIDE.zh-CN.md:58` 仍写“检查配置、媒体库与元数据来源 / Amane 连接”——用户说明仍有夸大 |
| G3-14 | P3 | **CLOSED**（有残留） | install.json 在切换前写入（`state=installing`，`install.ps1:82-85`），切换后立即更新（`:124`）；`-NoShortcut` 时不再提示开始菜单（D9 输出）；安装提示说明只是完整性校验（`:77`）；卸载只删除指向本安装目录的快捷方式。残留：前缀比较（G3D-03） |
| G3-15 | P3 | **CLOSED** | USER_GUIDE §3 新增“token 以明文文件保存”的说明；OD-1 理由已改为“每个 Amane 会话开始时构造一次” |
| G3-16 | P3 | **OPEN（P3）** | 台账索引仍然过时：EL-001“OPEN（Design-R6 待 G0）”、EL-004“产品长路径 OPEN（Phase 7）”、EL-007“OPEN（工作包 C 设计）”都没有变；EL-019 的索引行仍为 FIXED-UNVERIFIED，而文末“状态更新”写 CLOSED，两处矛盾；EL-022..EL-024 没有加入索引表；`V1_GATE_RECORD.md` 仍写 G1 / G2 / G3“未开始”，但三份 FAIL 报告已经提交。EL-024 对 G3-16 的处置是“在 G3 delta 时一并核对”，实际没有修改 |

---

## 3. 新发现

### G3D-01（P2）卸载在遇到空的 `.staging-*` 目录时中途失败，并且无法重试

* **[事实] 代码**：`uninstall.ps1:39-43` 对每个 `.staging-*` 目录取 `(Get-ChildItem -Directory | Select-Object -First 1).FullName` 交给 `Test-OwnedVersionDir`。目录为空（或只有文件）时，这个值是 `$null` / 空字符串，`Join-Path` 抛出参数绑定异常；在 `$ErrorActionPreference = 'Stop'` 下脚本直接终止。
* **[事实] 复现**（D11）：第一次卸载 exit 1，此时 `current` 已被删除，`install.json` 与 `.staging-*` 仍在；开始菜单快捷方式（如果有）的删除步骤在第 46 行之后，不会执行；第二次及之后的卸载都在同一行失败。
* **[推断] 触发条件**：`install.ps1:86-88` 先建 `.staging-<guid>` 再 `Expand-Archive`。如果在解压出第一个目录之前进程被终止（关闭 install.cmd 窗口、断电、磁盘满），就会留下空的 staging 目录，而 install 的 `catch` 清理不会执行。之后用户就无法通过卸载脚本卸载，只能手工删除。不会删除用户文件。
* **修复建议**：路径为空时跳过（`if ($inner) { … }`）；名称符合 `.staging-<32 位十六进制>` 且为空的目录直接删除；把 `.staging-*` 的处理放到删除快捷方式与 install.json 之后，或逐步容错；验证工具增加“残留空 staging”的步骤。

### G3D-02（P3）GUI 配置恢复：处理对象不对，旧备份会被覆盖

* **[事实]**（D14③）amane 模式下 `amane_token` 格式非法时，`_refresh_mode`（`gui.py:180`）抛出 `SettingsError`，`run_gui` 提示“配置文件无法使用：无法读取 Amane token 文件”，但处理方式是把**合法的** `settings.json` 改名为 `.broken` 并以内置模式启动；有问题的 token 文件没有处理，用户的 Amane 配置需要手工恢复。
* **[事实]**（D14②）`os.replace(broken, settings.json.broken)` 会无提示覆盖已有的 `.broken` 备份，与对话框中“保留，不删除”的说法不符。
* **[推断]** `SettingsDialog.save` → `app._refresh_mode()` 中出现同样的 token 异常时，会在 Tk 回调中未被捕获，pythonw 下用户看不到错误。
* **修复建议**：区分 token 错误与配置文件错误（token 错误只提示，或把 token 文件改名）；备份名加时间戳，不覆盖已有备份；`_refresh_mode` 中容错显示“token 文件格式非法”。

### G3D-03（P3）所有权检查的剩余边界

* **[事实]** `uninstall.ps1:49` 用 `$target.StartsWith($InstallRoot, OrdinalIgnoreCase)` 判断快捷方式是否属于本安装，没有加路径分隔符：卸载 `…\FFCC` 时，会把指向 `…\FFCC2\current\runtime\pythonw.exe` 的快捷方式当作自己的而删除（代码层面事实；为了不影响真实开始菜单，本复核没有实际运行）。
* **[事实]**（D10）所有权证明是两个普通 JSON 标记。同时伪造 install.json 和 `current\VERSION.json` 时，安装会把用户的 `current` 移入 `previous`，下次升级会删除它。[推断] 这需要刻意伪造本产品的两个标记，作为已知局限可以接受；如果要加强，可以让 install.json 记录 `current` 的 label / commit / package_sha256，并在移动前核对一致。
* **修复建议**：比较时用 `$InstallRoot.TrimEnd('\') + '\'`；在说明中写明这一所有权模型。

### G3D-04（P3）部署包仍随附 Tcl 构建期文件

* **[事实]**（D4）`runtime/tcl/` 下包含 `nmake/`（`nmakehlp.c`、`rules.vc`、`targets.vc`、`tcl.nmake`、`x86_64-w64-mingw32-nmakehlp.exe`）、`*.lib`（`tcl90.lib`、`tcl9tk90.lib`、`tclstub.lib`、`tkstub.lib`、`tommath.lib`、`zdll.lib`）、`tclConfig.sh`、`tclooConfig.sh`。这些是编译扩展用的文件，运行时不需要。
* **修复建议**：在 `build_runtime` 中排除 `nmake/`、`*.lib`、`*.sh`；排除后重跑 GUI 启动自检。

### G3D-05（P3）字幕重试与“补完字幕”不写执行日志

* **[事实]** `OrganizerSession.retry_companions`（GUI `on_retry`、CLI 重试循环调用）与 `journal.finish_companions` 都直接调用 `move_companion`，不写新的执行日志。[推断] 如果在跨盘复制字幕的过程中进程被终止，下次启动不会提示核验；`.fc2tmp-*.part` 残留只能在下次核验同一个影片目录时才可能被发现。字幕文件很小，风险低。
* **修复建议**：字幕重试前写一条只含字幕计划的日志（`entries` 的 `companions`），完成后标记 finished。

---

## 4. D3 复核摘要

| 项 | rc1（原审核） | rc2（本复核） |
|---|---|---|
| 全新安装 / 启动退出 / 升级 / 配置保留 / 失败恢复 | PASS | PASS（D5） |
| 安装目录含用户文件 | **FAIL**（文件被删） | PASS（D6–D9） |
| 伪造 install.json | 未测 | PASS（D7、D8）；同时伪造 VERSION.json 时为已知局限（D10） |
| 卸载健壮性 | — | **残留空 staging 时 FAIL**（G3D-01） |
| 可复现构建 | FAIL | PASS（D1 = D2） |
| 许可证 | 部分 | 部分（G3-09） |
| `._pth` 隔离 / 完整性校验 | PASS | 未变更（install 自检加 `-B`） |

---

## 5. 一句话汇总

| ID | 判定 | 一句话 |
|---|---|---|
| G3-01 | CLOSED | 非空 / 伪造 install.json / 外来 current、previous 都被拒绝，用户文件逐字节不变；验证工具 20/20 |
| G3-02 | OPEN（P0，预期） | G1 / G2 未通过，OD-1 / OD-6 / OD-9 未签署；门禁记录未更新 |
| G3-03 | CLOSED | 标记后状态为 `reviewed`，不再列为未完成 |
| G3-04 | CLOSED | cp936 重定向 / 管道下，`♡`、`ñ`、`✓` 转义输出，exit 0 |
| G3-05 | CLOSED | pythonw 启动时出现对话框；选“是”的路径可用（残留 G3D-02） |
| G3-06 | CLOSED | 分阶段基线；整理阶段状态不再被覆盖；CLI 每 2 秒报告进度（代码核对） |
| G3-07 | CLOSED | GUI / CLI 都有字幕重试入口，实测 conflict → moved；状态表与代码一致 |
| G3-08 | CLOSED | 两次同 label 构建 SHA-256 相同，包内 0 个 .pyc |
| G3-09 | PARTIAL（P2） | 有清单、去掉了测试模块；OpenSSL / Expat / mpdecimal / zstd 等无许可证全文；Tcl/Tk 位置写错 |
| G3-10 | PARTIAL（P2） | 运行时检查、43 项措辞、primary 50-ID 已修；提交的安装循环证据仍是 rc1 的 16 步 |
| G3-11 | CLOSED | 缺少发布文档时构建失败；验收报告已存在 |
| G3-12 | PARTIAL（P3） | 新增 17 项测试（入口 / 中断 16 项 + amane 规模 1 项）；字幕重试与 GUI“是”路径仍无测试 |
| G3-13 | PARTIAL（P3） | 目录重叠与 Amane 地址已修；GUI 来源地址 / 清除 token、doctor 检测来源未修，USER_GUIDE 仍有夸大 |
| G3-14 | CLOSED | install.json 提前写入、提示已改、只删除属于本安装的快捷方式（残留 G3D-03） |
| G3-15 | CLOSED | 已说明 token 明文保存；OD-1 措辞已改正 |
| G3-16 | OPEN（P3） | 台账索引（EL-001/004/007/019、缺少 022–024）与 V1_GATE_RECORD 仍然过时 |
| G3D-01 | 新（P2） | 空的 `.staging-*` 使卸载在第 39 行失败，已删除部分程序文件且无法重跑 |
| G3D-02 | 新（P3） | token 文件错误被当作配置错误，合法 settings.json 被移走；旧 `.broken` 备份被覆盖 |
| G3D-03 | 新（P3） | 快捷方式归属为无分隔符的前缀比较；同时伪造两个标记可绕过所有权检查 |
| G3D-04 | 新（P3） | 随附 Tcl 构建期文件（nmake、*.lib、*.sh、mingw nmakehlp.exe） |
| G3D-05 | 新（P3） | 字幕重试 / 补完字幕不写执行日志 |

## 6. 附：本复核产物（临时目录，未写入仓库）

* 构建：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\delta\build1`、`build1b`、`build2`
* 安装循环：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\delta\cycle.jsonl`（20/20）
* 实验：`delta\exp\`（A、B forged、B2、C forged-version、E empty、I staging）、`delta\rt`（解压的 rc2 包）、`delta\badhome`、`delta\guiyes`、`delta\jhome`、`delta\subretry`、`delta\clihome`
* 脚本：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\scripts\`（`zipcheck2.py`、`tclzip.py`、`gui_yes.py`、`subretry.py`、`journal_probe.py`）
