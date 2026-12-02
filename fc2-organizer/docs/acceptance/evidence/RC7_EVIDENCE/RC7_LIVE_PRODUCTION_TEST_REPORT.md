# FFCC 1.0.0rc7 实际安装验证与联网生产测试报告

* 起因：Owner 用 rc6 整理真实文件，提出四点：`FC2PPV 4565638.mp4`（番号前缀与数字之间是空格）“未识别”；`FC2-PPV-2385025A.mp4` / `…2389900A.mp4`（数字后紧跟字母）未识别；
  表格没有可用的滚动条；影片旁边的图片被忽略，希望也能改名后归到作品目录（EL-082..085）。
* 发布物：`ffcc-release\1.0.0rc7\FFCC-V1.0-Release\FFCC-1.0.0rc7-win-x64.zip`，SHA-256 `a5adc0aa67fdb16b87e28f428569579f7c9af3c3ad6dfdb40b3d710c66749fa2`，
  构建提交 `7cd2e763d757945240bfacefcefac56b7fda828f`（dirty = false）。
* 全部结果均来自**构建后**、从实际发布包安装、由安装目录随附运行时执行（清除 `PYTHON*`，独立 `FFCC_HOME`）的运行。
  原始证据：门禁 `ffcc-live-test-rc7-20261202\work\gate2\`；联网复测 `ffcc-live-test-rc7-20261202\evidence\`；副本：`docs/acceptance/evidence/RC7_EVIDENCE/`。
* 真实来源封面只用于本次验证：从不打开或显示，记录格式 / 大小 / SHA-256 后全部删除（20 个，19 JPEG + 1 个合成 PNG；门禁的图片由门禁自己核对后删除）。
* **结论：PASS（自动化与安装版实测范围内）；滚动条的视觉效果需要 Owner 在自己的显示缩放下确认（见 §6）。**

## 1. 全量回归（树 700c109；之后只改构建工具的文件清单，不改代码）

UTF-8 模式 9739 通过 / 41 跳过 / 0 失败；普通模式（GBK）9739 通过 / 41 跳过 / 0 失败。

## 2. 发布门禁 G1–G8（全部 PASS，42 秒）

G1 发布目录 = SHA256SUMS；G2 历史发布目录未改动；G3 安装退出码 0，版本 1.0.0rc7 / 7cd2e76；G4 运行时与开发环境隔离；G5 自检全部 PASS；
**G6 命令行真实整理（真实联网取元数据）新增样本全部通过**：`FC2PPV 1713543.mp4`（空格）、`FC2-PPV-2086710A.mp4`（字母）、
作品专用目录里的 `FC2PPV 2733270.mp4` + `cover.jpg` → 影片字节原样、目录名 `FC2-2733270 <真实标题>`、`cover.jpg` 移动并改名为 `<名>-poster.jpg`（字节不变，源已不在原处）；G7、G8 同 rc6。

## 3. 联网生产复测（GUI，真实按钮，默认来源）：Owner 第二批真实文件名（8 个影片 + 6 张旁边的图片）

| 文件 | rc6 | **rc7（安装版）** |
|---|---|---|
| `FC2PPV 4565638.mp4`（空格；同目录 `cover.jpg`、`2.jpg`） | 未识别 | **SUCCESS**；`<名>-poster.jpg`、`<名>-image1.jpg` |
| `FC2PPV-4566647.mp4`（连字符；同目录 `FC2PPV-4566647.jpg`） | SUCCESS，图片留在原处 | SUCCESS；图片 → `<名>-image1.jpg` |
| `FC2-PPV-2385025A.mp4`、`FC2-PPV-2389900A.mp4`（字母） | 未识别 | **SUCCESS**（单个 A 文件按普通单文件整理） |
| `FC2PPV 1713543.mp4`（空格） | 未识别 | SUCCESS |
| `FC2-PPV-2086710A.mp4` + `…B.mp4`（内容不同） | 未识别 | **SUCCESS：`<名>-1.mp4` / `<名>-2.mp4`**，字节原样 |
| `e/FC2-PPV-2733270 work/FC2PPV 2733270.mp4`（`cover.jpg`、`backdrop.png`、`shot1.jpg`） | 未识别 | SUCCESS；`-poster.jpg`、`-fanart.png`、`-image1.jpg` |

8 个影片全部整理、**源目录整理后为空（0 丢失）**；每张旁边的图片都移动到作品目录（字节与原图一致），没有图片被覆盖或留在原处（`65_rc7_batch_check.json`，`all_ok = true`）。
补充命名样本批（多分段 / 单段阻塞 / 未识别，7 个）与 rc6 结果一致（`61_fmt_check.json`，`all_ok = true`）。

## 4. 独立评审

`RC7_INDEPENDENT_REVIEW.md`：PASS WITH FINDINGS（0 P0；R7-01 门禁红 P2、R7-02 性能 P2 已修复；R7-03 归属漂移 P2 记为已知限制；P3 中 R7-04/05/06/07 修复，R7-08 记为已知限制），
整改见 `RC7_INDEPENDENT_REVIEW_FINDINGS_CLOSURE.md`，回归用例固定；整改后未再次独立复核。

## 5. 改动范围

识别折叠 `fc2_recognition_text` 在 CLOSED 包的 `orchestration/recognition.py`（授权的第 5 个文件，纯字符串扫描；Phase 1 识别语法与 Amane 固定的 `fc2_metadata_core` 零改动，范围门禁与红孪生保护）。
旧能力（rc6 的 `-1/-2`、带标题名、poster 复制、多分段）由全量回归与门禁、补充批次再次确认。

## 6. 已知限制（如实）

* 滚动条：无头测试只能确认布局（纵向 + 横向滚动条用 grid 放在表格的容器里，不会被挤出窗口）；Owner 的 DPI 缩放下实际观感请 Owner 确认。
* 旁边的图片：目录里全部视频都是同一个番号、且不是源目录本身时，没有番号的图片才会移动；散放在源目录根部或多部作品共享目录里的图片不移动。同一目录的多部作品分多轮整理时，
  没有番号的图片可能被最后剩下的那部作品拿走（图片名里写上番号则按番号归属）。图片的角色名称（poster / fanart / thumb）靠文件名关键词判断，其余为 `-imageN`。
* 无 PPV 的空格形式只接受 6 / 7 位数字；`FC2-PPV-1234567 FC2 7654321.mp4` 这类含两个番号的名字判为“多个番号”而阻塞。
* 演员图片：没有任何来源提供。
* rc6 的限制（旧布局目录、`diagnostics.check_plan`、R6-05/06 等）不变。
* Owner 网络上的实际结果以 Owner 运行 rc7 为准（本机来源可达；Cloudflare 验证页不绕过）。
