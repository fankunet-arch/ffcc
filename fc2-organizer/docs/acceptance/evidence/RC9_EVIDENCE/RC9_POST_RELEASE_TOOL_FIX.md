# rc9 发布后的工具修正：`start_dirty_repair.cmd` 点击后闪退

**不改应用、不改发布包**（工具不在安装包里，发布目录与 SHA256SUMS 未动）；只改 `tools/image_pairing`。

## 现象

Owner 双击 `start_dirty_repair.cmd`，窗口一闪就没了，没有界面。

## 原因（已复现）

启动器是 **LF 换行**，并且开头有中文注释和 `chcp 65001`。cmd.exe 解析这类批处理文件时行偏移会错乱：复现时回显出来的命令是残片
（`OCALAPPDATA\Programs\FFCC\…\python.exe"`、`yw -3 -X utf8 …`），启动命令被拆坏，没有任何 Python 进程被拉起。
旧的 `start_image_pairing.cmd` 结构相同，只是中文注释长度碰巧没触发；同一个缺陷。
我在发布前只用 `python.exe` 直接运行 `.py` 验证过 GUI，没有用真正的 `.cmd` 双击路径验证过——这是我漏掉的一步。

## 修正

1. 两个启动器改成**纯 ASCII + CRLF**，去掉 `chcp` 和中文，改用 `goto` 标签（不再用带括号的多行块）。`tools/image_pairing/.gitattributes` 固定 `*.cmd` 为 CRLF。
2. 两个工具的图形界面入口加了崩溃保护：`pythonw` 没有控制台，之前任何启动异常都会让窗口无声消失；现在写 `logs\crash.txt` 并弹出错误框。
3. 新增测试：启动器必须是 ASCII + CRLF、不含 `chcp`；崩溃会被记录并弹窗。工具测试 41 项通过。

## 验证

在模拟的 FFCC 安装位置（`%LOCALAPPDATA%\Programs\FFCC\current\runtime`）上，用与资源管理器相同的方式启动两个 `.cmd`：
启动器退出后，`pythonw.exe -X utf8 …ffcc_dirty_repair.py` / `…ffcc_image_pairing.py` 进程都保持运行（修复前：没有进程）。
没有能看到桌面窗口的环境，所以“窗口确实显示出来”需要 Owner 确认。
