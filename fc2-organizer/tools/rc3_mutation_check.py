"""rc3 关键安全门禁的红孪生（合同 11.2）：把每个门禁故意植错，确认对应测试变红；正确实现下同一组测试为绿。

在仓库的临时副本中运行（只复制 src / tests / adapters / pyproject.toml），从不修改工作区。用法::

    python tools/rc3_mutation_check.py --out <证据 JSONL>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (编号, 门禁, 文件, 原文, 植错后的文本, 应变红的测试选择)
MUTATIONS = [
    ("M01", "B01 预览绑定", "src/fc2_organizer_app/gui.py",
     "        return (same_path(r.source_dir, self.source_var.get().strip())",
     "        return True or (same_path(r.source_dir, self.source_var.get().strip())",
     "tests/app_rc3/test_rc3_repro_probes.py::test_b01_changing_the_library_after_preview_invalidates_it"),
    ("M02", "B01 新预览开始前丢弃旧预览", "src/fc2_organizer_app/gui.py",
     "        self.round = self.run = self.base_run = None\n        self.rows = []",
     "        self.run = self.base_run = None\n        self.rows = []",
     "tests/app_rc3/test_rc3_repro_probes.py::test_b01_failed_re_preview_of_the_same_directories_drops_the_old_preview"),
    ("M03", "B02 目录内全部视频参与竞争", "src/fc2_organizer_app/companions.py",
     "            if ext.lower() in COMPETING_VIDEO_EXTENSIONS:",
     "            if False and ext.lower() in COMPETING_VIDEO_EXTENSIONS:",
     "tests/app_rc3/test_rc3_repro_probes.py::test_b02_retry_subset_does_not_make_an_ambiguous_subtitle_unique"),
    ("M04", "B02 标记白名单", "src/fc2_organizer_app/companions.py",
     "        if not _LANGUAGE_TOKEN.fullmatch(token):\n            return False",
     "        if False:\n            return False",
     "tests/app_rc3/test_rc3_repro_probes.py::test_b02_an_unrecognised_tag_is_not_treated_as_a_language_marker"),
    ("M05", "B03 目标身份比对", "src/fc2_organizer_app/journal.py",
     "    verdict = _same(entry.get(\"target_identity\"), current)",
     "    return None\n    verdict = _same(entry.get(\"target_identity\"), current)",
     "tests/app_rc3/test_rc3_repro_probes.py::test_b03_same_size_replacement_of_the_target_is_not_reported_completed"),
    ("M06", "B03 清理拒绝重解析点", "src/fc2_organizer_app/journal.py",
     "    directory = entry[\"target_directory\"]\n    st = _lstat(directory)\n    if not _is_plain_directory(st):",
     "    return None\n    directory = entry[\"target_directory\"]\n    st = _lstat(directory)\n    if not _is_plain_directory(st):",
     "tests/app_rc3/test_rc3_repro_probes.py::test_b03_clean_incomplete_does_not_follow_a_junction"),
    ("M07", "B03 标记已核验拒绝可续传记录", "src/fc2_organizer_app/journal.py",
     "    if run_is_active(path):\n        return False",
     "    if False:\n        return False",
     "tests/app_rc3/test_rc3_repro_probes.py::test_b03_a_finished_incomplete_journal_of_another_running_process_is_not_marked_reviewed"),
    ("M08", "B03 多实例锁", "src/fc2_organizer_app/locks.py",
     "            if not _try_lock(handle):",
     "            if False and not _try_lock(handle):",
     "tests/app_rc3/test_rc3_rescrape.py::test_c_rescrape_is_mutually_exclusive_with_another_writer"),
    ("M09", "C 重刮只创建不存在的文件", "src/fc2_organizer_app/rescrape.py",
     "            materialize_artifact(request)\n            outcome.written.append(request.target_path)",
     "            open(request.target_path, 'wb').write(request.content)\n            outcome.written.append(request.target_path)",
     "tests/app_rc3/test_rc3_rescrape.py::test_c03_a_file_created_after_the_scan_is_never_overwritten"),
    ("M10", "C 重刷 NFO 不覆盖", "src/fc2_organizer_app/rescrape.py",
     "            outcome.candidate = _write_candidate(nfo_request.target_path, nfo_request.content)",
     "            open(nfo_request.target_path, 'wb').write(nfo_request.content)\n"
     "            outcome.candidate = _write_candidate(nfo_request.target_path, nfo_request.content)",
     "tests/app_rc3/test_rc3_rescrape.py::test_c03_refresh_never_overwrites_the_nfo_and_writes_a_candidate"),
    ("M11", "E04 CSV 公式转义", "src/fc2_organizer_app/report.py",
     "    if isinstance(value, str) and value.startswith(_FORMULA_PREFIX):",
     "    if False and isinstance(value, str) and value.startswith(_FORMULA_PREFIX):",
     "tests/app_rc3/test_rc3_repro_probes.py::test_e04_csv_cells_from_sources_cannot_become_formulas"),
    ("M12", "F03 多番号文件不执行", "src/fc2_organizer_app/workflow.py",
     "        excluded = set(round_.path_too_long) | set(round_.number_conflicts)",
     "        excluded = set(round_.path_too_long)",
     "tests/app_rc3/test_rc3_f_items.py::test_f03_a_file_name_with_two_different_numbers_is_blocked_and_not_moved"),
    ("M13", "B04 图片下载失败不算成功", "src/fc2_organizer_app/report.py",
     "            return (\"PARTIAL\" if bad or download_failed else \"SUCCESS\"), gaps",
     "            return (\"PARTIAL\" if bad else \"SUCCESS\"), gaps",
     "tests/app_rc3/test_rc3_status.py::test_b04_download_failure_of_an_offered_image_is_partial"),
]


def _copy(target: Path) -> None:
    for name in ("src", "tests", "adapters"):
        shutil.copytree(ROOT / name, target / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copyfile(ROOT / "pyproject.toml", target / "pyproject.toml")


def _pytest(cwd: Path, selector: str) -> tuple[int, str]:
    env = {**os.environ, "PYTHONUTF8": "1"}
    completed = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", selector],
                               cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    tail = [line for line in completed.stdout.splitlines() if line.strip()][-1:]
    return completed.returncode, tail[0] if tail else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    rows = []
    with tempfile.TemporaryDirectory(prefix="ffcc-mut-") as tmp:
        base = Path(tmp) / "tree"
        _copy(base)
        for mid, gate, rel, old, new, selector in MUTATIONS:
            path = base / rel
            original = path.read_text(encoding="utf-8")
            assert original.count(old) == 1, f"{mid}: anchor not unique ({original.count(old)})"
            green, green_tail = _pytest(base, selector)
            path.write_text(original.replace(old, new), encoding="utf-8")
            try:
                red, red_tail = _pytest(base, selector)
            finally:
                path.write_text(original, encoding="utf-8")
            row = {"id": mid, "gate": gate, "file": rel, "test": selector, "correct_exit": green,
                   "correct": green_tail, "mutated_exit": red, "mutated": red_tail,
                   "verdict": "PASS" if green == 0 and red != 0 else "FAIL", "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
            rows.append(row)
            print(f"{mid} {row['verdict']:<4} {gate}: correct={green_tail!r} mutated={red_tail!r}", flush=True)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    failed = [r["id"] for r in rows if r["verdict"] != "PASS"]
    print(f"{len(rows) - len(failed)}/{len(rows)} red twins effective" + (f"; ineffective: {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
