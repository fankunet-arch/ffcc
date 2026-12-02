# RC11 状态与交接（FFCC 1.0.0rc11）

状态：**READY-FOR-OWNER-VALIDATION**（候选版本；不是正式 V1.0 Release；F25 仍待进行）。依据：《FFCC 1.0.0rc10 彻底审核报告》，Owner 指示“建议修改并出RC11”。

## 坐标

| 项 | 值 |
|---|---|
| 分支 | `claude/v1-final`（已推送；没有 force、没有合并） |
| 构建提交（代码） | `43f1223` |
| 之后的文档 / 证据提交 | 只含证据、回归日志、一个新增测试，无产品代码改动（见 git log） |
| 安装包 | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc11\FFCC-V1.0-Release\FFCC-1.0.0rc11-win-x64.zip` |
| 安装包 SHA-256 | `b7b3c3cc8d16d5e2aa9ccdd687bc68bd12068d88b7e8aada11fb77243a042840` |
| 交接文档包 | `…\ffcc-release\1.0.0rc11\handoff\FFCC-1.0.0rc11-docs.zip` |

## 验证

* 全量回归 @`43f1223`：UTF-8 模式 9905 passed / 40 skipped / 0 failed；默认（非 UTF-8）模式 9903 passed，3 个范围门禁失败——只是因为回归运行期间证据文件和一个新测试还没提交（rc9 / rc10 同样出现）；提交后范围门禁（`tests/amane_batch` + `tests/amane_compat`）重跑 698 passed。日志见本目录 `RC11_REGRESSION_*`。
* 发布门禁 G1–G8 全部 PASS（`RC11_RELEASE_GATE_RESULT.json`）。
* 实机：安装版 + 真实图形界面 + 真实联网，7 组真实形态 18 项检查全部通过（`RC11_LIVE_PRODUCTION_TEST_REPORT.md`）。

## 做了什么 / 没做什么

做了：A1 同片不同版本（缩略图画面指纹）、A2 `-cdN` 回归、A3 广告 / 样片、`_FFCC` 归档目录 + “去向”列 + `ffcc undo-archive`、B3 日文标题、B6 / B7 / C4 / C5。
**没做（已在 CHANGELOG 如实写明）**：图片合并与库内图片去重（B1 / B4 / C3）、元数据缓存、失败 / 未识别 / 未下完的自动归档；没有缩略图时不拦下而是提醒（与报告建议不同）。

## 需要 Owner 在真实库上确认

1. 阈值（≥15% 同片 / 8–15% 疑似 / <8% 分段，≥100 个有信息的格）只用合成数据和审核报告的实测校准过；请用真实的“同片两个版本”和“真分段”各试几组，看预览的“去向”列是否符合预期。
2. `_FFCC` 的布局和“已处理残留”的判定范围（只认旧 nfo / txt / html 等，目录里有别的东西就不动）是否符合习惯。
3. 没有缩略图的同号多文件目前仍按编号整理（预览里有提醒）；是否改成一律拦下待确认。
4. rc10 的 `.trickplay` 跟随影片的行为仍待 Owner 在真实库上验证。

## 复现命令（开发环境）

```
python tools/build_v1_release.py --out <dir>            # 注意：--out 是上一级目录，工具自己建 FFCC-V1.0-Release
python tools/rc4_release_gate.py --release <FFCC-V1.0-Release> --work <scratch> --history <旧发布目录> ...
```
实机脚本：`ffcc-live-test-rc11-20261202\scripts`（`build_rc11_batch.py`、`run_install.py`、`run_gui_phase.ps1 -Phase main -Run rc11`、`rc11_checks.py rc11`；副本在本目录 `RC11_LIVE_*.py`）。
