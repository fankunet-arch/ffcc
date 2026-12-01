"""审核者自己的红孪生（与 tools/rc3_mutation_check.py 不重叠）：植错后跑 tests/app_rc3 + tests/app_v1，看是否有测试变红。

用法（任意目录）：
  python reviewer_mutations.py <fc2-organizer 目录> [<变异编号> ...]

在临时副本中修改，不改动被审核的工作区。输出每个变异：植错后失败的测试数（0 = 没有测试守护该机制）。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MUTATIONS = [
    ("X01", "B03 清理：实际位置（target_real）比对", "src/fc2_organizer_app/journal.py",
     "    if type(recorded) is str and os.path.normcase(os.path.realpath(directory))",
     "    if False and type(recorded) is str and os.path.normcase(os.path.realpath(directory))"),
    ("X02", "B03 执行后记录目标身份", "src/fc2_organizer_app/journal.py",
     "            if identity is not None:\n                entry[\"target_identity\"] = identity",
     "            if False:\n                entry[\"target_identity\"] = identity"),
    ("X03", "EL-032 会话放弃后释放记录", "src/fc2_organizer_app/workflow.py",
     "        for path in self._journals:\n            release_active(path)",
     "        for path in self._journals:\n            pass"),
    ("X04", "B04 NOT_READY 的阻塞原因 → BLOCKED", "src/fc2_organizer_app/report.py",
     "        if issue is not None and issue.reason in _BLOCKING_REASONS:\n            return \"BLOCKED\", []",
     "        if False:\n            return \"BLOCKED\", []"),
    ("X05", "B05 空选择（skip_execution 不执行任何条目）", "src/fc2_organizer_app/workflow.py",
     "self._orchestrator.execute, round_.preview, selection=())",
     "self._orchestrator.execute, round_.preview, selection=None)"),
    ("X06", "B01 配置键参与预览有效性", "src/fc2_organizer_app/gui.py",
     "                and r.settings_key == settings_key(self.settings))",
     "                and True)"),
    ("X07", "B03 清理：源身份比对", "src/fc2_organizer_app/journal.py",
     "        if not _source_unchanged(entry.get(\"source_identity\"), entry[\"source_path\"], entry.get(\"source_size\")):",
     "        if False:"),
    ("X08", "B03 补完字幕：字幕身份比对", "src/fc2_organizer_app/journal.py",
     "            if \"size\" in companion and not _source_unchanged(companion.get(\"identity\"), companion[\"source\"],",
     "            if False and not _source_unchanged(companion.get(\"identity\"), companion[\"source\"],"),
    ("X09", "E04 CSV 转义只剩 '='", "src/fc2_organizer_app/report.py",
     "_FORMULA_PREFIX = (\"=\", \"+\", \"-\", \"@\", \"\\t\", \"\\r\")",
     "_FORMULA_PREFIX = (\"=\",)"),
    ("X10", "C 重刮：计划目录与现有目录一致性", "src/fc2_organizer_app/rescrape.py",
     "    if os.path.normcase(plan.target_directory.absolute_path) != os.path.normcase(entry.directory):",
     "    if False:"),
    ("X11", "B02 不在本批的最长者 → 不归属", "src/fc2_organizer_app/companions.py",
     "            owner = batch.get(os.path.normcase(owners[0]))",
     "            owner = batch.get(os.path.normcase(owners[0])) or next(iter(batch.values()))"),
    ("X12", "F04 旧明文 token 迁移", "src/fc2_organizer_app/settings.py",
     "            _write_token_text(_protected_text(stored), path)",
     "            pass"),
]


def _copy(root: Path, target: Path) -> None:
    for name in ("src", "tests", "adapters"):
        shutil.copytree(root / name, target / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copyfile(root / "pyproject.toml", target / "pyproject.toml")


def _pytest(cwd: Path) -> str:
    env = {**os.environ, "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", "-k", "not f02",
                           "tests/app_rc3", "tests/app_v1"], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    failed = [line for line in lines if line.startswith("FAILED")]
    return f"exit={done.returncode} {lines[-1] if lines else ''} {failed[:2]}"


def main() -> int:
    root = Path(sys.argv[1]).resolve()
    only = set(sys.argv[2:])
    with tempfile.TemporaryDirectory(prefix="ffcc-rev-mut-") as tmp:
        base = Path(tmp) / "tree"
        _copy(root, base)
        for mid, gate, rel, old, new in MUTATIONS:
            if only and mid not in only:
                continue
            path = base / rel
            original = path.read_text(encoding="utf-8")
            if original.count(old) != 1:
                print(f"{mid} ANCHOR-NOT-UNIQUE ({original.count(old)}) {gate}", flush=True)
                continue
            path.write_text(original.replace(old, new), encoding="utf-8")
            try:
                print(f"{mid} {gate}: {_pytest(base)}", flush=True)
            finally:
                path.write_text(original, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
