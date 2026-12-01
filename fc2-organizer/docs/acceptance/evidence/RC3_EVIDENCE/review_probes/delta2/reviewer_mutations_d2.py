"""539db18 确认复核的审核者红孪生（与 tools/rc3_mutation_check.py M24–M29 不重叠的方向）。

用法：python reviewer_mutations_d2.py <fc2-organizer 目录>
在临时副本中植错，跑 tests/app_rc3 + 审核者确认探针 probe_r3d2_confirm.py；输出各变异下失败的测试。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD_CHECK = ("        if self.session is not None and settings_key(self.session.settings) != settings_key(self.settings):\n"
             "            messagebox.showwarning(\"FC2 Organizer\", \"来源 / 元数据设置已改变：")
MUTATIONS = [
    ("Y1", "R3D-04 反方向：影片重试绕过设置检查（删除字幕分支之后的设置检查）", "src/fc2_organizer_app/gui.py",
     OLD_CHECK, "        if False:\n            messagebox.showwarning(\"FC2 Organizer\", \"来源 / 元数据设置已改变："),
    ("Y2", "R3D-04 反方向：只在预览阶段（run 为 None）检查设置", "src/fc2_organizer_app/gui.py",
     OLD_CHECK, OLD_CHECK.replace("if self.session is not None and", "if self.run is None and self.session is not None and")),
    ("Y3", "R3D-01：refused_busy 永远为假", "src/fc2_organizer_app/journal.py",
     "    return any(outcome == BUSY_TEXT for _source, outcome in results)", "    return False"),
]


def main() -> int:
    root = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="ffcc-d2-mut-") as tmp:
        base = Path(tmp) / "tree"
        for name in ("src", "tests", "adapters"):
            shutil.copytree(root / name, base / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copyfile(root / "pyproject.toml", base / "pyproject.toml")
        for mid, gate, rel, old, new in MUTATIONS:
            path = base / rel
            original = path.read_text(encoding="utf-8")
            if original.count(old) != 1:
                print(f"{mid} ANCHOR-NOT-UNIQUE ({original.count(old)})", flush=True)
                continue
            path.write_text(original.replace(old, new), encoding="utf-8")
            try:
                done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", "-rf",
                                       "-k", "not f02", "tests/app_rc3", "-c", "pyproject.toml", "--rootdir", ".",
                                       str(HERE / "probe_r3d2_confirm.py")],
                                      cwd=base, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                      env={**os.environ, "PYTHONUTF8": "1"})
                lines = [l for l in done.stdout.splitlines() if l.strip()]
                failed = [l.split(" - ")[0] for l in lines if l.startswith("FAILED")]
                print(f"{mid} {gate}: exit={done.returncode} {lines[-1] if lines else ''} {failed}", flush=True)
            finally:
                path.write_text(original, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
