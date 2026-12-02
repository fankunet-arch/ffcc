# FFCC 1.0.0rc10 实机验收报告（安装版）

构建提交 `57079cb7dfee91a9c916ce849e636c5db1e2dcd8`，部署包 `FFCC-1.0.0rc10-win-x64.zip`，SHA-256 `e8b46ee1b4e8bd86c0daa65955ee362f69dce71c6152b52c42d8af3556c32054`。
测试在隔离目录 `ffcc-live-test-rc10-20261202` 内完成，使用从发布目录安装的版本（不是开发环境），`FFCC_HOME` 隔离，没有开始菜单快捷方式。

## 0. 过程中的如实说明：第一轮实机验证发现了一个缺口，已修复后重测

第一次构建（提交 `4ac8f3f`）的实机批次里，作品 FC2-4134556（两段影片、来源给的真实长标题）整理为 PARTIAL：
`<作品名>-cd1.trickplay`、`-cd2.trickplay` 文件夹建出来了，但里面的 `320 - 10x10` 没有建出来，5 个缩略图文件留在源目录（没有丢失）。
原因：Windows 建**目录**的路径上限是 248 个字符（比文件的 260 更严），这一作品的目标目录达到 250。单元测试用的是短名字，没有覆盖到。
记录在 `RC10_LIVE_ATTEMPT1_*`。修复（提交 `57079cb`）：没有启用 Windows 长路径时，目标目录路径 ≥ 248 或文件路径 ≥ 260，整个文件夹不动（源保留），预览和结果的“缺口”里写明原因；影片本身照常整理。
之后重新构建、重跑门禁、重新安装、重做下面两轮实机批次。**以下全部结果都针对修复后的构建 `57079cb`。**

## 1. 发布门禁 G1–G8：全部通过

`RC10_RELEASE_GATE_RESULT.json`：G1 发布目录 = SHA256SUMS；G2 历史发布目录 rc2–rc9 未被改动；G3 从发布包安装；G4 运行时与开发环境隔离；
G5 安装版自检（依赖 / 导入 / 本机 HTTP / 图片 / 真实联网）；G6 安装版命令行真实联网取元数据并整理合成文件；G7 反向对照（缺 `typing_extensions` 被拒绝）；G8 来源不可达时判外部问题。

## 2. 安装版 GUI 批次（预期在运行前记录：`RC10_LIVE_64_*`）

5 个合成视频 / 18 个文件；元数据、封面是真联网取得的（用完已删除，见第 4 节）。

| 组 | 形态 | 预期 |
|---|---|---|
| 1 | `FC2-PPV-1858921\fc1858921.mp4` + `fc1858921.trickplay\320 - 10x10\0.jpg 1.jpg 2.jpg` + `cover.jpg` + 别人的 `other.trickplay\…` + 非 `.trickplay` 的 `320 - 10x10\0.jpg` | `.trickplay` 整夹跟着影片，改名为 `<新影片主名>.trickplay`；`cover.jpg` → `-poster`；另两处原地不动 |
| 2 | `d66e.com@fc3078940.mp4`（无缩略图） | 单个影片，不出现 `.trickplay` |
| 3 | `FC2-PPV-4134556 标题\fc2-ppv-4134556_1-nyap2p.com.mp4`（3 张）+ `_2-…mp4`（2 张），各带自己的 `.trickplay` | `-cd1` / `-cd2`；`<作品名>-cd1.trickplay`（3 张）、`<作品名>-cd2.trickplay`（2 张），互不混合 |
| 4 | `(FC2)(4493606)标题.mp4` + 同名 `.trickplay` + `shot1.jpg` | `.trickplay` 跟着影片；`shot1.jpg` → `-image1`（普通图片照旧） |

### 2a 短路径（`work\x`，目录路径在 248 以内）：`RC10_LIVE_65_batch_check_short_path_follow.json`

**all_ok = true，丢失文件 0。** 每个 `.trickplay` 文件在 `<作品目录>\<新影片主名>.trickplay\320 - 10x10\<原文件名>`，字节（SHA-256）与源一致，源里已搬空的文件夹已删除；
作品目录名里没有重复番号；没有任何文件被改成 `-image<K>`（`shot1.jpg` 除外，预期如此）。源目录里只剩 `other.trickplay\…`（没有对应影片）和 `320 - 10x10\0.jpg`（不是 `.trickplay`），原地未动。

### 2b 真实长标题 + 较长路径（`work\rc10`，两段作品的目标目录 250 个字符）：`RC10_LIVE_65_batch_check_long_path_refuse.json`

**all_ok = true，丢失文件 0。** 组 1、2、4 与 2a 一致；组 3 的两段影片整理成功（`-cd1` / `-cd2`），两个缩略图文件夹**留在源目录原样不动**，
预览与结果的“缺口”都写着：“缩略图文件夹 …_1-nyap2p.com.trickplay 未移动：目标路径太长（目录 250 / 文件 256 个字符，Windows 未启用长路径时目录须短于 248、文件须短于 260）；启用 Windows 长路径后重新整理，或缩短媒体库路径”。作品目录里没有留下半个 `.trickplay` 文件夹。

## 3. 配套小工具

`tools\image_pairing` 本版没有改代码，只改了 README 的一句话；52 项工具测试通过，已同步到 `ffcc-tools\image-pairing\`（逐文件哈希一致）。
工具在 rc9 发布后已按“每部影片各一个 `.trickplay`”修正并用 Owner 样本 x 验证（见 `RC9_POST_RELEASE_TOOL_FIX_2_TRICKPLAY_LAYOUT.md`），这次没有重做。

## 4. 如实说明的局限

* 视频是合成字节（应用只搬移，不解码）；缩略图是 Pillow 生成的小 JPEG，不是 Jellyfin 的真拼图。结构（文件夹名、层级、文件名）与 Owner 给的样本一致。
* 联网取得的封面 / `poster.jpg` / `thumb.jpg` 用完后已删除（与 rc9 同样做法）。
* **没有在 Owner 的真实库上跑过。** Jellyfin 是否认 `<影片主名>.trickplay\320 - 10x10` 这个位置，取决于 Owner 的 Jellyfin 设置（Owner 的样本 y 就是这个结构）。
* **Windows 没有启用长路径时，长标题的多段作品（`-cd1.trickplay\320 - 10x10`）可能因路径太长而不搬缩略图**（上面 2b）。要避免：启用 Windows 长路径，或缩短媒体库根目录路径。这是 Windows 的限制，不是丢数据。
* 只验证了 `320 - 10x10` 这一种结构；其它宽度的子文件夹（深度不超过 3 层）按同样规则原样搬运，没有逐一实测。
* 旧版（rc9 及更早）整理出的库，要靠修复工具恢复；本版不回头处理。
