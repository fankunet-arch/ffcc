# FFCC 1.0.0rc5 实际安装验证与联网生产测试报告

* 起因：Owner 用 rc4 整理真实下载目录，10 个文件 0 个成功（EL-074..077）。rc5 按 Owner 裁决 A 与“必须让刮削器可以执行任务”的指示整改。
* 发布物：`ffcc-release\1.0.0rc5\FFCC-V1.0-Release\FFCC-1.0.0rc5-win-x64.zip`，SHA-256 `b483afc92a56de159ca78c8ad0ff694fa8b4bd4d2c4a3320649b4588bf3b6bd9`，
  构建提交 `cf9035051f3364a6b052dc46866c98c3e8f897d2`（dirty = false）。
* 全部结果均来自**构建后**、从实际发布包安装、由安装目录随附运行时执行（清除 `PYTHON*`，独立 `FFCC_HOME`）的运行。
  原始证据：门禁 `ffcc-release\1.0.0rc5\verification\gate\`；联网复测 `ffcc-live-test-rc5-20261201\evidence\`（SHA256SUMS.txt 123 项）；
  副本：`docs/acceptance/evidence/RC5_EVIDENCE/`。脚本复用 rc3 / rc4（差异见 `00_script_changes_from_rc4.json`）。
* 真实来源封面只用于本次验证：从不打开或显示，记录格式 / 大小 / SHA-256 后全部删除（复测 25 个、门禁 2 个）。
* **结论：PASS。**

## 1. 全量回归（构建提交 cf90350）

UTF-8 模式 9410 通过 / 41 跳过 / 0 失败；普通模式（GBK）9410 通过 / 41 跳过 / 0 失败。

## 2. 发布门禁 G1–G8（全部 PASS，40.8 秒）

| 门 | 结果要点 |
|---|---|
| G1 | 发布目录 = SHA256SUMS，无清单外文件 |
| G2 | rc2 50/50、rc3 87/87、rc4 101/101 一致（未改动） |
| G3 | 安装退出码 0；版本 1.0.0rc5 / cf90350 |
| G4 | 普通启动与 `PYTHONPATH` 指向开发环境时，依赖均从安装目录加载 |
| G5 | 自检全部 PASS：9 个分发包 / 294 个文件哈希一致；221 个模块导入；本机 HTTP + PNG / WebP 转换；真实联网（fc2db_net、ppvdatabank、av123、javarchive 均可连接） |
| G6 | 命令行真实整理：单文件作品 2 部 + **三段作品 FC2-4918854 → `-cd1/-cd2/-cd3`**（字节原样、无残留 `<番号>.mp4`）；图片为可解码 JPEG |
| G7 | 删去 typing_extensions 的安装副本被自检拒绝（dependencies / imports / local_http FAIL） |
| G8 | 来源地址不可达 → 判为外部问题，本机 HTTP 仍 PASS |

## 3. 联网生产复测（GUI，真实按钮，默认来源）

| 项 | rc4（参考） | **rc5** |
|---|---|---|
| 真实启动器 | 1.6 秒出窗 | 1.6 秒出窗 “FC2 Organizer 1.0.0rc5” |
| 30 个常见文件名样本识别 | 30/30 | 30/30 |
| 20 个有效样本元数据 | 19/20 = 95% | **20/20 = 100%**（FC2-4493606 首次取得：JavArchive 兜底；标题与独立参考为同一作品） |
| 有效样本完整整理 | SUCCESS 19 / PARTIAL 0 / 失败 1 | **SUCCESS 20 / PARTIAL 0 / 失败 0** |
| 错配作品 | 0 | 0（18 条与 rc3 诊断标题逐字相同；FC2-1097500 为 av123 英译、FC2-4493606 为 JavArchive 日文原文，均核对为同一作品） |
| 图片 | WebP 12 + PNG 2 转换、JPEG 4 | WebP 14 + PNG 2 转换、JPEG 4，失败 0；写入的 25 个图片文件按文件头全部为 JPEG |
| 分段 CD1 / CD2（FC2-1528279） | 同号阻塞 | **整理为 `-cd1/-cd2`，SUCCESS** |
| 重复文件（FC2-1261799 与其 “(1)” 副本） | 阻塞 | 阻塞（原因写明，不把括号编号当分段） |
| 字幕 | 8/8 跟随；`readme.srt` 留原处 | 同左 |
| 源文件 / 用户文件 | 0 丢失；用户文件不变 | 同左 |
| GUI / CSV / JSON 一致 | 30 = 30 = 30 | 29 = 29 = 29（分段组合并为一行） |
| 批量重刮 | 补缺失失败 0；重新获取成功 20 | 补缺失：部分成功 2 / 未开始 20 / **失败 0**；重新获取成功 22 |
| 补充命名样本（7） | 7/7（单段阻塞，两段同号阻塞） | **7/7**（单段阻塞；完整的 `-1/-2` 整理为 `-cd1/-cd2`；目录名番号不识别） |

## 4. Owner 真实批次复测（同名合成文件，10 个）

| 作品 | rc4（Owner 实测） | rc5（安装版） |
|---|---|---|
| FC2-4916111（-1/-2） | 阻塞 | **SUCCESS**，`-cd1/-cd2` |
| FC2-4917715（cd1/cd2） | 阻塞 | **SUCCESS**，`-cd1/-cd2` |
| FC2-4918854（-1/-2/-3） | 阻塞 | **SUCCESS**，`-cd1/-cd2/-cd3` |
| FC2-4824605 | 未取得元数据 | **SUCCESS** |
| FC2-4825061（两个都没有分段后缀的文件） | 阻塞 | 阻塞，原因写明处理方法（若是两段请改名为 `-1/-2`；若是重复只留一个） |

10 个文件中 8 个整理成功、0 丢失；剩下 2 个需要 Owner 判断是两段还是重复。

**关于 Owner 的网络**：A 机网络上 fc2db.net 正常返回作品页；Owner 网络上 fc2db.net 返回 Cloudflare 验证页。rc5 中验证页判为“访问受限”
（不绕过），由 ppvdatabank / javdb / av123 / javarchive 补上。用 rc5 代码、关闭 fc2db_net 模拟 Owner 网络时，同一批次同样 4/5 可整理
（FC2-4824605 标题来自 JavArchive）。Owner 网络上的实际结果以 Owner 运行 rc5 为准。

## 5. 独立审核

`RC5_INDEPENDENT_REVIEW.md`：FAIL（1 P1、3 P2、4 P3）；全部修复并有回归测试（`RC5_INDEPENDENT_REVIEW_FINDINGS_CLOSURE.md`），未再次独立复核。
