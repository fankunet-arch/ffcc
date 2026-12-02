"""V1.0 发布目录构建器（合同第 12 节；工作包 D3）。

产物（``--out`` 下）::

    FFCC-V1.0-Release/
      FFCC-<ver>-win-x64.zip          软件部署包（随附 CPython 运行时、已验证依赖矩阵、应用）
      install.ps1 / uninstall.ps1     按用户安装 / 升级 / 回滚 / 卸载（不需要管理员；不触碰配置目录与媒体库）
      amane-plugin/                   官方 Amane 插件发布包（由冻结的 P5-C2 构建器生成：L0 wheel → L1 → finalize）
      config-template/                配置模板
      docs/ evidence/ review/         说明、兼容矩阵、CHANGELOG、ERROR_LEDGER、LESSONS_LEARNED、验收报告、审核报告、证据
      BUILD_INFO.json                 构建记录（Git 提交、运行时、依赖版本、各产物 SHA-256）
      SHA256SUMS                      上述全部文件的校验和

本工具只读仓库，只写 ``--out``；工作区不干净时拒绝构建（除非 ``--allow-dirty``，产物会标注 dirty）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT / "src"))
from fc2_organizer_app import __version__  # noqa: E402
from fc2_organizer_app.runtime_check import RUNTIME_ROOTS, VERIFIED_MATRIX  # noqa: E402

APP_PACKAGES = ("fc2_metadata_core", "fc2_organizer", "fc2_amane_batch", "fc2_organizer_app")
DEPENDENCY_MANIFEST = "FFCC_DEPENDENCIES.json"
# rc4：传输矩阵以外、经本轮审核的闭包成员版本（构建环境不同则拒绝构建，保证发布物与审核 / 测试的版本一致）。
# Pillow 12.3.0：13.0.0 的 PIL._typing 在 CPython 3.14 上无法导入（依赖 3.15 的延迟导入），选用 12.x 最新版（EL-070）。
# R4-10：闭包中的每个成员都必须在审核清单中（传输矩阵 + 本表）；出现未审核的新分发包或版本不同则拒绝构建。
REVIEWED_VERSIONS = {"typing_extensions": "4.16.0", "pillow": "12.3.0", "certifi": "2026.11.20", "idna": "3.20"}
_DIST_INFO_SKIP = ("RECORD", "INSTALLER", "REQUESTED", "direct_url.json")
RUNTIME_FILES = ("python.exe", "pythonw.exe", "python3.dll", "python314.dll", "vcruntime140.dll", "vcruntime140_1.dll",
                 "LICENSE.txt")
LIB_EXCLUDE = {"test", "site-packages", "idlelib", "turtledemo", "ensurepip", "venv", "__pycache__", "lib2to3",
               "pydoc_data", "tkinter/test"}
FIXED_TIME = (2026, 11, 30, 0, 0, 0)


def run(*args: str, cwd: Path = ROOT) -> str:
    completed = subprocess.run(list(args), cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if completed.returncode != 0:
        raise SystemExit(f"失败：{' '.join(args)}\n{completed.stdout}\n{completed.stderr}")
    return completed.stdout


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy_tree(source: Path, target: Path, *, skip=lambda rel: False, only_py: bool = False) -> None:
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source).as_posix()
        if "__pycache__" in rel.split("/") or skip(rel):
            continue
        if path.is_dir():
            continue
        if only_py and path.suffix != ".py":
            continue
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out)


def build_runtime(python_home: Path, target: Path) -> None:
    for name in RUNTIME_FILES:
        shutil.copyfile(python_home / name, target / name)
    # G3-09：不发布 CPython 自身的测试扩展模块（_testcapi 等）
    copy_tree(python_home / "DLLs", target / "DLLs", skip=lambda rel: Path(rel).name.startswith(("_test", "_ctypes_test",
                                                                                               "xxlimited")))
    copy_tree(python_home / "Lib", target / "Lib",
              skip=lambda rel: rel.split("/")[0] in LIB_EXCLUDE or any(rel.startswith(x + "/") for x in LIB_EXCLUDE))
    # G3D-04：不发布 Tcl 的构建期文件（nmake 工具、导入库、*Config.sh）
    copy_tree(python_home / "tcl", target / "tcl",
              skip=lambda rel: "/demos/" in rel or "nmake/" in rel or rel.endswith(".lib") or rel.endswith("Config.sh"))
    # ._pth：固定 sys.path（不读 PYTHONPATH / 用户 site-packages / 注册表），只用随附的标准库、依赖与应用
    (target / "python314._pth").write_text("Lib\nDLLs\n..\\vendor\n..\\app\n", encoding="utf-8")


def _normalize(name: str) -> str:
    import re
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency_closure(roots) -> dict[str, dict]:
    """rc4（EL-057）：按各分发包 ``Requires-Dist`` 计算完整运行时依赖闭包。

    环境标记用构建解释器求值——构建解释器就是随附运行时（main() 要求 CPython 3.14.10，``--python-home`` 默认为其安装目录），
    所以 ``python_version < "3.15"`` 之类的标记与安装后完全一致；``extra == ...`` 的可选依赖不随附，记为 optional。"""
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.markers import default_environment

    environment = {**default_environment(), "extra": ""}
    pending, graph = list(roots), {}
    while pending:
        name = pending.pop()
        key = _normalize(name)
        if key in graph:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            raise SystemExit(f"依赖闭包中的 {name} 没有安装在构建环境中，无法打包") from None
        required, optional = [], []
        for text in dist.requires or ():
            requirement = Requirement(text)
            marker = requirement.marker
            if marker is not None and "extra" in str(marker):
                optional.append(requirement.name)
                continue
            if marker is None or marker.evaluate(environment):
                if requirement.specifier and not requirement.specifier.contains(
                        metadata.version(requirement.name), prereleases=True):
                    raise SystemExit(f"{dist.metadata['Name']} 要求 {text}，构建环境版本 {metadata.version(requirement.name)}")
                required.append(requirement.name)
                pending.append(requirement.name)
        graph[key] = {"name": dist.metadata["Name"], "version": dist.version, "dist": dist,
                      "requires": sorted(set(required)), "optional": sorted(set(optional))}
    return graph


def _top_level(files) -> list[str]:
    tops = set()
    for path in files:
        parts = path.parts
        if parts[0].endswith(".dist-info"):
            continue
        if len(parts) == 1:
            if parts[0].endswith(".py"):
                tops.add(parts[0][:-3])
            elif parts[0].endswith(".pyd"):
                tops.add(parts[0].split(".")[0])
        elif parts[1] == "__init__.py":
            tops.add(parts[0])
    return sorted(tops)


def build_vendor(target: Path) -> dict[str, str]:
    """复制依赖闭包中每个分发包的全部文件（按其 RECORD，而不是按包目录名猜测），并写入带 SHA-256 的依赖清单。"""
    graph = dependency_closure(RUNTIME_ROOTS)
    versions, manifest = {}, {"roots": list(RUNTIME_ROOTS), "python": sys.version.split()[0], "distributions": {}}
    for key, entry in sorted(graph.items()):
        dist = entry["dist"]
        files = [Path(str(f)) for f in dist.files or ()]
        if not files:
            raise SystemExit(f"{entry['name']} 没有 RECORD 文件清单，无法完整打包")
        copied = {}
        for relative in files:
            parts = relative.parts
            if parts[0] == ".." or "__pycache__" in parts or relative.suffix == ".pyc":
                continue
            if parts[0].endswith(".dist-info") and relative.name in _DIST_INFO_SKIP:
                continue
            source = Path(dist.locate_file(relative))
            out = target / relative
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, out)
            copied[relative.as_posix()] = sha256(out)
        versions[entry["name"]] = entry["version"]
        manifest["distributions"][entry["name"]] = {
            "version": entry["version"], "requires": entry["requires"], "optional": entry["optional"],
            "top_level": _top_level([Path(p) for p in copied]), "files": copied}
    reviewed = {_normalize(k): v for k, v in {**VERIFIED_MATRIX, **REVIEWED_VERSIONS}.items()}
    found = {_normalize(k): v for k, v in versions.items()}
    mismatched = {k: v for k, v in found.items() if k in reviewed and reviewed[k] != v}
    absent = [k for k in reviewed if k not in found]
    unreviewed = sorted(k for k in found if k not in reviewed)
    if mismatched or absent or unreviewed:
        raise SystemExit(f"构建环境的依赖不等于已审核清单：版本不同 {mismatched}；缺少 {absent}；未审核 {unreviewed}")
    (target / DEPENDENCY_MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True),
                                              encoding="utf-8")
    return versions


LAUNCH_GUI = '@echo off\r\nstart "" "%~dp0runtime\\pythonw.exe" -m fc2_organizer_app gui %*\r\n'
LAUNCH_CLI = '@echo off\r\n"%~dp0runtime\\python.exe" -m fc2_organizer_app %*\r\n'


def third_party_notices(versions: dict[str, str]) -> str:
    """G3-09：随附组件、实际版本与许可证。版本在构建时从随附运行时读取（不是手写）。"""
    import decimal
    import pyexpat
    import sqlite3
    import ssl
    import tkinter
    import zlib
    rows = [
        ("CPython", sys.version.split()[0], "PSF License Version 2", "runtime/LICENSE.txt；licenses/CPython-3.14-license.rst"),
        ("OpenSSL", ssl.OPENSSL_VERSION, "Apache License 2.0", "licenses/OpenSSL-Apache-2.0.txt"),
        ("SQLite", sqlite3.sqlite_version, "Public Domain", "（公共领域，无许可证文本要求；https://www.sqlite.org/copyright.html）"),
        ("libtommath", "(随 Tcl)", "Public Domain / Unlicense", "（公共领域，无许可证文本要求）"),
        ("zlib(-ng)", zlib.ZLIB_RUNTIME_VERSION, "zlib License", "licenses/zlib-ng-LICENSE.md"),
        ("Expat", pyexpat.EXPAT_VERSION, "MIT License", "licenses/expat-COPYING.txt"),
        ("mpdecimal", decimal.__libmpdec_version__, "BSD 2-Clause", "licenses/CPython-3.14-license.rst（libmpdec 一节）"),
        ("Tcl/Tk", str(tkinter.TclVersion), "Tcl/Tk License (BSD-style)", "licenses/Tcl-license.terms、licenses/Tk-license.terms"),
        ("libffi", "(随 CPython)", "MIT License", "licenses/libffi-LICENSE.txt"),
        ("bzip2", "(随 CPython)", "bzip2 License", "licenses/bzip2-LICENSE.txt"),
        ("liblzma (xz)", "(随 CPython)", "0BSD", "licenses/xz-COPYING.0BSD.txt"),
        ("zstd", "(随 CPython)", "BSD 3-Clause", "licenses/zstd-LICENSE.txt"),
    ] + [(name, version, "见该包 dist-info 中的许可证文件", f"vendor/{name}-{version}.dist-info")
         for name, version in sorted(versions.items())]
    lines = ["FC2 Organizer 随附第三方组件", "=" * 30, "",
             "以下组件随部署包分发，各自遵循其许可证；许可证全文随包提供（见“位置”，licenses/ 中的文本取自各项目官方发布）。", ""]
    lines += [f"{name:<16} {version:<32} {licence:<36} {where}" for name, version, licence, where in rows]
    return "\n".join(lines) + "\n"


def zip_dir(source: Path, archive: Path) -> None:
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(source.rglob("*")):
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue   # G3-08：可复现——不打包任何运行期产生的字节码
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(source.parent).as_posix(), FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, path.read_bytes())


def build_plugin(work: Path, target: Path) -> None:
    py = sys.executable
    run(py, "tools/build_core_wheel.py", "--out", str(work / "l0"))
    wheel = next((work / "l0").glob("*.whl"))
    run(py, "tools/build_amane_release.py", "stage1", "--core-wheel", str(wheel), "--out", str(work / "l1"))
    run(py, "tools/build_amane_release.py", "finalize", "--core-wheel", str(wheel), "--stage1-dir", str(work / "l1"),
        "--matrix", str(ROOT / "docs/acceptance/evidence/P5_C2_COMPATIBILITY_MATRIX.json"), "--out", str(work / "l4"))
    bundles = [p for p in (work / "l4").rglob("*") if p.is_file()]
    for path in bundles:
        out = target / path.relative_to(work / "l4")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out)


DOC_FILES = {
    "docs/user/USER_GUIDE.zh-CN.md": "docs/USER_GUIDE.zh-CN.md",
    "docs/user/INSTALL_UPGRADE_UNINSTALL.zh-CN.md": "docs/INSTALL_UPGRADE_UNINSTALL.zh-CN.md",
    "docs/user/COMPATIBILITY_MATRIX.md": "docs/COMPATIBILITY_MATRIX.md",
    "docs/user/CHANGELOG.md": "docs/CHANGELOG.md",
    "docs/P7_ORGANIZE_DESIGN.md": "docs/P7_ORGANIZE_DESIGN.md",
    "ERROR_LEDGER.md": "docs/ERROR_LEDGER.md",
    "LESSONS_LEARNED.md": "docs/LESSONS_LEARNED.md",
    "docs/review/V1_FINAL_ACCEPTANCE_REPORT.md": "docs/V1_FINAL_ACCEPTANCE_REPORT.md",
    "docs/review/V1_OWNER_DECISIONS.md": "docs/V1_OWNER_DECISIONS.md",
    "docs/review/RC3_ACCEPTANCE_REPORT.md": "docs/RC3_ACCEPTANCE_REPORT.md",
    "docs/review/RC3_FUNCTIONAL_REVIEW.md": "docs/RC3_FUNCTIONAL_REVIEW.md",
    "docs/review/RC3_PERFORMANCE_REPORT.md": "docs/RC3_PERFORMANCE_REPORT.md",
    # rc4：真实联网生产测试（rc3）、来源评估与来源使用裁决
    "docs/review/RC3_LIVE_NETWORK_TEST_REPORT_20261201.md": "docs/RC3_LIVE_NETWORK_TEST_REPORT_20261201.md",
    "docs/review/METADATA_SOURCE_ASSESSMENT_20261201.md": "docs/METADATA_SOURCE_ASSESSMENT_20261201.md",
    "docs/review/RC4_SOURCE_DECISION_RECORD.md": "docs/RC4_SOURCE_DECISION_RECORD.md",
}
REVIEW_GLOBS = ("docs/review/G0_*.md", "docs/review/G1_*.md", "docs/review/G2_*.md", "docs/review/G3_*.md",
                "docs/review/V1_GATE_RECORD.md", "docs/review/V1_P6_C1_HANDOFF.md", "docs/review/RC3_INDEPENDENT_REVIEW*.md",
                "docs/review/RC4_INDEPENDENT_REVIEW*.md", "docs/review/RC5_INDEPENDENT_REVIEW*.md", "docs/review/RC6_INDEPENDENT_REVIEW*.md", "docs/review/RC7_INDEPENDENT_REVIEW*.md", "docs/review/RC8_INDEPENDENT_REVIEW*.md", "docs/review/RC9_REVIEW*.md", "docs/review/RC10_REVIEW*.md", "docs/review/RC11_REVIEW*.md", "docs/review/RC12_*.md", "docs/review/RC13_*.md")
EVIDENCE_GLOBS = ("docs/acceptance/evidence/P6_C1_*", "docs/acceptance/evidence/PHASE7_*",
                  "docs/acceptance/evidence/PHASE8_*", "docs/acceptance/evidence/P5_C2_COMPATIBILITY_MATRIX.json",
                  "docs/acceptance/evidence/RC3_*", "docs/acceptance/evidence/RC4_*", "docs/acceptance/evidence/RC5_*", "docs/acceptance/evidence/RC6_*", "docs/acceptance/evidence/RC7_*", "docs/acceptance/evidence/RC8_*", "docs/acceptance/evidence/RC9_*", "docs/acceptance/evidence/RC10_*", "docs/acceptance/evidence/RC11_*", "docs/acceptance/evidence/RC12_*", "docs/acceptance/evidence/RC13_*")
REQUIRED_EVIDENCE = ("evidence/PHASE8_RC1_50ID", "evidence/P6_C1_V_FATAL_K1.json", "evidence/P6_C1_HOST_MATRIX.json",
                     "evidence/PHASE8_INSTALL_CYCLE_RC2_20261130.jsonl",
                     "evidence/PHASE7_FS_SAFETY_EVIDENCE_RC2_20261130.jsonl",
                     "evidence/RC3_EVIDENCE")


def copy_review_and_evidence(root: Path, release: Path) -> dict[str, str]:
    """复制审核报告与证据（文件与整个目录，含嵌套目录；EL-027）。返回 {发布物相对路径: 源文件 SHA-256}。"""
    copied: dict[str, str] = {}
    for pattern, folder in [(g, "review") for g in REVIEW_GLOBS] + [(g, "evidence") for g in EVIDENCE_GLOBS]:
        for path in sorted(root.glob(pattern)):
            (release / folder).mkdir(exist_ok=True)
            if path.is_file():
                shutil.copyfile(path, release / folder / path.name)
                copied[f"{folder}/{path.name}"] = sha256(path)
            elif path.is_dir():   # 例如 PHASE8_RC1_50ID/（primary 50-ID 证据）：整个目录随包，不得静默跳过
                copy_tree(path, release / folder / path.name)
                for item in sorted(path.rglob("*")):
                    rel = item.relative_to(path).as_posix()
                    if item.is_file() and "__pycache__" not in rel.split("/"):
                        copied[f"{folder}/{path.name}/{rel}"] = sha256(item)
    return copied


def verify_release_extras(release: Path, copied: dict[str, str], required) -> None:
    """rc3 F02：必需证据必须存在且（目录）非空；每个复制的源文件在发布物中都存在且字节一致——否则构建失败。"""
    absent = [r for r in required if not (release / r).exists()
              or ((release / r).is_dir() and not any(p.is_file() for p in (release / r).rglob("*")))]
    if absent:
        raise SystemExit(f"发布物缺少必需证据（或证据目录为空）：{absent}")
    damaged = [rel for rel, digest in copied.items()
               if not (release / rel).is_file() or sha256(release / rel) != digest]
    if damaged:
        raise SystemExit(f"发布物中的证据 / 审核文件与仓库不一致或缺失：{damaged[:10]}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--label", default=__version__, help="包名中的版本标签（默认 = 应用版本）")
    parser.add_argument("--python-home", default=sys.base_prefix)
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--app-only", action="store_true", help="只构建部署包与安装脚本（升级测试用）")
    args = parser.parse_args()

    if sys.version_info[:3] != (3, 14, 10):
        raise SystemExit("必须用 CPython 3.14.10 构建（随附运行时 = 构建解释器的安装目录）")
    commit = run("git", "rev-parse", "HEAD").strip()
    dirty = bool(run("git", "status", "--porcelain").strip())
    if dirty and not args.allow_dirty:
        raise SystemExit("工作区不干净：发布物必须与已提交代码一致")

    out = Path(args.out).resolve()
    release = out / "FFCC-V1.0-Release"
    if release.exists():
        raise SystemExit(f"{release} 已存在")
    work = out / "_build"
    package = work / f"FFCC-{args.label}-win-x64"
    (package / "runtime").mkdir(parents=True)
    release.mkdir(parents=True)

    build_runtime(Path(args.python_home), package / "runtime")
    versions = build_vendor(package / "vendor")
    for name in APP_PACKAGES:
        copy_tree(ROOT / "src" / name, package / "app" / name, only_py=True)
    (package / "FFCC.cmd").write_text(LAUNCH_GUI, encoding="ascii", newline="")
    (package / "ffcc-cli.cmd").write_text(LAUNCH_CLI, encoding="ascii", newline="")
    version_info = {"product": "FC2 Organizer", "version": __version__, "label": args.label, "commit": commit,
                    "dirty": dirty, "python": sys.version.split()[0], "dependencies": versions}
    (package / "VERSION.json").write_text(json.dumps(version_info, ensure_ascii=False, indent=2), encoding="utf-8")
    (package / "THIRD_PARTY_NOTICES.txt").write_text(third_party_notices(versions), encoding="utf-8")
    # G3-09：许可证全文随包；Tcl / Tk 的 license.terms 从随附运行时自带的库 zip 中取出
    copy_tree(ROOT / "packaging" / "licenses", package / "licenses")
    for prefix, out_name in (("libtcl", "Tcl-license.terms"), ("libtk", "Tk-license.terms")):
        archives = sorted(Path(args.python_home).rglob(f"{prefix}*.zip"))
        if not archives:
            raise SystemExit(f"找不到 {prefix}*.zip，无法取得 {out_name}")
        with zipfile.ZipFile(archives[0]) as archive:
            member = next((n for n in archive.namelist() if n.endswith("license.terms")), None)
            if member is None:
                raise SystemExit(f"{archives[0].name} 中没有 license.terms")
            (package / "licenses" / out_name).write_bytes(archive.read(member))

    # 构建后自检：用随附运行时、在不带任何环境变量覆盖的情况下导入并检查依赖矩阵
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    check = subprocess.run([str(package / "runtime" / "python.exe"), "-B", "-c",
                            "import sys, tkinter, fc2_amane_batch, fc2_organizer_app.gui;"
                            "from fc2_organizer_app.runtime_check import runtime_problems;"
                            "p=runtime_problems(); print(sys.version.split()[0], sys.path, p); sys.exit(1 if p else 0)"],
                           capture_output=True, text=True, env=env)
    if check.returncode != 0:
        raise SystemExit(f"随附运行时自检失败：{check.stdout}{check.stderr}")
    # rc4（EL-057 / EL-058）：随附运行时执行完整自检——依赖清单与文件哈希、全部子模块导入、本机真实套接字 HTTP 往返
    # （生产元数据传输 + PNG / WebP → JPEG）。只导入 GUI 模块的旧自检发现不了延迟导入的依赖缺失。
    report_path = work / "selfcheck.json"
    selfcheck = subprocess.run([str(package / "runtime" / "python.exe"), "-B", "-m", "fc2_organizer_app", "selfcheck",
                                "--json", str(report_path)], capture_output=True, env=env, cwd=str(work))
    if selfcheck.returncode != 0:
        if report_path.is_file():       # 子进程按控制台代码页输出；以它写出的 UTF-8 JSON 为准（EL-056 同类问题）
            failed = [c for c in json.loads(report_path.read_text(encoding="utf-8"))["checks"] if c["verdict"] == "FAIL"]
            raise SystemExit("随附运行时完整自检失败：\n" + json.dumps(failed, ensure_ascii=False, indent=1))
        raise SystemExit("随附运行时完整自检未能运行：\n" + selfcheck.stderr.decode("mbcs" if os.name == "nt" else "utf-8",
                                                                         "replace"))
    build_selfcheck = json.loads(report_path.read_text(encoding="utf-8"))

    archive = release / f"FFCC-{args.label}-win-x64.zip"
    zip_dir(package, archive)
    for name in ("install", "uninstall"):
        data = (ROOT / "packaging" / f"{name}.ps1").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        bom = b"\xef\xbb\xbf"   # Windows PowerShell 5.1 只有带 BOM 才按 UTF-8 读取中文
        (release / f"{name}.ps1").write_bytes(data if data.startswith(bom) else bom + data)
        (release / f"{name}.cmd").write_text(
            # 从 PowerShell 7 终端运行时 PSModulePath 会把 7 的模块带给 5.1，导致 Get-FileHash 等内置命令无法加载（EL-019）
            f'@echo off\r\nset PSModulePath=\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0{name}.ps1" %*\r\npause\r\n',
            encoding="ascii", newline="")

    if not args.app_only:
        build_plugin(work / "plugin", release / "amane-plugin")
        copy_tree(ROOT / "packaging" / "config-template", release / "config-template")
        missing = [source for source in DOC_FILES if not (ROOT / source).exists()]
        if missing:   # G3-11：正式发布物不得静默缺少文档
            raise SystemExit(f"缺少发布文档：{missing}")
        for source, target in DOC_FILES.items():
            (release / target).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / source, release / target)
        copied = copy_review_and_evidence(ROOT, release)
        verify_release_extras(release, copied, REQUIRED_EVIDENCE)

    files = sorted(p for p in release.rglob("*") if p.is_file())
    info = {**version_info, "build_selfcheck": {c["name"]: c["verdict"] for c in build_selfcheck["checks"]},
            "artifacts": {p.relative_to(release).as_posix(): sha256(p) for p in files}}
    (release / "BUILD_INFO.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    files = sorted(p for p in release.rglob("*") if p.is_file())
    lines = [f"{sha256(p)}  {p.relative_to(release).as_posix()}" for p in files]
    (release / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    shutil.rmtree(work)
    print(json.dumps({"release": str(release), "package": archive.name, "package_sha256": sha256(archive),
                      "commit": commit, "dirty": dirty, "files": len(files) + 1}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
