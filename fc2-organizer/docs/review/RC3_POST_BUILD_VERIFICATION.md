# FFCC 1.0.0rc3 构建后核验（post-build verification）

本文件记录构建之后才能得到的结果，因此不在发布包内（避免“包内记录包自身哈希”的循环）。全部为实际执行结果；日期 2026-12-01。

## 1. 构建

| 项 | 值 |
|---|---|
| 构建提交 | `e423c96c45d7c28604f57487530a5d777dc6d6c6`（分支 `claude/v1-final`；构建时工作树干净，`dirty: false`） |
| 构建器 | `tools/build_v1_release.py --out C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc3`，随附运行时 CPython 3.14.10 |
| 发布目录 | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc3\FFCC-V1.0-Release\` |
| 部署包 | `FFCC-1.0.0rc3-win-x64.zip`，16,905,991 字节，SHA-256 `05abe7edefc799ccebf343e20b1e7dac0bf4384c3ce3704e4e9a5465c4571b1e`；包内 934 个条目，`fc2_organizer_app.__version__ = 1.0.0rc3` |
| 发布目录文件数 | 88（含 `SHA256SUMS` 自身） |
| 指纹核对 | `sha256sum -c SHA256SUMS`：**87/87 OK**，0 失败 |
| Amane 插件 | `amane-plugin/` 与 rc2 逐字节相同（rc3 未改插件）；插件包内 `SHA256SUMS` 5/5 OK |
| 构建器证据校验（EL-050） | 通过：必需证据非空且与仓库逐字节一致，包括 `RC3_EVIDENCE/`（红孪生 31/31、规模与 GUI 基准、真实来源低频探测、审核者探针、截图） |
| rc2 保留 | 构建前后对 `ffcc-release\1.0.0rc2\` 全部 52 个文件取 SHA-256，**完全相同**（`verification/RC2_FINGERPRINT_BEFORE_RC3_BUILD.sha256` / `..._AFTER_...`） |

## 2. 构建提交上的干净全量回归

在独立的干净检出（`git checkout --detach e423c96` + `git clean -xfd`）中运行；运行期间该检出未做任何改动（结束时 `git status` 为空）。

| 模式 | 结果 | 耗时 |
|---|---|---|
| `PYTHONUTF8=1` | **9275 passed / 41 skipped / 0 failed** | 586 s |
| 普通（GBK 区域设置，无编码变量） | **9275 passed / 41 skipped / 0 failed** | 600 s |

补记验收报告 5.1 留空的一项：`539db18` 普通模式 9274 passed / 41 skipped / 0 failed（与 UTF-8 模式相同）。

与 rc2 基线（`f4b1524`：9175 / 41 / 1）相比：新增 100 个通过的测试（rc3 应用层与范围门红孪生）；skipped 数不变；rc2 的 1 个历史失败（EL-021）已以 test-only 方式消除，未使用 skip / xfail。

## 3. 安装 / 升级 / 卸载（真实发布物）

`tools/verify_v1_install.py --release-a <rc2 发布目录> --release-b <rc3 发布目录>`，Windows PowerShell 5.1.26100，子进程不带 `PYTHON*` 变量，
用户数据路径含中文与西班牙文（`媒体 Películas`）。

| 运行 | 结果 | 证据 |
|---|---|---|
| 第 1 次 | 19/20：`tampered-package-rejected` 判失败——安装器**确实拒绝**（exit 1，原 rc2 安装不变），但验证工具按 UTF-8 解码代码页 936 的输出，找不到“校验失败”（EL-056） | `RC3_INSTALL_CYCLE_RUN1_HARNESS_DECODE_FAIL.jsonl` |
| 第 2 次（修正验证工具解码后，全新工作目录） | **20/20** | `RC3_INSTALL_CYCLE.jsonl` |

第 2 次的步骤：全新安装 rc2（开始菜单快捷方式）→ CLI 版本 / 配置初始化 / 中文西班牙文路径扫描 → GUI 启动与退出 → 篡改包被拒绝 →
自检后 / 切换中两种安装失败均恢复且无残留 → **升级到 rc3**（`previous 1.0.0rc2 → current 1.0.0rc3`）→ 配置与“媒体库”哈希不变 →
拒绝非本软件目录 / 保留外来文件 → 卸载（快捷方式删除）→ 配置与“媒体库”哈希不变。

安装器（`install.ps1` / `install.cmd`）与 rc2 逐字节相同；EL-056 只修改验证工具，发布包未改，不需要重新构建。

## 4. 截图与关键流程证据

* 截图：`RC3_EVIDENCE/screenshots/`（真实 `OrganizerApp` 窗口，标题 `FC2 Organizer 1.0.0rc3`；6 张 + `SCREENSHOTS.json`）。
* 关键流程：`tests/app_rc3/`（真实隐藏 Tk 窗口 + 生产代码，仅替换元数据来源）；规模基准 `RC3_SCALE_BENCH.jsonl`（5000 项 5 批 26 s）；
  GUI 基准 `RC3_GUI_BENCH.jsonl`；真实来源低频探测 `RC3_REAL_SOURCE_PROBE_20261201.json`。

## 5. 判定

构建后核验全部通过（安装循环第 1 次失败的原因已查明为验证工具问题并如实保留）。`RC3_ACCEPTANCE_REPORT.md` 第 6 节的
**READY-FOR-OWNER-VALIDATION** 成立；F25 未执行，不是正式 V1.0 Release；Owner 待决事项见 `V1_OWNER_DECISIONS.md`（OD-1..OD-13）。

本文件所在的证据提交（构建提交之后）只包含验证工具解码修正（EL-056）、证据与文档；该提交上的回归结果记录在交付报告中。
