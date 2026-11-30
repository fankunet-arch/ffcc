# G3 Phase 8 第二轮 delta 复核报告（FC2 Organizer 1.0.0rc2）

| 项 | 内容 |
|---|---|
| 审核者 | independent review agent (G3), no authorship of the code（独立审核代理；未参与本代码与修复的编写） |
| 被审提交 | `e686199df79637cc0a93a4add7687fbd80c8ec1a`（修复提交 a527ae5、e686199） |
| 上一轮 | `docs/review/G3_P8_DELTA_REVIEW.md` @ `90375cb`：PASS WITH CONDITIONS |
| 工作树 | 构建时只有一个未跟踪文件 `docs/review/G1_P6_DELTA_REVIEW.md`（并行的 G1 工作），因此本轮构建记录为 `dirty: true`。复核结束时，工作树中又出现了并行工作对 `tests/amane_batch/*`、`tools/run_p6_fatal_gate.py` 的未提交修改，以及 `G2_P7_DELTA2_REVIEW.md`。这些都不属于被审提交，也不进入部署包（部署包只包含 `src/` 下的 4 个包，`src/` 没有改动） |
| 开发者处置 | `ERROR_LEDGER.md` EL-025：只当作声明，逐项核对 |
| 日期 | 2026-11-30 |
| **结论** | **delta 范围：PASS**（上一轮的 P2 条件全部关闭，没有 P0–P2 残留，只剩 P3 说明项）；**发布判定：BLOCKED**（只因 G3-02 治理项） |

**[事实]** = 本复核亲自运行或读到代码行；**[推断]** = 基于事实的判断。

---

## 1. 本复核实际执行的命令与结果

| # | 操作 | 结果 |
|---|---|---|
| E1 | 两次 `build_v1_release.py --app-only --allow-dirty`（同 label，输出到 `delta2\build1`、`build1b`） | **[事实]** 两者 SHA-256 **相同**：`24bb3dd81580bb4dd2062e4555325f93bdaec986254210ab52a449003cce5147` |
| E2 | `--label 1.0.0rc2-g3d2` 构建到 `build2` | **[事实]** `7d0953a05101ef2c663c6de1a75841dd8298afbfb5264e5587e735de043ac43e` |
| E3 | 检查 zip 内容 | **[事实]** 932 个条目，0 个 `.pyc`；`runtime/tcl/` 只剩 7 个运行时文件（`dde1.4`、`registry1.3`、`tk9.0/pkgIndex.tcl`、`libtcl9.0.4.zip`、`libtk9.0.4.zip`），没有 `nmake/`、`*.lib`、`*Config.sh`；`licenses/` 有 10 个许可证文件；`THIRD_PARTY_NOTICES.txt` 中引用的所有 `licenses/…` 路径都在包内（0 个缺失） |
| E4 | `verify_v1_install.py --release-a build1 --release-b build2`（只运行一次；运行前后均确认开始菜单无 `FC2 Organizer.lnk`） | **[事实]** **20/20 PASS**；`uninstall` 步骤现在会先放一个空的 `.staging-000…0`，并检查它被清除 |
| E5 | G3D-01 扩展复现：正常安装后，在安装目录中放入 ① 空的 `.staging-<32hex>`；② 只含用户文件的 `.staging-<32hex>`；③ 内容不完整的 `.staging-<32hex>\FFCC-x\app`（没有 VERSION.json）；④ `.staging-mine\keep.mp4`（名称不符合规则），然后卸载 | **[事实]** exit 0；① 被删除；②③④ 原样保留，并提示“安装目录中还有不属于本软件程序文件的内容，已原样保留” |
| E6 | 用上一轮的 `gui_yes.py` 调用 `run_gui`（“是”）：损坏的 settings.json；已有旧的 `.broken` 备份；amane 模式 + token 文件格式非法 | **[事实]** ① 改名为 `settings.json.broken-20261130-215224`；② 旧的 `settings.json.broken`（内容 `OLDER-BACKUP`）保留，新备份使用另一个带时间戳的名字；③ 不弹出对话框，`settings.json` 与 `amane_token` 都没有被改动，GUI 正常启动 |
| E7 | `PYTHONUTF8=1 python -m pytest -q -p no:cacheprovider tests/app_v1` | **[事实]** `39 passed in 21.80s` |
| E8 | `git diff --stat a527ae5..e686199 -- src packaging tools` | **[事实]** 没有输出：e686199 只增加了证据与文档 |

所有实验都在 `C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\delta2\` 下进行；没有访问真实 `%APPDATA%\FFCC`、`C:\smb` 和元数据站点。

---

## 2. 上一轮仍未关闭项的核对

| ID | 上一轮 | 本轮判定 | 证据与说明 |
|---|---|---|---|
| G3-02 | OPEN（P0） | **OPEN（P0，治理，预期）** | `V1_GATE_RECORD.md` 已如实更新：G1 delta 进行中，G2 delta FAIL（新 P1 G2D-01）后又修复、待第二轮复核，G3 为本轮；`V1_OWNER_DECISIONS.md` 中 OD-1、OD-6、OD-9 都未签署。在 G1 / G2 通过并且 Owner 签署之前，rc2 不能标记为正式 V1.0 |
| G3-09 | PARTIAL（P2） | **CLOSED** | **[事实]** 包内 `licenses/` 包含：OpenSSL 的 Apache-2.0 全文（11358 字符）、Expat `COPYING`、libffi、bzip2、xz 0BSD、zlib-ng、zstd BSD；CPython 3.14 `Doc/license.rst`（60035 字符），其中有 libmpdec、OpenSSL、expat、libffi、zlib、mimalloc、asyncio、SipHash、strtod、Zstandard bindings 等章节；`Tcl-license.terms` 与 `Tk-license.terms` 在构建时从随附的 `libtcl*/libtk*` zip 中取出（`build_v1_release.py` 找不到时会构建失败）。7 个 vendor 包的 dist-info 许可证文件仍在。**合规判断**：随附的每个组件中，凡是许可证要求“随二进制分发附上许可 / 声明文本”的（Apache-2.0、MIT、BSD-2/3、zlib、bzip2、Tcl/Tk、PSF），现在都有全文；SQLite、libtommath、xz 0BSD 不要求附文本。[推断] 就常见开源许可证的条款而言，**已足够**。剩余的 P3 说明见 G3D2-02。说明：我不能联网核对这些文本与上游是否逐字一致，只抽查了开头的版权行与条款结构，都正确 |
| G3-10 | PARTIAL（P2） | **CLOSED** | **[事实]** `PHASE8_INSTALL_CYCLE_RC2_20261130.jsonl` 第一行绑定 `code_head = a527ae5…`、`dirty = false` 与两个包的 SHA-256，汇总为 20/20，没有 `"ok": false`；矩阵 Windows 11 行引用这个文件，并说明 rc1 的 16 步证据保留为历史。a527ae5 → e686199 之间 src / packaging / tools 零差异（E8）；本复核在 e686199 上独立复现 20/20（E4）。[推断] e686199 构建出的 zip 与证据中的 zip 只在 `VERSION.json` 的 commit 字段上不同 |
| G3-12 | PARTIAL（P3） | **PARTIAL（P3）** | 测试从 35 项增加到 39 项；验证工具覆盖了空 staging 目录的情况。仍然没有测试的：`retry_companions` / `retryable_companions`（测试目录 grep 为 0）、GUI 配置恢复选“是”的路径与 token 文件损坏的情况（E6 是我手工验证的） |
| G3-13 | PARTIAL（P3） | **CLOSED（作为已知局限）** | `USER_GUIDE.zh-CN.md:58-59` 已改为“内置模式只列出已启用的来源，不测试来源网站是否可达”，不再夸大。“GUI 不能改来源地址 / 不能清除 token”记录在 `V1_FINAL_ACCEPTANCE_REPORT.md:66`，USER_GUIDE §3 给出了清除 token 的 CLI 命令；设置表只声称可以启用 / 停用来源，与实际一致 |
| G3-16 | OPEN（P3） | **CLOSED** | 台账索引已更新：EL-001 / 004 / 006 / 007 / 011 / 019 的状态与正文、审核结果一致；EL-022..EL-025 已加入索引；EL-019 的索引行与状态更新都是 CLOSED；`V1_GATE_RECORD.md` 已写入三道门的真实进展。EL-001 等条目的正文保留了历史文字，这符合台账“只追加、不删除”的规则 |
| G3D-01 | 新（P2） | **CLOSED** | `uninstall.ps1:39-47` 只处理名称精确为 `.staging-<32 位十六进制>` 的目录：空目录或只含本产品程序目录的才删除，其他保留并计入提示。E5 四种情况都符合预期；E4 验证工具步骤通过。残留说明见 G3D2-03 |
| G3D-02 | 新（P3） | **CLOSED** | `gui.py:180-185`：token 错误只影响模式标签的显示；`run_gui` 先确认确实是 settings.json 本身损坏才提出改名，备份名带时间戳，不覆盖旧备份。E6 三种情况都符合预期 |
| G3D-03 | 新（P3） | **CLOSED / ACCEPTED-LIMITATION** | `uninstall.ps1:52-53` 改为带分隔符的前缀（`TrimEnd('\') + '\'`），`…\FFCC` 不再匹配 `…\FFCC2`（代码核对；为了不影响真实开始菜单，没有实际运行）。“同时伪造 install.json 与 VERSION.json 可以骗过所有权检查”已在 EL-025 记录为 ACCEPTED-LIMITATION；需要刻意伪造本产品的两个标记，我同意接受 |
| G3D-04 | 新（P3） | **CLOSED** | `build_v1_release.py` 排除 `nmake/`、`*.lib`、`*Config.sh`；E3 中这些文件已不在包内；E4 的 `gui-start-exit` 与安装自检（导入 tkinter 并创建 GUI）都通过 |
| G3D-05 | 新（P3） | **ACCEPTED-LIMITATION** | EL-025 记录为局限（字幕文件小；传输原语本身不覆盖目标，校验通过后才删除源）。我同意把它作为局限接受。它目前只记录在台账中，还没有写进验收报告的已知局限列表（见 G3D2-01） |

---

## 3. 新发现（只有 P3）

### G3D2-01（P3）验收报告的已知局限列表过时

* **[事实]** `docs/review/V1_FINAL_ACCEPTANCE_REPORT.md:66` 仍写“G3-09（部分第三方许可证只给出地址）”，而许可证全文现在已经随包提供；同一列表没有写入 G3D-05（字幕重试不写执行日志）和 G3D-03（伪造两个所有权标记）这两个已接受的局限。这份报告会被复制进正式发布包（`DOC_FILES`）。
* **建议**：更新已知局限列表。

### G3D2-02（P3）第三方组件清单的小缺口

* **[事实]** 包中随附 `runtime/DLLs/libtommath.dll`（Tcl 9 的依赖），但 `THIRD_PARTY_NOTICES.txt` 没有列出它。libtommath 是公有领域 / Unlicense，没有附文本的义务，所以只是清单不完整。
* **[事实]** SQLite 一行把位置写为 `licenses/CPython-3.14-license.rst`，但该文件中没有 SQLite 的条目。SQLite 是公有领域，不需要文本；建议把位置改为“公有领域，无需许可证文本”。
* **[事实]** 部署包中没有 FC2 Organizer 自身的许可证或版权声明。这属于 Owner 的商业决定，不是第三方合规问题。

### G3D2-03（P3）中途中断的解压目录会被卸载保留

* **[事实]**（E5③）只解压了一部分、还没有 VERSION.json 的 `.staging-<hex>` 目录会被卸载保留，提示只说“安装目录中还有不属于本软件程序文件的内容”，没有列出具体是哪个目录。这是保守的做法（不会误删用户文件），但会留下可能有几十 MB 的残留，用户需要手工删除。
* **建议**：在提示中逐项列出被保留的路径（脚本中的 `$kept` 已经收集了它们，只是没有打印）。

---

## 4. 一句话汇总

| ID | 判定 | 一句话 |
|---|---|---|
| G3-02 | OPEN（P0，治理） | G1 / G2 delta 未通过，OD-1 / OD-6 / OD-9 未签署；门禁记录已如实更新 |
| G3-09 | CLOSED | 需要附文本的各项许可证全文都已随包提供，Tcl/Tk 文本在构建时取出；按常见条款判断已足够 |
| G3-10 | CLOSED | rc2 安装循环 20/20 证据绑定 a527ae5 与包哈希；e686199 上独立复现 20/20 |
| G3-12 | PARTIAL（P3） | 39 项测试；字幕重试与 GUI 恢复路径仍没有自动测试 |
| G3-13 | CLOSED（已知局限） | doctor 的说明已改正；GUI 不能改来源地址 / 清除 token 已记录为局限 |
| G3-16 | CLOSED | 台账索引与门禁记录已更新 |
| G3D-01 | CLOSED | 空的 / 本软件的 staging 目录被清除，其他保留；验证工具已覆盖 |
| G3D-02 | CLOSED | token 错误不再移动 settings.json；备份带时间戳，不覆盖旧备份 |
| G3D-03 | CLOSED / ACCEPTED-LIMITATION | 前缀比较带分隔符；伪造两个标记的情况作为局限接受 |
| G3D-04 | CLOSED | 包内已没有 Tcl 构建期文件 |
| G3D-05 | ACCEPTED-LIMITATION | 字幕重试不写执行日志，作为局限接受 |
| G3D2-01 | 新（P3） | 验收报告的已知局限列表过时（G3-09），并缺少 G3D-03 / G3D-05 |
| G3D2-02 | 新（P3） | 第三方清单漏列 libtommath；SQLite 的位置指向不含它的文件；没有产品自身的许可证 |
| G3D2-03 | 新（P3） | 中途中断的 staging 目录被保留，提示中没有列出具体路径 |

## 5. 附：本复核产物（临时目录，未写入仓库）

* 构建：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\delta2\build1`、`build1b`、`build2`
* 安装循环：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\delta2\cycle.jsonl`（20/20）
* 实验：`delta2\exp\I staging`、`delta2\guiyes`
* 脚本：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\g3\scripts\zipcheck3.py`、`gui_yes.py`
