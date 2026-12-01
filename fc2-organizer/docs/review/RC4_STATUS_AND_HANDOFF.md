# FFCC 1.0.0rc4 状态与交接（FFCC-RC4-LIVE-FIX-20261201）

## 1. 状态

| 项 | 值 |
|---|---|
| 版本 | **1.0.0rc4**（候选版本；不是正式 V1.0 Release） |
| 状态 | **READY-FOR-OWNER-VALIDATION**（合同 §12 的恢复条件已满足：实际安装版能正常联网、获取元数据、处理图片并完成文件整理） |
| rc3 | 现场试用批准已按合同 §2 撤销；rc2 / rc3 安装版不能联网（EL-057），不得用于试用 |
| F25（Owner 生产验收） | **PENDING**（本轮未进行，也不替代） |
| 开发冻结 | 合同只局部解除冻结；本轮整改完成后恢复冻结，新的改动需 Owner 授权 |
| 正式 V1.0 / 合并 main | 未进行（未授权） |

## 2. 坐标

| 项 | 值 |
|---|---|
| 分支 | `claude/v1-final`（origin 已推送；联网测试分支 `claude/rc3-live-test-20261201` 已推送并快进整合） |
| 整改提交 | `b05d227`（rc4 整改）、`1ef6587`（独立审核修复）——**构建提交 = 1ef658739353df30492400b753605ca18c649b11** |
| 最终提交 | 本文件所在的文档提交（含构建后报告、台账、经验总结；不改代码），见交付说明 |
| 发布目录 | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc4\FFCC-V1.0-Release\` |
| 部署包 | `FFCC-1.0.0rc4-win-x64.zip`，SHA-256 `3fef4e933ff7fea73d86666924966cdc13f52957662fe318e63f553ec7f3a9bf` |
| SHA256SUMS | 覆盖发布目录全部正式文件（构建时 94 项；收尾加入 `post-build/` 报告后重写，原有条目哈希不变） |
| 门禁工作目录 | `ffcc-release\1.0.0rc4\verification\gate\`（不在发布目录内） |
| 交接目录 | `ffcc-release\1.0.0rc4\handoff\`（文档压缩包等非正式发布物，EL-069） |
| 联网复测 | `C:\Claude\Projects\UserProjects\ffcc-live-test-rc4-20261201\`（scripts / evidence；evidence\SHA256SUMS.txt） |

## 3. 交付清单（合同 §12）

| 交付物 | 位置（发布目录内） |
|---|---|
| 完整安装包 | `FFCC-1.0.0rc4-win-x64.zip`、`install.*`、`uninstall.*`、`amane-plugin/`、`config-template/` |
| SHA256SUMS | `SHA256SUMS` |
| 实际安装验证报告 | `post-build/RC4_INSTALL_VERIFICATION_REPORT.md`（+ `post-build/RC4_RELEASE_GATE_RESULT.json`） |
| 实际联网生产测试报告 | `post-build/RC4_LIVE_PRODUCTION_TEST_REPORT.md` |
| 来源使用裁决记录 | `docs/RC4_SOURCE_DECISION_RECORD.md` |
| 独立审核报告 | `review/RC4_INDEPENDENT_REVIEW.md`、`review/RC4_INDEPENDENT_REVIEW_FINDINGS_CLOSURE.md` |
| ERROR_LEDGER / LESSONS_LEARNED / CHANGELOG | 最终版在 `post-build/`（`docs/` 中为构建时版本，未包含构建后结果） |
| 状态与交接 | `post-build/RC4_STATUS_AND_HANDOFF.md`（本文件） |

## 4. 结果摘要

* 全量回归（1ef6587）：UTF-8 与普通模式各 9368 通过 / 41 跳过 / 0 失败。
* 构建后发布门禁 G1–G8：全部 PASS（含反向对照与判定分离）。
* 联网生产复测：元数据 19/20 = 95%，错配 0；有效样本 SUCCESS 19 / PARTIAL 0；rc3 的 12 项图片部分成功全部 SUCCESS；
  WebP 12 + PNG 2 转换、JPEG 4 原样，失败 0；补充命名 7/7；批量重刮失败 0；用户文件 / 源文件 0 丢失。
* 独立审核：PASS WITH FINDINGS（0 P0 / P1），10 项发现全部修复（未再次独立复核）。

## 5. 给 Owner 的待办

1. F25 生产试用（`docs/user/F25_PRODUCTION_TRIAL_CHECKLIST.zh-CN.md`）——请使用 rc4，不要使用 rc2 / rc3。
2. 已保存过设置的旧安装升级后 javdb 仍为启用（不静默改写）；如需按新裁决停用，请在「设置」中关闭。
3. 仍为 Owner 知悉 / 后续事项：EL-061（重刮“完整”定义）、EL-062、EL-063、EL-064（重刮在用户自有目录新建文件）、EL-067（单一上游）。
