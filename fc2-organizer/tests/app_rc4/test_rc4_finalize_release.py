"""rc4 收尾工具（EL-073）：子目录中的同名 SHA256SUMS 是正式文件；任何核对失败都不得留下半成品。"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "rc4_finalize_release.py"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _release(tmp_path: Path) -> tuple[Path, Path]:
    release = tmp_path / "FFCC-V1.0-Release"
    (release / "amane-plugin").mkdir(parents=True)
    package = release / "FFCC-1.0.0rc4-win-x64.zip"
    package.write_bytes(b"package")
    (release / "amane-plugin" / "SHA256SUMS").write_text("abc  plugin.zip\n", encoding="utf-8")
    (release / "BUILD_INFO.json").write_text(json.dumps({"artifacts": {package.name: _sha(package)}}), encoding="utf-8")
    files = sorted(p for p in release.rglob("*") if p.is_file())
    (release / "SHA256SUMS").write_text("".join(f"{_sha(p)}  {p.relative_to(release).as_posix()}\n" for p in files),
                                        encoding="utf-8")
    gate = tmp_path / "gate_result.json"
    gate.write_text(json.dumps({"ok": True, "package_sha256": _sha(package), "gates": [{"verdict": "PASS"}]}),
                    encoding="utf-8")
    return release, gate


def _run(release: Path, gate: Path, *docs: Path):
    args = [sys.executable, str(TOOL), "--release", str(release), "--gate-result", str(gate)]
    for doc in docs:
        args += ["--doc", str(doc)]
    return subprocess.run(args, capture_output=True)


def test_nested_sha256sums_is_kept_and_post_build_docs_are_added(tmp_path):
    release, gate = _release(tmp_path)
    before = (release / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    doc = tmp_path / "REPORT.md"
    doc.write_text("报告\n", encoding="utf-8")
    assert _run(release, gate, doc).returncode == 0
    after = (release / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert set(before) < set(after)                                   # 原有条目（含 amane-plugin/SHA256SUMS）全部保留
    assert any(line.endswith("  post-build/REPORT.md") for line in after)


def test_refusal_leaves_the_release_untouched(tmp_path):
    release, gate = _release(tmp_path)
    gate.write_text(json.dumps({"ok": False, "package_sha256": "x", "gates": [{"verdict": "FAIL"}]}), encoding="utf-8")
    snapshot = {p: p.read_bytes() for p in release.rglob("*") if p.is_file()}
    doc = tmp_path / "REPORT.md"
    doc.write_text("x\n", encoding="utf-8")
    assert _run(release, gate, doc).returncode != 0
    assert {p: p.read_bytes() for p in release.rglob("*") if p.is_file()} == snapshot
    assert not (release / "post-build").exists()
