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
     "        if not match or (primary not in _ISO_639_1 and primary not in _ISO_639_3):\n            return False",
     "        pass",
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
    # ---- rc3 独立审核后补充（R3-01 / R3-02 / R3-04 / R3-10 修复与 R3-11 列出的机制）
    ("M14", "R3-01 已消费的预览拒绝执行", "src/fc2_organizer_app/workflow.py",
     "        \"\"\"执行（P4 同步执行器放在工作线程里）。调用方必须已经向用户展示预览并取得确认。\"\"\"\n        if round_.consumed:",
     "        \"\"\"执行（P4 同步执行器放在工作线程里）。调用方必须已经向用户展示预览并取得确认。\"\"\"\n        if False:",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_01_a_consumed_round_is_refused_before_any_journal_is_written"),
    ("M15", "R3-02 已有 extrafanart 目录视为已有", "src/fc2_organizer_app/rescrape.py",
     "            existing[\"extrafanart\"] = _exists(paths[\"extrafanart\"])",
     "            existing[\"extrafanart\"] = _nonempty_dir(paths[\"extrafanart\"])",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_02_an_empty_extrafanart_directory_does_not_make_an_item_incomplete"),
    ("M16", "R3-11 清理比对目录实际位置", "src/fc2_organizer_app/journal.py",
     "    if type(recorded) is str and os.path.normcase(os.path.realpath(directory)) != os.path.normcase(recorded):",
     "    if False:",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_11_clean_refuses_when_the_directory_now_resolves_elsewhere"),
    ("M17", "R3-11 记录目标身份", "src/fc2_organizer_app/journal.py",
     "            if identity is not None:\n                entry[\"target_identity\"] = identity",
     "            if False:\n                entry[\"target_identity\"] = identity",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_11_target_identity_is_recorded_and_used_without_a_source_identity"),
    ("M18", "R3-11 abandon 释放执行记录", "src/fc2_organizer_app/workflow.py",
     "        for path in self._journals:\n            release_active(path)",
     "        for path in self._journals:\n            pass",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_11_abandon_releases_the_sessions_journals"),
    ("M19", "R3-11 清理比对源文件身份", "src/fc2_organizer_app/journal.py",
     "        if not _source_unchanged(entry.get(\"source_identity\"), entry[\"source_path\"], entry.get(\"source_size\")):",
     "        if not _source_unchanged(None, entry[\"source_path\"], entry.get(\"source_size\")):",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_11_clean_checks_the_source_identity_not_only_its_size"),
    ("M20", "R3-11 CSV 全部公式前缀", "src/fc2_organizer_app/report.py",
     "_FORMULA_PREFIX = (\"=\", \"+\", \"-\", \"@\", \"\\t\", \"\\r\")",
     "_FORMULA_PREFIX = (\"=\",)",
     "tests/app_rc3/test_rc3_review_fixes.py"),
    ("M21", "R3-11 最长主名不在本批 → 不归属", "src/fc2_organizer_app/companions.py",
     "            owner = batch.get(os.path.normcase(owners[0]))",
     "            owner = batch.get(os.path.normcase(owners[0])) or next(iter(batch.values()))",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_11_a_longest_owner_outside_the_batch_leaves_the_subtitle_unattributed"),
    ("M22", "R3-04 恢复动作加锁", "src/fc2_organizer_app/journal.py",
     "    except BusyError:\n        return [(str(path), BUSY_TEXT)]",
     "    except BusyError:\n        return action(path)",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_04_recovery_actions_refuse_while_another_writer_holds_the_library"),
    ("M23", "R3-10 语言代码白名单", "src/fc2_organizer_app/companions.py",
     "        if not match or (primary not in _ISO_639_1 and primary not in _ISO_639_3):",
     "        if not match:",
     "tests/app_rc3/test_rc3_review_fixes.py::test_r3_10_only_real_language_codes_are_tags"),
    # ---- rc3 增量复核（R3D-01 / 03 / 04 / 05 / 06）
    ('M24', 'R3D-01 GUI：被锁拒绝的恢复不标记已核验', 'src/fc2_organizer_app/gui.py',
     '                    if refused_busy(results):',
     '                    if False:',
     'tests/app_rc3/test_rc3_delta_fixes.py::test_r3d_01_gui_does_not_mark_a_journal_whose_recovery_was_refused_by_the_lock'),
    ('M25', 'R3D-01 CLI：被锁拒绝的恢复不标记已核验', 'src/fc2_organizer_app/cli.py',
     '            if busy:',
     '            if False:',
     'tests/app_rc3/test_rc3_delta_fixes.py::test_r3d_01_cli_does_not_mark_a_journal_whose_recovery_was_refused_by_the_lock'),
    ('M26', 'R3D-03 进行中的来源测试属于应用', 'src/fc2_organizer_app/gui.py',
     '        self.testing: set[str] = app.source_testing',
     '        self.testing: set[str] = set()',
     'tests/app_rc3/test_rc3_delta_fixes.py::test_r3d_03_reopening_settings_during_a_test_does_not_send_a_second_request'),
    ('M27', 'R3D-04 字幕重试先于设置检查', 'src/fc2_organizer_app/gui.py',
     '        if self.run is not None:      # R3D-04',
     '        if self.session is not None and settings_key(self.session.settings) != settings_key(self.settings):\n            return\n        if self.run is not None:      # R3D-04',
     'tests/app_rc3/test_rc3_delta_fixes.py::test_r3d_04_subtitle_retry_is_offered_even_after_a_settings_change'),
    ('M28', 'R3D-05 输入拒绝与已执行分开说明', 'src/fc2_organizer_app/workflow.py',
     '    return CONSUMED_TEXT if isinstance(exc, OrchestrationConsumedError) else INPUT_REFUSED_TEXT',
     '    return CONSUMED_TEXT',
     'tests/app_rc3/test_rc3_delta_fixes.py::test_r3d_05_an_input_refusal_is_not_reported_as_an_already_executed_round'),
    ('M29', 'R3D-06 范围门按（文件，提交）配对授权', 'tests/amane_batch/test_amane_batch_scope_gate.py',
     '    return {commit for commit in commits if (name, commit) not in AUTHORIZED_TEST_CHANGES}',
     '    return {commit for commit in commits if commit not in {c for _n, c in AUTHORIZED_TEST_CHANGES}}',
     'tests/amane_batch/test_amane_batch_scope_gate.py::test_r3d_06_an_authorised_commit_is_valid_only_for_its_own_file'),
    # ---- rc3 确认复核（R3D2-02）
    ('M30', 'R3D2-02 测试结果显示在最近打开的对话框', 'src/fc2_organizer_app/gui.py',
     '            dialog = getattr(self.app, "settings_dialog", None) or self',
     '            dialog = self',
     'tests/app_rc3/test_rc3_delta_fixes.py::test_r3d2_02_a_reopened_settings_dialog_shows_the_running_test_and_its_result'),
    ('M31', 'R3D2-02 重开对话框显示测试进行中', 'src/fc2_organizer_app/gui.py',
     '            result = tk.StringVar(value="测试中……" if source.source_id in app.source_testing      # R3D2-02',
     '            result = tk.StringVar(value="测试中……" if False      # R3D2-02',
     'tests/app_rc3/test_rc3_delta_fixes.py::test_r3d2_02_a_reopened_settings_dialog_shows_the_running_test_and_its_result'),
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
