# FFCC 1.0.0rc6 状态与交接

| 项 | 值 |
|---|---|
| 版本 | **1.0.0rc6**（候选版本；不是正式 V1.0 Release） |
| 状态 | READY-FOR-OWNER-VALIDATION（安装版联网、元数据、图片、整理、多分段、带标题命名均经构建后实测） |
| F25 | PENDING（请用 rc6 进行） |
| 分支 / 构建提交 | `claude/v1-final`；构建提交 `0d076047b71fc6e460d463829939ac2ca406f333` |
| 最终提交 | 本文件所在的文档提交（含构建后报告；不改代码），见交付说明 |
| 发布目录 | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc6\FFCC-V1.0-Release\` |
| 部署包 | `FFCC-1.0.0rc6-win-x64.zip`，SHA-256 `68aad52750ce5c545cbcd72786f757638cd038b9ddb5648b308380425a0e6d02` |
| 报告 | `post-build/RC6_LIVE_PRODUCTION_TEST_REPORT.md`、`post-build/RC6_RELEASE_GATE_RESULT.json`、`review/RC6_INDEPENDENT_REVIEW*.md` |

## 给 Owner

1. 用发布目录中的 `install.cmd` 升级（配置保留）。
2. 重新整理那批文件：FC2-4825061 的两个文件会整理为 `<番号> <标题>-1.mp4` / `-2.mp4`；其余作品为 `<番号> <标题>\<番号> <标题>.mp4`（多分段 `-cd1…`）。
3. 之前用 rc5 已整理成 `FC2-xxxxxxx\`（只含番号）的目录不会被改名；同一作品再整理会被“已有目录”规则阻塞并写明目录名。
   请先把旧目录删掉 / 改名，或用 `ffcc-cli.cmd config --name-with-title no` 继续旧布局。
4. 目录里会有 `thumb.jpg` 与复制出来的 `poster.jpg`（封面）。演员图片：现有来源都不提供，所以没有。
