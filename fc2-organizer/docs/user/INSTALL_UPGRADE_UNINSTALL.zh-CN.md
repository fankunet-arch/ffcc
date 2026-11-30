# 安装、升级与卸载

适用：Windows 10 / 11 x64（经验证的环境见 `COMPATIBILITY_MATRIX.md`）。不需要管理员权限，不需要自己安装 Python。

## 1. 发布包内容

| 文件 / 目录 | 作用 |
|---|---|
| `FFCC-<版本>-win-x64.zip` | 软件部署包（内含专用 Python 3.14.10 运行时与已验证的依赖） |
| `install.cmd` / `install.ps1` | 安装与升级 |
| `uninstall.cmd` / `uninstall.ps1` | 卸载 |
| `amane-plugin/` | 官方 Amane 插件（只在使用 Amane 模式时需要），说明见其中的 `INSTALL.zh-CN.md` |
| `config-template/settings.example.json` | 配置模板（一般直接在界面中设置即可） |
| `SHA256SUMS` | 全部文件的校验和 |

## 2. 全新安装

1. 把整个发布目录解压 / 复制到本机任意位置（不要只复制 zip）。
2. 双击 `install.cmd`。脚本会：
   * 用 `SHA256SUMS` 校验部署包（损坏或被修改则停止，不做任何改动）；
   * 解压到临时目录并自检（运行时、依赖版本、图形界面组件）；
   * 自检通过后安装到 `%LOCALAPPDATA%\Programs\FFCC\current`，并创建开始菜单快捷方式「FC2 Organizer」。
3. 从开始菜单启动。

自定义安装位置：`install.cmd -InstallRoot "D:\Apps\FFCC"`；不要快捷方式：加 `-NoShortcut`。

## 3. 升级

用新版本发布目录再次运行 `install.cmd`（安装位置参数与上次相同）。

* 配置、token、执行日志、报告（`%APPDATA%\FFCC`）全部保留；
* 上一个版本保留在 `previous\`，可用于手动回退（把 `current` 与 `previous` 互换名称）；
* 升级失败（校验失败、自检失败、切换失败）时自动恢复为原版本，原安装保持可用。

## 4. 卸载

双击 `uninstall.cmd`（自定义位置：`uninstall.cmd -InstallRoot "D:\Apps\FFCC"`）。

* 删除：程序文件（`current\`、`previous\`、`install.json`）与开始菜单快捷方式；
* **永远不删除**：配置目录 `%APPDATA%\FFCC` 与你的任何媒体文件 / 媒体库。需要彻底清除时请手动删除配置目录；
* 目录中没有本软件的安装记录时，卸载脚本拒绝删除任何东西。

## 5. 安装失败怎么办

| 提示 | 处理 |
|---|---|
| 安装包校验失败 | 重新下载 / 复制完整发布目录 |
| 新版本自检失败 | 原安装不受影响；把提示原文反馈给开发者 |
| 应当恰好有一个 FFCC-*-win-x64.zip | 发布目录中不要放多个部署包 |
| 双击后窗口一闪而过 | 在发布目录中打开命令提示符，运行 `install.cmd` 查看完整输出 |

## 6. Amane 插件（可选）

只在「元数据模式 = amane」时需要。按 `amane-plugin/INSTALL.zh-CN.md`：先把 Core wheel 放入 Amane 数据目录的
`plugins/_ffcc_core/`，再在 Amane「管理 → 插件」上传插件 zip，然后把 `ffcc.fc2-metadata` 加入 FC2 内容路由。
