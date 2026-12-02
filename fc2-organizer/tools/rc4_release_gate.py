"""rc4 发布门禁（合同 FFCC-RC4-LIVE-FIX-20261201 §4，EL-058）：每个正式构建出包后必须执行；不通过不得交付。

用实际发布包，而不是开发环境，验证软件真正能完成生产任务::

    G1 发布目录 = SHA256SUMS：每个文件都在清单中且一致，没有清单外文件（EL-069）
    G2 历史发布目录（rc2 / rc3）只读核对：SHA256SUMS 全部一致
    G3 从发布包安装（install.ps1，清除 PSModulePath / PYTHON*，独立 FFCC_HOME，不建快捷方式）
    G4 运行时隔离：安装版 sys.path 只含安装目录；即使设置 PYTHONPATH 指向开发环境，依赖仍从安装目录加载
    G5 安装版自检 ``ffcc-cli.cmd selfcheck --network``：依赖完整性、全部子模块导入、本机受控 HTTP、图片转换、真实联网
    G6 安装版命令行真实业务：合成视频文件 → 真实联网取元数据 → 整理 → 核对最终产物（视频、NFO、图片为可解码 JPEG；
       rc5 起含一部三段的多分段作品：必须整理为 <番号>-cd1..cd3）
    G7 反向对照（EL-057 红孪生）：安装目录副本删去 typing_extensions → 自检必须 FAIL
    G8 判定分离：来源地址指向不存在的主机 → 自检必须判为“无法连接来源”，同时本机受控 HTTP 仍 PASS（不是程序缺陷）

    python tools/rc4_release_gate.py --release <FFCC-V1.0-Release> --work <空目录> [--history <dir> ...]

只读发布目录；只写 ``--work``。输出 ``<work>/gate_result.json``（含发布包 SHA-256；``rc4_finalize_release.py`` 只接受全部 PASS 的结果）。
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SAMPLES = {   # 合成视频文件名 → (预期番号, 类型, 序号)。类型：None 单文件 / "cd" 有分段后缀的完整分段组 / "plain" 无后缀、内容不同的同号文件
    "FC2-PPV-1097500.mp4": ("FC2-1097500", None, None),                    # rc3 真实联网测试的有效样本
    "【高画質】FC2-PPV-5012681 测试.mp4": ("FC2-5012681", None, None),
    "489155.com@FC2PPV-4918854-1.mp4": ("FC2-4918854", "cd", 1),           # rc5：Owner 真实批次的三段作品
    "489155.com@FC2PPV-4918854-2.mp4": ("FC2-4918854", "cd", 2),
    "489155.com@FC2PPV-4918854-3.mp4": ("FC2-4918854", "cd", 3),
    "a-FC2-PPV-5011531.mp4": ("FC2-5011531", "plain", 1),                  # rc6：同号、无后缀、内容不同 → -1 / -2
    "b-FC2PPV-5011531.mp4": ("FC2-5011531", "plain", 2),
    "FC2PPV 1713543.mp4": ("FC2-1713543", None, None),                     # rc7：前缀与数字之间是空格
    "FC2-PPV-2086710A.mp4": ("FC2-2086710", None, None),                   # rc7：数字后紧跟一个分段字母
    "w/FC2-PPV-2733270 folder/FC2PPV 2733270.mp4": ("FC2-2733270", None, None),   # rc7：作品专用目录 + 旁边的封面图片
    "fc4566647.mp4": ("FC2-4566647", None, None),                          # rc8：小写简写（没有 “2”）
    "4565638.mp4": ("FC2-4565638", None, None),                            # rc8：只有数字的文件名
    "(FC2)(2385025)标题.mp4": ("FC2-2385025", None, None),                  # rc8：FC2 与数字各在一对括号里
    "FC2-PPV-2389900.mp4": ("FC2-2389900", "cd", 1),                       # rc8：没有后缀 + -2 → 第 1 段 + 第 2 段
    "FC2PPV-2389900-2.mp4": ("FC2-2389900", "cd", 2),
    "x/FC2-PPV-4569422 folder/video.mp4": ("FC2-4569422", None, None),     # rc8：番号只在文件夹名里
}
# rc7：影片旁边的图片（合成 JPEG，由门禁自己生成）：整理后应移动并改名为 <名>-poster.jpg，字节不变
USER_IMAGES = {"w/FC2-PPV-2733270 folder/FC2PPV 2733270.mp4": "cover.jpg"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decode(data: bytes) -> str:
    """先 UTF-8 严格解码，失败再按 OEM 代码页（EL-056）。"""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}", "replace")


def clean_env(home: Path, **extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH" and not k.upper().startswith("PYTHON")}
    env["FFCC_HOME"] = str(home)
    env.update(extra)
    return env


def run(cmd, env, cwd, timeout=900):
    started = time.monotonic()
    done = subprocess.run(cmd, capture_output=True, env=env, cwd=str(cwd), timeout=timeout)
    return done.returncode, decode(done.stdout) + decode(done.stderr), round(time.monotonic() - started, 2)


def check_sums(release: Path) -> dict:
    listed, bad = set(), []
    for line in (release / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        name = name.strip().lstrip("*")
        listed.add(name)
        path = release / name
        if not path.is_file() or sha256(path) != digest.lower():
            bad.append(name)
    present = {p.relative_to(release).as_posix() for p in release.rglob("*") if p.is_file()} - {"SHA256SUMS"}
    return {"entries": len(listed), "mismatching": bad, "unlisted": sorted(present - listed),
            "missing": sorted(listed - present), "consistent": not bad and present == listed}


class Gate:
    def __init__(self, work: Path):
        self.work = work
        self.results: list[dict] = []

    def record(self, gid: str, title: str, ok: bool, **facts) -> bool:
        self.results.append({"id": gid, "title": title, "verdict": "PASS" if ok else "FAIL", **facts})
        print(f"[{'PASS' if ok else 'FAIL'}] {gid} {title}", flush=True)
        return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--history", action="append", default=[], help="历史发布目录（只读核对）")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    release, work = Path(args.release).resolve(), Path(args.work).resolve()
    if work.exists() and any(work.iterdir()):
        raise SystemExit(f"{work} 不是空目录")
    work.mkdir(parents=True, exist_ok=True)
    gate = Gate(work)
    info = json.loads((release / "BUILD_INFO.json").read_text(encoding="utf-8"))
    package = next(release.glob("FFCC-*-win-x64.zip"))
    started = time.time()

    # G1 / G2
    sums = check_sums(release)
    gate.record("G1", "发布目录 = SHA256SUMS（无清单外文件）", sums["consistent"], **sums)
    history = {str(h): check_sums(Path(h)) for h in args.history}
    # R4-09：没有指定历史发布目录时不能“空集合即通过”
    gate.record("G2", "历史发布目录未被改动", bool(history) and all(h["mismatching"] == [] and h["missing"] == []
                                                          for h in history.values()), history=history)

    # G3 安装
    install, home = work / "install", work / "home"
    code, out, seconds = run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                              str(release / "install.ps1"), "-InstallRoot", str(install), "-NoShortcut"],
                             clean_env(home), work)
    (work / "G3_install_console.txt").write_text(out, encoding="utf-8")
    current = install / "current"
    version = json.loads((current / "VERSION.json").read_text(encoding="utf-8-sig")) if (current / "VERSION.json").is_file() else {}
    gate.record("G3", "从发布包安装", code == 0 and version.get("version") == info["version"]
                and version.get("commit") == info["commit"], exit=code, seconds=seconds, version=version)
    python = current / "runtime" / "python.exe"
    cli = current / "ffcc-cli.cmd"

    # G4 隔离
    dev_site = Path(sys.prefix) / "Lib" / "site-packages"
    probe = ("import sys, json, PIL, httpx, typing_extensions, fc2_organizer_app;"
             "print(json.dumps({'path': sys.path, 'PIL': PIL.__file__, 'httpx': httpx.__file__,"
             " 'typing_extensions': typing_extensions.__file__, 'app': fc2_organizer_app.__file__}))")
    facts = {}
    ok = True
    for label, extra in (("plain", {}), ("pythonpath_points_at_dev_env", {"PYTHONPATH": str(dev_site)})):
        env = clean_env(home, **extra)
        code, out, _ = run([str(python), "-B", "-c", probe], env, work)
        try:
            data = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            data = {"raw": out[-2000:]}
            ok = False
        inside = all(str(p).lower().startswith(str(current).lower()) for p in data.get("path", [])) if "path" in data else False
        loaded = all(str(data.get(k, "")).lower().startswith(str(current).lower())
                     for k in ("PIL", "httpx", "typing_extensions", "app"))
        ok = ok and code == 0 and inside and loaded
        facts[label] = {"exit": code, "sys_path_inside_install": inside, "modules_from_install": loaded, **data}
    gate.record("G4", "安装版运行时与开发环境隔离", ok, dev_site_packages=str(dev_site), **facts)

    # G5 安装版自检（含真实联网）
    report = work / "G5_selfcheck.json"
    code, out, seconds = run([str(cli), "selfcheck", "--network", "--json", str(report)], clean_env(home), work)
    (work / "G5_selfcheck_console.txt").write_text(out, encoding="utf-8")
    checks = json.loads(report.read_text(encoding="utf-8"))["checks"] if report.is_file() else []
    # R5-08：network 为 WARN（某个来源要求浏览器验证 / 受限，其它来源可用）是外部状态，不是程序缺陷——记录但不判失败；
    # 其余各项必须 PASS
    gate.record("G5", "安装版自检（依赖 / 导入 / 本机 HTTP / 图片 / 真实联网）", code == 0 and bool(checks) and
                all(c["verdict"] == "PASS" or (c["name"] == "network" and c["verdict"] == "WARN") for c in checks),
                exit=code, seconds=seconds, checks={c["name"]: [c["verdict"], c["summary"]] for c in checks},
                warnings=[c.get("warning", "") for c in checks if c.get("warning")])

    # G6 命令行真实业务（合成文件）
    source, library = work / "g6_source", work / "g6_library"
    source.mkdir()
    library.mkdir()
    before = {}
    user_images = {}
    for name in SAMPLES:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(hashlib.sha256(name.encode("utf-8")).digest() * 512)   # 16 KiB 合成内容（不是真实视频）
        before[name] = sha256(path)
        if name in USER_IMAGES:
            import io
            from PIL import Image
            buffer = io.BytesIO()
            Image.new("RGB", (32, 32), (200, 30, 30)).save(buffer, "JPEG")
            image_path = path.parent / USER_IMAGES[name]
            image_path.write_bytes(buffer.getvalue())
            user_images[name] = sha256(image_path)
    code, out, seconds = run([str(cli), "organize", str(source), "--library", str(library), "--yes"], clean_env(home), work,
                             timeout=1800)
    (work / "G6_organize_console.txt").write_text(out, encoding="utf-8")
    products, ok, downloaded = {}, code == 0, []
    for name, (number, kind, part) in SAMPLES.items():
        # rc6：作品目录是 “<番号> <标题>”（标题可能被省略）；影片 / NFO 与目录同名
        folders = [p for p in library.iterdir() if p.is_dir() and p.name.startswith(number + " ")] if library.is_dir() else []
        folder = folders[0] if len(folders) == 1 else library / number
        base = folder.name
        titled = len(folders) == 1
        # 多分段作品：有分段后缀 → <名>-cd<K>.mp4；rc6 无后缀、内容不同 → <名>-<K>.mp4；都不能残留 <名>.mp4
        suffix = "" if kind is None else (f"-cd{part}" if kind == "cd" else f"-{part}")
        media = folder / f"{base}{suffix}.mp4"
        nfo = folder / f"{base}.nfo"
        if kind is not None:
            products[f"{number}{suffix}"] = {
                "media_moved_intact": media.is_file() and sha256(media) == before[name] and not (source / name).exists(),
                "no_plain_media": not (folder / f"{base}.mp4").exists(), "titled_directory": titled}
            ok = ok and all(products[f"{number}{suffix}"].values())
            if part != 1:
                continue
        moved_user_image = None
        if name in user_images:      # rc7：旁边的图片被移动并改名，字节不变，源已不在原处
            target_image = folder / f"{base}-poster.jpg"
            moved_user_image = (target_image.is_file() and sha256(target_image) == user_images[name]
                                and not (source / name).parent.joinpath(USER_IMAGES[name]).exists())
            target_image.unlink(missing_ok=True) if moved_user_image else None    # 合成图片：核对后删除，不进入后面的封面统计
        images = sorted(p.name for p in folder.glob("*.jpg")) if folder.is_dir() else []
        decoded = {}
        for image in images:
            path = folder / image
            code_i, out_i, _ = run([str(python), "-B", "-c",
                                    "import sys; from PIL import Image; im=Image.open(sys.argv[1]); im.load();"
                                    "print(im.format, im.size[0], im.size[1])", str(path)], clean_env(home), work)
            decoded[image] = out_i.strip() if code_i == 0 else f"解码失败：{out_i[-300:]}"
            # 真实来源封面只用于本次验证：只记录格式 / 大小 / SHA-256，随即删除（不打开、不显示、不进入证据或发布物）
            downloaded.append({"file": f"{number}/{image}", "bytes": path.stat().st_size, "sha256": sha256(path),
                               "decoded": decoded[image]})
            path.unlink()
        nfo_text = nfo.read_text(encoding="utf-8") if nfo.is_file() else ""
        entry = {"media_moved_intact": media.is_file() and sha256(media) == before[name] and not (source / name).exists(),
                 "nfo": nfo.is_file() and number in nfo_text and "<title>" in nfo_text, "images": decoded,
                 "images_all_jpeg": all(v.startswith("JPEG ") for v in decoded.values()),
                 "titled_directory": titled,
                 # rc6：有缩略图（thumb.jpg）就必须有封面文件（poster.jpg）
                 "poster_when_thumb": "thumb.jpg" not in images or "poster.jpg" in images}
        if moved_user_image is not None:
            entry["user_image_moved_and_renamed"] = moved_user_image
        products[number] = entry
        ok = ok and entry["media_moved_intact"] and entry["nfo"] and entry["images_all_jpeg"] \
            and entry["titled_directory"] and entry["poster_when_thumb"] and moved_user_image is not False
    # 来源是否提供某种图片取决于外部来源；门禁要求：写出的每张图片都是可解码的 JPEG，且本步骤至少写出一张图片
    gaps = [line.strip() for line in out.splitlines() if "资料缺口" in line]
    gate.record("G6", "安装版命令行：真实联网取元数据并整理合成文件，核对最终产物", ok and bool(downloaded), exit=code,
                seconds=seconds, products=products, gaps_reported=gaps, downloaded_images_recorded_then_deleted=downloaded)

    # G7 反向对照：删去 typing_extensions 的安装副本必须被自检判为 FAIL
    negative = work / "negative_copy"
    shutil.copytree(current, negative)
    (negative / "vendor" / "typing_extensions.py").unlink()
    report7 = work / "G7_selfcheck_without_typing_extensions.json"
    code, out, _ = run([str(negative / "ffcc-cli.cmd"), "selfcheck", "--json", str(report7)], clean_env(home), work)
    checks7 = json.loads(report7.read_text(encoding="utf-8"))["checks"] if report7.is_file() else []
    failed7 = sorted(c["name"] for c in checks7 if c["verdict"] == "FAIL")
    gate.record("G7", "反向对照：缺 typing_extensions 的安装副本被自检拒绝（EL-057 红孪生）",
                code != 0 and {"dependencies", "local_http"} <= set(failed7), exit=code, failed_checks=failed7)
    shutil.rmtree(negative)

    # G8 判定分离：来源不可达 ≠ 程序不能联网
    home8 = work / "home_unreachable"
    home8.mkdir()
    (home8 / "settings.json").write_text(json.dumps({"sources": [
        {"source_id": "fc2db_net", "enabled": True, "base_url": "https://fc2db.unreachable-ffcc-gate.example"},
        {"source_id": "javdb", "enabled": False, "base_url": None},
        {"source_id": "av123", "enabled": False, "base_url": None},
        # R5-02：rc5 起读取旧配置会自动追加新来源（默认启用）——这里必须显式列出并停用，否则“全部不可达”的前提不成立
        {"source_id": "ppvdatabank", "enabled": False, "base_url": None},
        {"source_id": "javarchive", "enabled": False, "base_url": None}], "schema_version": 1}), encoding="utf-8")
    report8 = work / "G8_selfcheck_unreachable_source.json"
    code, out, _ = run([str(cli), "selfcheck", "--network", "--json", str(report8)], clean_env(home8), work)
    checks8 = {c["name"]: c for c in json.loads(report8.read_text(encoding="utf-8"))["checks"]} if report8.is_file() else {}
    gate.record("G8", "来源不可达时判为外部问题，本机 HTTP 仍通过（与程序缺陷分别判定）",
                code != 0 and checks8.get("local_http", {}).get("verdict") == "PASS"
                and checks8.get("network", {}).get("verdict") == "FAIL"
                and "无法连接任何来源网站" in checks8.get("network", {}).get("summary", ""),
                network=checks8.get("network", {}).get("summary"), local_http=checks8.get("local_http", {}).get("verdict"))

    result = {"tool": "rc4_release_gate", "release": str(release), "package": package.name,
              "package_sha256": sha256(package), "build_info_package_sha256": info["artifacts"].get(package.name),
              "commit": info["commit"], "version": info["version"], "started": time.strftime("%Y-%m-%d %H:%M:%S",
                                                                                           time.localtime(started)),
              "seconds": round(time.time() - started, 1), "gates": gate.results,
              "ok": all(r["verdict"] == "PASS" for r in gate.results)}
    (work / "gate_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("门禁结论：" + ("全部通过" if result["ok"] else "未通过"), flush=True)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
