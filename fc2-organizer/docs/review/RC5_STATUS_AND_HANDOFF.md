# FFCC 1.0.0rc5 状态与交接

| 项 | 值 |
|---|---|
| 版本 | **1.0.0rc5**（候选版本；不是正式 V1.0 Release） |
| 状态 | READY-FOR-OWNER-VALIDATION（安装版联网、元数据、图片、整理、多分段均经构建后实测） |
| F25 | PENDING（请用 rc5 进行） |
| 分支 / 构建提交 | `claude/v1-final`；构建提交 `cf9035051f3364a6b052dc46866c98c3e8f897d2` |
| 最终提交 | 本文件所在的文档提交（含构建后报告；不改代码），见交付说明 |
| 发布目录 | `C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc5\FFCC-V1.0-Release\` |
| 部署包 | `FFCC-1.0.0rc5-win-x64.zip`，SHA-256 `b483afc92a56de159ca78c8ad0ff694fa8b4bd4d2c4a3320649b4588bf3b6bd9` |
| 报告 | `post-build/RC5_LIVE_PRODUCTION_TEST_REPORT.md`、`post-build/RC5_RELEASE_GATE_RESULT.json`、`review/RC5_INDEPENDENT_REVIEW*.md` |

## 给 Owner

1. 用发布目录中的 `install.cmd` 升级（配置保留，新来源自动加入）。
2. 升级后运行 `"%LOCALAPPDATA%\Programs\FFCC\current\ffcc-cli.cmd" selfcheck --network`：fc2db_net 显示 `[WARN] 访问受限` 是你网络上的
   Cloudflare 验证，其它来源会补上。
3. 重新整理那批文件：FC2-4916111 / 4917715 / 4918854 整理为 `-cd1…`，FC2-4824605 正常整理；FC2-4825061 的两个文件请确认是“两段”
   （改名为 `-1`、`-2`）还是“重复”（只留一个）。
4. 不想使用转载站来源时，在「设置」中停用 `javarchive`。
