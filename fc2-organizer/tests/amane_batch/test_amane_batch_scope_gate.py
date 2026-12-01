"""V-SCOPE（原合同 §5.2 / §5.4 第 7 条 / §19；R6.1 §9；E6-01 / E6-18）：P6 自有范围门。"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FROZEN_BASE = "4189b9552d26b3cc5273e0ac09e46e5a3759121d"
PREFIX = "fc2-organizer/"
AUTHORIZED_TEST_COMMITS = {"21a088a", "6b24d3c",   # EL-003..005（R6.1 §9）与 HG-1（R6.3 §5）
                           "3dc3c11", "90f7392"}  # FFCC-RC3 F01：EL-021 ① / ② 的 test-only 修复（合同授权，EL-052）
AUTHORIZED_TEST_FILES = {
    "tests/unit/discovery/test_discovery_models.py", "tests/unit/discovery/test_discovery_basic.py",
    "tests/unit/execution/test_execution_seal.py", "tests/unit/execution/test_execution_manifest.py",
    "tests/unit/http/test_httpx_transport_decode_c3.py", "tests/amane_compat/test_amane_compat_scope_gate.py",
    "tests/amane_compat/test_amane_compat_evidence_reconciliation.py",
    "tests/amane_adapter/test_amane_missing_core.py",   # FFCC-RC3 F01：EL-021 ②（合同授权，EL-052）
}
ALLOWED = (
    r"src/fc2_amane_batch/.+", r"src/fc2_organizer_app/.+", r"tests/amane_batch/.+", r"tests/app_v1/.+",
    r"tools/(run_amane_batch_gate|run_p6_fatal_gate|diag_image_coverage|build_v1_release|verify_v1_install)\.py",
    r"docs/specifications/PHASE6_C1_.+", r"docs/PHASE6_MASTER_PLAN\.md", r"docs/P6_C1_CONSTRUCTION_PLAN\.md",
    r"docs/P7_.+", r"docs/P8_.+", r"docs/user/.+", r"docs/review/(V1_|G0_|G1_|G2_|G3_).+", r"docs/review/g\d_.+/.+",
    r"docs/acceptance/evidence/(P6_C1_|PHASE7_|PHASE8_).+", r"ERROR_LEDGER\.md", r"LESSONS_LEARNED\.md",
    r"packaging/.+", r"README\.md",
    # FFCC-RC3（EL-052）：rc3 合同授权的新增面——应用层测试、rc3 工具、rc3 报告与证据（核心包仍为零 diff）
    r"tests/app_rc3/.+", r"tools/rc3_(mutation_check|scale_bench|gui_bench|gui_screenshots)\.py",
    r"docs/review/RC3_.+", r"docs/acceptance/evidence/RC3_EVIDENCE/.+",
    *[re.escape(name) for name in AUTHORIZED_TEST_FILES],
)
ZERO_DIFF = (
    r"src/fc2_metadata_core/.+", r"src/fc2_organizer/.+", r"adapters/amane/.+", r"pyproject\.toml",
    r"docs/PROJECT_GOVERNANCE_ACCELERATION\.md", r"CLAUDE\.md",
    r"docs/specifications/(?!PHASE6_C1_).+", r"docs/review/(?!V1_|G\d_|g\d_|RC3_).+",
    r"docs/acceptance/evidence/(?!P6_C1_|PHASE7_|PHASE8_|RC3_EVIDENCE/).+",
)


def git(*args: str) -> str:
    completed = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8")
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def changed() -> list[str]:
    names = [n for n in git("diff", "--name-only", f"{FROZEN_BASE}..HEAD").splitlines() if n.strip()]
    return [n[len(PREFIX):] if n.startswith(PREFIX) else n for n in names]


def test_every_change_since_the_frozen_base_is_on_the_p6_allow_list():
    outside = [n for n in changed() if not any(re.fullmatch(p, n) for p in ALLOWED)]
    assert outside == []


def test_closed_scopes_have_zero_diff():
    touched = [n for n in changed() if any(re.fullmatch(p, n) for p in ZERO_DIFF)]
    assert touched == []


def test_existing_tools_are_unchanged():
    base_tools = {n for n in git("ls-tree", "--name-only", f"{FROZEN_BASE}", f"{PREFIX}tools/").splitlines()}
    touched = [n for n in changed() if n.startswith("tools/") and f"{PREFIX}{n}" in base_tools]
    assert touched == []


def test_closed_tests_changed_only_in_the_authorised_commits():
    for name in AUTHORIZED_TEST_FILES:
        commits = {line[:7] for line in git("log", "--format=%H", f"{FROZEN_BASE}..HEAD", "--", f"{PREFIX}{name}").splitlines()}
        assert commits <= AUTHORIZED_TEST_COMMITS, (name, commits)
    other_tests = [n for n in changed() if n.startswith("tests/") and not re.match(r"tests/(amane_batch|app_v1|app_rc3)/", n)]
    assert set(other_tests) <= AUTHORIZED_TEST_FILES


def test_no_control_characters_in_changed_text_files():
    bad = []
    for name in changed():
        path = ROOT / name
        if path.is_file() and path.suffix in {".py", ".md", ".json", ".toml"}:
            if re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", path.read_bytes()):
                bad.append(name)
    assert bad == []


def test_phase6_never_executes_filesystem_organization():
    forbidden = {"execute", "execute_filesystem", "preview_retry", "merge_retry", "materialize", "rename", "unlink",
                 "rmtree", "mkdir"}
    hits = []
    for path in (ROOT / "src" / "fc2_amane_batch").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr in forbidden:
                hits.append(f"{path.name}:{node.lineno}:{node.attr}")
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(
                    ("fc2_organizer.execution", "fc2_organizer.materialization", "fc2_organizer.nfo",
                     "fc2_organizer.publication")):
                hits.append(f"{path.name}:{node.lineno}:import {node.module}")
    assert hits == []


def test_closed_packages_never_import_the_p6_package():
    hits = []
    for package in ("fc2_metadata_core", "fc2_organizer"):
        for path in (ROOT / "src" / package).rglob("*.py"):
            if "fc2_amane_batch" in path.read_text(encoding="utf-8"):
                hits.append(str(path.relative_to(ROOT)))
    assert hits == []


def test_el052_rc3_extension_does_not_open_closed_scopes():
    """EL-052 红孪生：rc3 的扩展只接受 rc3 的新增面；核心包、其它 CLOSED 测试与其它报告仍被拒绝。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("tests/app_rc3/test_x.py", "tools/rc3_scale_bench.py", "docs/review/RC3_ACCEPTANCE_REPORT.md",
                 "docs/acceptance/evidence/RC3_EVIDENCE/x.jsonl"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_organizer/execution/transfer.py", "src/fc2_metadata_core/normalize/fc2_number.py",
                 "adapters/amane/shim/plugin.py", "pyproject.toml", "docs/review/P5_C2_HANDOFF.md",
                 "docs/acceptance/evidence/P5_C2_COMPATIBILITY_MATRIX.json"):
        assert zero(name), name
    for name in ("tests/unit/execution/test_execution_executor.py", "tools/rc3_anything_else.py",
                 "tools/run_amane_compat_gate.py", "docs/acceptance/evidence/RC3_OTHER.json"):
        assert not allowed(name), name
