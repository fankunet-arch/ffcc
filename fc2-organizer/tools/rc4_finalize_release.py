"""rc4 发布收尾（合同 §8 / §12）：把构建后才产生的报告放入发布目录，并让 SHA256SUMS 覆盖发布目录中的全部正式文件。

前置条件（不满足则拒绝，发布目录不变）：
* ``--gate-result`` 是 ``rc4_release_gate.py`` 对**同一个发布包**（SHA-256 与 BUILD_INFO 一致）的结果，且全部 PASS；
* 发布目录当前与其 SHA256SUMS 完全一致（没有清单外文件，例如 EL-069 的 docs.zip）。

操作：复制 ``--doc`` 指定的文件到 ``post-build/``（同名已存在则拒绝），然后重写 SHA256SUMS（安装包、安装脚本、BUILD_INFO 等
原有文件的哈希不变，只增加新文件）。安装包与 BUILD_INFO 不改动。

    python tools/rc4_finalize_release.py --release <FFCC-V1.0-Release> --gate-result <gate_result.json> --doc <file> ...
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def listed(release: Path) -> dict[str, str]:
    out = {}
    for line in (release / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            out[name.strip().lstrip("*")] = digest.lower()
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", required=True)
    parser.add_argument("--gate-result", required=True)
    parser.add_argument("--doc", action="append", default=[])
    args = parser.parse_args()
    release = Path(args.release).resolve()
    gate = json.loads(Path(args.gate_result).read_text(encoding="utf-8"))
    info = json.loads((release / "BUILD_INFO.json").read_text(encoding="utf-8"))
    package = next(release.glob("FFCC-*-win-x64.zip"))
    actual = sha256(package)
    if not gate.get("ok") or any(g["verdict"] != "PASS" for g in gate.get("gates", [])):
        raise SystemExit("发布门禁结果不是全部 PASS：拒绝收尾")
    if gate.get("package_sha256") != actual or info["artifacts"].get(package.name) != actual:
        raise SystemExit("门禁结果 / BUILD_INFO 与当前发布包的 SHA-256 不一致：拒绝收尾")
    sums = listed(release)
    present = {p.relative_to(release).as_posix() for p in release.rglob("*") if p.is_file()} - {"SHA256SUMS"}
    bad = [n for n, d in sums.items() if not (release / n).is_file() or sha256(release / n) != d]
    if bad or present != set(sums):
        raise SystemExit(f"发布目录与 SHA256SUMS 不一致：不一致 {bad[:5]}，清单外 {sorted(present - set(sums))[:5]}")
    target = release / "post-build"
    copied: list[Path] = []
    for doc in args.doc:
        out = target / Path(doc).name
        if out.exists():
            raise SystemExit(f"{out} 已存在：拒绝覆盖")
    target.mkdir(exist_ok=True)
    for doc in args.doc:
        out = target / Path(doc).name
        shutil.copyfile(doc, out)
        copied.append(out)
    # 只排除根目录的 SHA256SUMS 本身（amane-plugin/SHA256SUMS 等子目录中的同名文件是正式文件）。先计算、核对，再写入。
    files = sorted(p for p in release.rglob("*") if p.is_file() and p.relative_to(release).as_posix() != "SHA256SUMS")
    after = {p.relative_to(release).as_posix(): sha256(p) for p in files}
    changed = [n for n, d in sums.items() if after.get(n) != d]
    if changed:
        for out in copied:
            out.unlink()
        if target.exists() and not any(target.iterdir()):
            target.rmdir()
        raise SystemExit(f"内部错误：原有文件的哈希发生变化 {changed}（已撤销本次复制，SHA256SUMS 未改动）")
    lines = [f"{digest}  {name}" for name, digest in after.items()]
    (release / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    after = listed(release)
    print(json.dumps({"release": str(release), "package_sha256": actual, "entries": len(after),
                      "added": sorted(set(after) - set(sums))}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
