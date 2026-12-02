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
   * 解压到临时目录并自检（运行时、依赖版本、图形界面组件；1.0.0rc4 起另做完整自检：依赖清单与文件校验、全部模块导入、
     本机 HTTP 往返、PNG / WebP 图片转换——不访问互联网）；
   * 自检通过后安装到 `%LOCALAPPDATA%\Programs\FFCC\current`，并创建开始菜单快捷方式「FC2 Organizer」。
3. 从开始菜单启动。
4. （建议）在安装目录运行 `ffcc-cli.cmd selfcheck --network`，确认安装版能真实联网：`local_http` 失败表示安装包不完整，
   `local_http` 通过而 `network` 失败表示本机网络 / 防火墙 / 来源网站的问题。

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

## rc6 升级说明（1.0.0rc5 → 1.0.0rc6）

* 直接运行 rc6 发布目录中的 `install.cmd`；配置与已整理的目录保留。
* **新的默认命名**：目录 / 影片 / NFO 名为 `<番号> <标题>`。已整理好的旧目录（只含番号）不会被改名，仍可批量重刮；
  同一作品再次整理时会被“媒体库已有目录”规则挡住，请先处理旧目录（或用 `config --name-with-title no` 继续旧布局）。
* 同号、都没有分段后缀、内容不同的文件会整理为 `-1` / `-2`；有缩略图而没有封面文件时会复制出 `poster.jpg`。

## rc4 升级说明（1.0.0rc3 → 1.0.0rc4）

* 直接运行 rc4 发布目录中的 `install.cmd`；配置、执行日志与报告保留。**rc2 / rc3 的安装版不能联网（缺少依赖，EL-057），请务必升级。**
* 来源设置：从未保存过设置的安装，`javdb` 默认关闭；以前保存过的设置（包括 `javdb` 已启用）保持不变，需要时在「设置」中停用。
* 新增随附组件 Pillow（图片格式转换）与 typing_extensions；安装时的完整自检会核对它们。

## rc3 升级说明（1.0.0rc2 → 1.0.0rc3）

* 直接运行 rc3 发布目录中的 `install.cmd` 即可升级；配置（含来源设置）、执行日志与报告保留；rc2 程序目录保留为上一版本，升级失败自动恢复。
* rc2 保存的明文 Amane token 在 rc3 第一次读取时自动改为 DPAPI 加密保存；回退到 rc2 后，rc2 无法读取加密的 token，需要在 rc2 中重新保存一次。
* rc3 的执行日志格式为 schema 5（增加文件身份字段）；rc3 能核验 rc2 留下的旧日志（按大小核对并注明）。
* 新设置项「每轮预览条目数」默认 1000；rc2 的配置文件没有该项，按默认值处理。
