# FFCC 1.0.0rc4 实际安装验证报告（发布门禁）

* 合同：FFCC-RC4-LIVE-FIX-20261201 §3 / §4 / §8 / §11（构建后必须用实际 rc4 发布包验证；构建前测试不能替代）。
* 发布物：`C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc4\FFCC-V1.0-Release\`；部署包 `FFCC-1.0.0rc4-win-x64.zip`
  SHA-256 `3fef4e933ff7fea73d86666924966cdc13f52957662fe318e63f553ec7f3a9bf`；构建提交 `1ef658739353df30492400b753605ca18c649b11`（dirty = false）。
* 工具：`tools/rc4_release_gate.py`（同一提交）；执行时间 2026-12-01 11:45:14，用时 32.1 秒；原始结果
  `ffcc-release\1.0.0rc4\verification\gate\gate_result.json`（副本：`docs/acceptance/evidence/RC4_EVIDENCE/RC4_RELEASE_GATE_RESULT.json`）。
* 结论：**G1–G8 全部 PASS**。

## 1. 构建期自检（出包前，随附运行时，未压缩构建目录）

`BUILD_INFO.json` → `build_selfcheck`：runtime / dependencies / imports / local_http 全部 PASS。只作为出包条件，不替代下列构建后门禁。

## 2. 构建后发布门禁

| 门 | 内容 | 结果 | 关键事实 |
|---|---|---|---|
| G1 | 发布目录 = SHA256SUMS（EL-069） | PASS | 94 项全部一致；清单外文件 0；缺失 0 |
| G2 | 历史发布目录未被改动 | PASS | rc2 50/50、rc3 87/87 一致（rc3 目录中原有的 `docs.zip` 仍为清单外文件，未改动，见 EL-069） |
| G3 | 从发布包安装（`install.ps1`，清除 PSModulePath / PYTHON*，独立 FFCC_HOME，无快捷方式） | PASS | 退出码 0，12.3 秒；`VERSION.json` = 1.0.0rc4 / 1ef6587 / dirty false；依赖：anyio 4.15.1、certifi 2026.11.20、h11 0.16.0、httpcore 1.0.9、httpx 0.27.2、idna 3.20、pillow 12.3.0、sniffio 1.3.1、typing_extensions 4.16.0。安装过程本身执行了完整自检（rc4 新增） |
| G4 | 运行时与开发环境隔离 | PASS | 普通启动与“`PYTHONPATH` 指向开发 venv site-packages”两种情况下，`sys.path` 全部位于安装目录；`PIL` / `httpx` / `typing_extensions` / 应用均从安装目录加载 |
| G5 | 安装版 `ffcc-cli.cmd selfcheck --network` | PASS | runtime PASS；dependencies PASS（9 个分发包、294 个文件哈希一致）；imports PASS（221 个模块，可选依赖缺失 9 个，均为声明的 extra）；local_http PASS（真实套接字 + 生产传输 + PNG / WebP → JPEG）；network PASS（真实联网，可用来源 fc2db_net） |
| G6 | 安装版命令行真实业务：合成文件 → 真实联网 → 整理 → 核对产物 | PASS | `organize --yes` 退出码 0：FC2-1097500 与 FC2-5012681 的影片按字节原样入库、源已移出、NFO 含番号与标题；FC2-5012681 的 `thumb.jpg` 解码为 JPEG 600×600；FC2-1097500 的图片“来源未提供”（只有 av123 收录）。真实封面只记录哈希后删除 |
| G7 | 反向对照（EL-057 红孪生）：安装副本删去 `typing_extensions.py` | PASS | 自检退出码 1；dependencies、imports、local_http 三项 FAIL——rc2 / rc3 的缺陷会被本门禁拦下 |
| G8 | 判定分离：来源地址指向不存在的主机 | PASS | network 判为“无法连接任何来源网站（本机网络 / 防火墙 / 来源不可达）”，同时 local_http PASS——外部问题不会被报告成程序缺陷，反之亦然 |

## 3. 真实启动器与独立安装（联网生产复测用）

* 复测目录独立安装（`ffcc-live-test-rc4-20261201\work\install`）：退出码 0；`install.json` 记录 1.0.0rc4 / 1ef6587 / 包 SHA-256 一致；发布目录前后 SHA256SUMS 一致。
* 真实启动器 `FFCC.cmd`：1.58 秒出现窗口 “FC2 Organizer 1.0.0rc4”，由产品自带计时器 10.7 秒关闭（`evidence\gui_launcher\`）。
  **启动成功本身不作为可用依据**；可用性以 G5 / G6 与联网生产复测为准。

## 4. 历史发布物

rc2、rc3 发布目录只读核对（G2），未改动、未覆盖。rc4 写入新目录 `ffcc-release\1.0.0rc4\`；门禁工作目录 `1.0.0rc4\verification\gate\`（不在发布目录内）。

## 5. 今后每次正式构建的固定程序

`build_v1_release.py`（出包前随附运行时自检）→ `rc4_release_gate.py --history <历史发布目录>…`（G1–G8 全部 PASS）→
真实联网生产复测（固定样本）→ `rc4_finalize_release.py`（只接受同一部署包哈希、全部 PASS 的门禁结果）。任何一步失败不得交付。
