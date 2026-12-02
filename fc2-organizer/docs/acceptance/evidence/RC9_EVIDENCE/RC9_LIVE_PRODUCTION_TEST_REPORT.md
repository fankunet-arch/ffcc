# FFCC 1.0.0rc9 实机验收报告（安装版）

构建提交 `19f7d8862e2ed3dd60f738be7db997056b5b4832`，部署包 `FFCC-1.0.0rc9-win-x64.zip`，SHA-256 `80daac60feac9e9d8366cefbfb7c65a0f701342a0c2e3f136c923b44780782d0`。
测试在隔离目录 `ffcc-live-test-rc9-20261202` 内完成，使用从发布目录安装的版本（不是开发环境），`FFCC_HOME` 隔离，没有开始菜单快捷方式。

## 1. 发布门禁 G1–G8：全部通过

`RC9_RELEASE_GATE_RESULT.json`：G1 发布目录 = SHA256SUMS；G2 历史发布目录 rc2–rc8 未被改动；G3 从发布包安装；G4 运行时与开发环境隔离；
G5 安装版自检（依赖 / 导入 / 本机 HTTP / 图片 / 真实联网）；G6 安装版命令行真实联网取元数据并整理合成文件；G7 反向对照（缺 `typing_extensions` 被拒绝）；G8 来源不可达时判外部问题。
G6 产出的 12 个作品目录名里没有任何一个把番号重复一遍（目录名形如 `FC2-1097500 First Time Shooting…`）。

## 2. 安装版 GUI 批次（预期在运行前记录：`RC9_LIVE_64_rc9_batch_expected.json`）

5 个合成视频 / 11 个文件，覆盖 Owner 这次反馈的形态。结果 `RC9_LIVE_65_rc9_batch_check.json`：**all_ok = true，丢失文件 0**。

| 组 | 形态 | 预期 | 结果 |
|---|---|---|---|
| 1 | `FC2-PPV-1858921\fc1858921.mp4` + `cover.jpg` + `0.jpg` + `1.jpg` + `320 - 10x10\0.jpg 1.jpg` | 影片整理；`cover.jpg` → `-poster`；`0.jpg`、`1.jpg`、`320 - 10x10` 留在原处；作品目录里没有 `-image<K>` | 通过 |
| 2 | `d66e.com@fc3078940.mp4` | 单个影片；作品目录名没有重复番号 | 通过 |
| 3 | `FC2-PPV-4134556 标题\4134556.mp4` + `FC2PPV-4134556-2.mp4` | `-cd1` / `-cd2`；目录名没有重复番号 | 通过 |
| 4 | `FC2-PPV-4493606 x\(FC2)(4493606)标题.mp4` + `shot1.jpg` | 影片整理；普通图片 `shot1.jpg` → `-image1` | 通过 |

整理后原目录只剩 `0.jpg`、`1.jpg`、`320 - 10x10\0.jpg`、`320 - 10x10\1.jpg` 四个文件，字节与整理前一致。

## 3. 配套小工具实测（安装版自带的 Python，同步到 `ffcc-tools` 的那份）

**脏数据修复工具**（`RC9_TOOLS_80_repair_tool_roundtrip.txt`，日志 `RC9_TOOLS_80_repair_log.csv`）：用 Owner 给的 20 个脏文件副本重建了一个 6 个作品的库（含 1 张“假拼图”大图、1 个目录名重复但没有拼图的作品）。

* 扫描：22 项可修复（20 张拼图 + 2 个目录重名）；执行：成功 22、失败 0。
* 内容保留：修复前后 43 个文件的 SHA-256 完全一致（只改名 / 移动）。
* 重新扫描：0 项。
* 撤销：还原 30 步，目录树与修复前逐项一致。
* 3200×1800 的假拼图（平滑渐变）没有被动。

**图片配对工具**（`RC9_TOOLS_81_pairing_tool_live.json`，日志 `RC9_TOOLS_82_pairing_move_log.csv`）：用 Owner 样本里的真拼图造老目录。

* `320 - 10x10\0.jpg … 2.jpg` 原样移到作品目录的 `320 - 10x10\`（名字、字节不变），不占用 `-image<K>`；
* `cover.jpg` → `-poster`；普通照片 `1.jpg` → `-image1`；
* 散放在根部、内容是真拼图的 `0.jpg`：按内容识别，标“缩略图”，不动。

## 4. 如实说明的局限

* 视频是合成字节（应用只搬移，不解码）；GUI 批次里的封面与 `poster.jpg` / `thumb.jpg` 是真联网下载的，用完已删除，清单见 `RC9_LIVE_70_downloaded_images_manifest_then_deleted.json`（8 个文件，JPEG）。
* 工具实测用的 Owner 样本副本已删除；`C:\a\jpg` 原样本没有被改动。
* 没有在 Owner 的真实 131 个文件 / 真实媒体库上跑过；真实库里的拼图编号（> 10 张的作品）只在合成与 20 个样本上验证过。
* 只认 Jellyfin 默认的 10×10 拼图；修复后的拼图放回 `<作品目录>\320 - 10x10\`，没有 `.trickplay` 这一层。
