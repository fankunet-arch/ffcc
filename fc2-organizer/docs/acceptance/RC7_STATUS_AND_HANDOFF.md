# FFCC 1.0.0rc7 状态与交接

| 项 | 值 |
|---|---|
| 版本 | **1.0.0rc7**（候选版本；不是正式 V1.0 Release） |
| 状态 | READY-FOR-OWNER-VALIDATION（安装版联网、元数据、整理、空格 / 字母番号写法、旁边图片均经构建后实测；滚动条需 Owner 目视确认） |
| F25 | PENDING（请用 rc7 进行） |
| 分支 / 构建提交 | `claude/v1-final`；构建提交 `7cd2e763d757945240bfacefcefac56b7fda828f` |
| 最终提交 | 本文件所在的文档提交（含构建后报告；不改代码），见交付说明 |
| 发布目录 | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc7\FFCC-V1.0-Release\` |
| 部署包 | `FFCC-1.0.0rc7-win-x64.zip`，SHA-256 `a5adc0aa67fdb16b87e28f428569579f7c9af3c3ad6dfdb40b3d710c66749fa2` |
| 报告 | `post-build/RC7_LIVE_PRODUCTION_TEST_REPORT.md`、`post-build/RC7_RELEASE_GATE_RESULT.json`、`review/RC7_INDEPENDENT_REVIEW*.md` |

## 给 Owner

1. 用发布目录中的 `install.cmd` 升级（配置保留）。
2. 重新扫描 / 整理：`FC2PPV 4565638.mp4`（空格）、`FC2-PPV-2385025A.mp4`（数字后一个字母）现在都能识别；同号 A / B 内容不同 → `<名>-1.mp4` / `<名>-2.mp4`。
   番号必须写在**文件名**里；只在目录名里的不识别。
3. 影片旁边的图片（jpg / png / webp）会随影片移动到作品目录并改名为 `<名>-poster.jpg` / `-fanart` / `-thumb` / `-imageN`；预览表“字幕”栏会提前列出“图片 原名 → 新名”。
   源目录根部散放的、或多部作品共享目录里的无番号图片不会移动（无法判断属于谁）。
4. 表格现在有纵向和横向滚动条（主窗口和批量重刮窗口）。请在你的显示缩放下确认；若仍看不到，请告诉我窗口大小和缩放比例。
