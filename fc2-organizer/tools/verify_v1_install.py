"""D3 实装验证：在一次性目录中对**真实发布物**执行 安装 → 启动 / 退出 → 篡改拒绝 → 失败恢复 → 升级 → 卸载。

用法::

    python tools/verify_v1_install.py --release-a <FFCC-V1.0-Release 目录> --release-b <另一构建> --work <空目录> --out <jsonl>

* 通过 ``powershell.exe``（Windows PowerShell 5.1，用户双击 install.cmd 时实际使用的解释器）运行 install.ps1 / uninstall.ps1；
* 子进程环境去掉全部 ``PYTHON*`` 变量（不靠编码环境变量；验证真实启动路径），文件名包含中文与西班牙文；
* 配置目录与“媒体库”都在 ``--work`` 下（合成文件），全程比较其哈希，证明安装 / 升级 / 卸载不改动用户数据；
* 开始菜单快捷方式会真实创建，并在卸载时验证被删除。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SHORTCUT = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/FC2 Organizer.lnk"


def env(**extra):
    # 等同于资源管理器双击 install.cmd：不带 PYTHON* / FFCC_* / PowerShell 7 的 PSModulePath（install.cmd 同样清除它）
    base = {k: v for k, v in os.environ.items()
            if not k.startswith("PYTHON") and not k.startswith("FFCC_") and k.upper() != "PSMODULEPATH"}
    base.update(extra)
    return base


def decode(raw: bytes) -> str:
    """子进程输出解码（rc3 EL-056）：Windows PowerShell 5.1 / 未设编码变量的 Python 向管道输出时使用控制台 / OEM 代码页
    （中文 Windows 为 936），不是 UTF-8。先按 UTF-8 严格解码，失败再按控制台 / OEM 代码页解码；不依赖父进程的代码页设置。"""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        page = kernel32.GetConsoleOutputCP() or kernel32.GetOEMCP()
        return raw.decode(f"cp{page}", "replace")


def ps(script: Path, *args: str, **extra):
    completed = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *args],
                               capture_output=True, env=env(**extra), timeout=600)
    text = decode(completed.stdout + completed.stderr)
    return completed.returncode, text


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def label(install_root: Path) -> str | None:
    version = install_root / "current" / "VERSION.json"
    return json.loads(version.read_text(encoding="utf-8"))["label"] if version.exists() else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-a", required=True)
    parser.add_argument("--release-b", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    work = Path(args.work)
    if work.exists() and any(work.iterdir()):
        raise SystemExit("--work 必须是空目录")
    if SHORTCUT.exists():
        raise SystemExit(f"已存在 {SHORTCUT}：本机已安装 FC2 Organizer，验证会覆盖其快捷方式，已中止")
    work.mkdir(parents=True, exist_ok=True)
    rel_a, rel_b = Path(args.release_a), Path(args.release_b)
    root = work / "Programs" / "FFCC"
    home = work / "config-home"
    media = work / "媒体 Películas"
    (media / "incoming").mkdir(parents=True)
    (media / "incoming" / "FC2-PPV-1234567 中文 canción.mp4").write_bytes(os.urandom(4096))
    (media / "incoming" / "FC2-PPV-1234567 中文 canción.zh.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\n字幕\n",
                                                                          encoding="utf-8")
    results = []

    def record(step, ok, **detail):
        results.append({"step": step, "ok": bool(ok), **detail})
        print(("PASS " if ok else "FAIL ") + step, detail if not ok else "")

    def cli(*cli_args, **extra):
        completed = subprocess.run([str(root / "current" / "runtime" / "python.exe"), "-m", "fc2_organizer_app",
                                    "--home", str(home), *cli_args], capture_output=True, env=env(**extra), timeout=300)
        return completed.returncode, decode(completed.stdout + completed.stderr)

    # 1. 全新安装：走用户实际使用的 install.cmd（cmd → Windows PowerShell 5.1；末尾 pause 由标准输入回车结束）
    completed = subprocess.run(["cmd.exe", "/c", str(rel_a / "install.cmd"), "-InstallRoot", str(root)],
                               input=b"\r\n", capture_output=True, env=env(), timeout=600)
    code, text = completed.returncode, decode(completed.stdout + completed.stderr)
    record("fresh-install", code == 0 and label(root) and (root / "install.json").exists() and SHORTCUT.exists(),
           exit=code, label=label(root), shortcut=SHORTCUT.exists(), tail=text[-300:])
    label_a = label(root)
    if not results[-1]["ok"]:
        print(text)
        return 1

    # 2. 配置初始化、命令行启动 / 退出（无 PYTHON* 环境变量；中文 + 西班牙文路径）
    code, text = cli("--version")
    record("cli-version", code == 0 and "FC2 Organizer" in text, exit=code, out=text.strip())
    code, text = cli("config", "--library", str(media / "library"))
    record("config-init", code == 0 and (home / "settings.json").exists(), exit=code, tail=text[-300:])
    code, text = cli("scan", str(media / "incoming"))
    record("cli-scan-unicode-paths", code == 0 and "1234567" in text, exit=code, tail=text[-400:])
    config_hash = tree_hash(home)
    media_hash = tree_hash(media)

    # 3. 图形界面启动并正常退出
    started = time.monotonic()
    gui = subprocess.run([str(root / "current" / "runtime" / "pythonw.exe"), "-m", "fc2_organizer_app", "--home", str(home),
                          "gui"], env=env(FFCC_GUI_SMOKE_EXIT_MS="2500"), timeout=120)
    record("gui-start-exit", gui.returncode == 0, exit=gui.returncode, seconds=round(time.monotonic() - started, 1))

    # 4. 篡改的安装包被拒绝，原安装不变
    tampered = work / "tampered"
    shutil.copytree(rel_b, tampered)
    package = next(tampered.glob("FFCC-*-win-x64.zip"))
    data = bytearray(package.read_bytes())
    data[len(data) // 2] ^= 0xFF
    package.write_bytes(bytes(data))
    code, text = ps(tampered / "install.ps1", "-InstallRoot", str(root))
    record("tampered-package-rejected", code != 0 and label(root) == label_a and "校验失败" in text, exit=code,
           label=label(root))

    # 5. 安装失败恢复：自检后失败、切换中失败
    for point in ("after-check", "during-swap"):
        code, text = ps(rel_b / "install.ps1", "-InstallRoot", str(root), FFCC_INSTALL_TEST_FAIL=point)
        leftovers = [p.name for p in root.iterdir() if p.name.startswith(".staging-")]
        record(f"install-failure-recovery-{point}", code != 0 and label(root) == label_a and not leftovers, exit=code,
               label=label(root), leftovers=leftovers)
    code, text = cli("--version")
    record("still-runs-after-failed-installs", code == 0, exit=code)

    # 6. 升级：保留配置与媒体、保留一个旧版本
    code, text = ps(rel_b / "install.ps1", "-InstallRoot", str(root))
    label_b = label(root)
    previous = json.loads((root / "previous" / "VERSION.json").read_text(encoding="utf-8"))["label"] \
        if (root / "previous").exists() else None
    record("upgrade", code == 0 and label_b != label_a and previous == label_a, exit=code, current=label_b,
           previous=previous)
    code, text = cli("config")
    record("config-preserved-after-upgrade", tree_hash(home) == config_hash and code == 0, exit=code)
    record("media-untouched-after-upgrade", tree_hash(media) == media_hash)

    # 7. G3-01：安装位置所有权——绝不移动 / 删除不属于本软件的文件
    foreign = work / "用户目录 con archivos"
    (foreign / "current").mkdir(parents=True)
    (foreign / "current" / "家庭视频.mp4").write_bytes(b"user-1")
    (foreign / "previous").mkdir()
    (foreign / "previous" / "旅行.mp4").write_bytes(b"user-2")
    before = tree_hash(foreign)
    code, text = ps(rel_b / "install.ps1", "-InstallRoot", str(foreign), "-NoShortcut")
    record("install-refuses-foreign-nonempty-root", code != 0 and tree_hash(foreign) == before, exit=code)
    code, text = ps(rel_b / "uninstall.ps1", "-InstallRoot", str(foreign))
    record("uninstall-refuses-foreign-root", code != 0 and tree_hash(foreign) == before, exit=code)
    # 伪造的安装记录 + 不属于本软件的 previous：安装与卸载都不得删除其中的用户文件
    (foreign / "install.json").write_text(json.dumps({"product": "FC2 Organizer"}), encoding="utf-8")
    before = tree_hash(foreign)
    code, text = ps(rel_b / "install.ps1", "-InstallRoot", str(foreign), "-NoShortcut")
    record("install-refuses-foreign-program-dirs", code != 0 and tree_hash(foreign) == before, exit=code)
    code, text = ps(rel_b / "uninstall.ps1", "-InstallRoot", str(foreign))
    kept = (foreign / "current" / "家庭视频.mp4").exists() and (foreign / "previous" / "旅行.mp4").exists()
    record("uninstall-keeps-foreign-program-dirs", kept, exit=code)

    # 8. 卸载：拒绝未知目录；正常卸载只删程序文件，安装目录中用户放入的其它文件保留
    stranger = work / "not-an-install"
    stranger.mkdir()
    (stranger / "keep.txt").write_text("x", encoding="utf-8")
    code, text = ps(rel_b / "uninstall.ps1", "-InstallRoot", str(stranger))
    record("uninstall-refuses-unknown-dir", code != 0 and (stranger / "keep.txt").exists(), exit=code)
    (root / "我的笔记.txt").write_text("keep", encoding="utf-8")
    (root / (".staging-" + "0" * 32)).mkdir()      # G3D-01：安装在解压时被中断留下的空临时目录
    code, text = ps(rel_b / "uninstall.ps1", "-InstallRoot", str(root))
    record("uninstall", code == 0 and not (root / "current").exists() and not (root / "previous").exists()
           and not (root / (".staging-" + "0" * 32)).exists() and not (root / "install.json").exists()
           and not SHORTCUT.exists() and (root / "我的笔记.txt").exists(), exit=code, shortcut=SHORTCUT.exists(),
           tail=text[-300:])
    record("config-preserved-after-uninstall", tree_hash(home) == config_hash)
    record("media-untouched-after-uninstall", tree_hash(media) == media_hash)

    summary = {"step": "summary", "passed": sum(r["ok"] for r in results), "total": len(results),
               "release_a": label_a, "release_b": label_b,
               "windows_powershell": subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                                                     "$PSVersionTable.PSVersion.ToString()"], capture_output=True,
                                                    text=True).stdout.strip(),
               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with open(args.out, "w", encoding="utf-8") as handle:
        for item in [*results, summary]:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
