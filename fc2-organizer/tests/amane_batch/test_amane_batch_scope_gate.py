"""V-SCOPE（原合同 §5.2 / §5.4 第 7 条 / §19；R6.1 §9；E6-01 / E6-18）：P6 自有范围门。"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FROZEN_BASE = "4189b9552d26b3cc5273e0ac09e46e5a3759121d"
PREFIX = "fc2-organizer/"
# 已关闭测试的授权改动：按（文件，提交）配对授权——某个提交只对它被授权修改的文件有效（R3D-06）。
AUTHORIZED_TEST_CHANGES = {
    # EL-003..005（R6.1 §9）
    ("tests/unit/discovery/test_discovery_models.py", "21a088a"),
    ("tests/unit/discovery/test_discovery_basic.py", "21a088a"),
    ("tests/unit/execution/test_execution_seal.py", "21a088a"),
    ("tests/unit/execution/test_execution_manifest.py", "21a088a"),
    ("tests/unit/http/test_httpx_transport_decode_c3.py", "21a088a"),
    # HG-1（R6.3 §5）
    ("tests/amane_compat/test_amane_compat_scope_gate.py", "6b24d3c"),
    ("tests/amane_compat/test_amane_compat_evidence_reconciliation.py", "6b24d3c"),
    # FFCC-RC3 F01：EL-021 ① / ② 的 test-only 修复（合同授权，EL-052；Owner 确认待定，见 V1_OWNER_DECISIONS OD-13）
    ("tests/amane_compat/test_amane_compat_evidence_reconciliation.py", "3dc3c11"),
    ("tests/amane_adapter/test_amane_missing_core.py", "90f7392"),
    # FFCC-RC8（Owner 2026-12-02：番号也可以只写在文件夹名里）：orchestration 的“上级目录番号永远不用”契约测试改为“文件名里没有番号时才用”；
    # 只此一个测试文件、只此一个提交（识别函数是 rc7 已授权的 orchestration/recognition.py，Phase 1 语法零改动）
    ("tests/unit/orchestration/test_orchestration_recognition.py", "e4feb32"),
}
AUTHORIZED_TEST_FILES = {name for name, _commit in AUTHORIZED_TEST_CHANGES}
# rc6：CLOSED 包 fc2_organizer 中被 Owner 授权修改的 4 个文件（逐个列出，不用通配）
RC6_CORE_FILES = (r"src/fc2_organizer/planning/policy\.py", r"src/fc2_organizer/planning/planner\.py",
                  r"src/fc2_organizer/planning/paths\.py", r"src/fc2_organizer/execution/validation\.py")
# rc7：Owner 真实文件 ``FC2PPV 4565638.mp4``（番号前缀与数字之间是空格）未被识别；识别在 CLOSED 的 orchestration 里，
# 只授权这 1 个文件（外加共享函数 ``fc2_recognition_text``；Phase 1 的语法本身——Amane 插件固定的核心——仍为零 diff）
RC7_CORE_FILES = (r"src/fc2_organizer/orchestration/recognition\.py",)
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
    # FFCC-RC4-LIVE-FIX-20261201：rc4 合同授权的新增面——应用层测试、rc4 发布门禁工具、rc4 报告与证据（核心包仍为零 diff）
    r"tests/app_rc4/.+", r"tools/rc4_(release_gate|finalize_release)\.py",
    r"docs/review/RC4_.+", r"docs/acceptance/evidence/RC4_EVIDENCE/.+",
    # rc5（Owner 2026-12-01 真实批次反馈：多分段整理、验证页识别、新增来源）：应用层测试、rc5 报告与证据
    r"tests/app_rc5/.+", r"docs/review/RC5_.+", r"docs/acceptance/evidence/RC5_EVIDENCE/.+",
    # rc6（Owner 2026-12-02：目录 / 文件名带标题、同号无后缀文件编号整理、封面）：应用层测试、rc6 报告与证据；
    # 以及 CLOSED 的 fc2_organizer 中**按文件名逐个**授权的 4 个文件（可选的“带标题名称”策略，默认关闭，旧布局与全部既有测试不变）
    r"tests/app_rc6/.+", r"docs/review/RC6_.+", r"docs/acceptance/evidence/RC6_EVIDENCE/.+",
    *RC6_CORE_FILES,
    r"tests/app_rc7/.+", r"docs/review/RC7_.+", r"docs/acceptance/evidence/RC7_EVIDENCE/.+", *RC7_CORE_FILES,
    # rc8（Owner 2026-12-02 第三批真实文件：fc3372316、无后缀 + -2、_sp）：应用层测试、rc8 报告与证据；识别文件仍是 rc7 授权的同一个；
    # 以及与发布物无关的独立小工具 tools/image_pairing（老图片配对）
    r"tests/app_rc8/.+", r"docs/review/RC8_.+", r"docs/acceptance/evidence/RC8_EVIDENCE/.+", r"tools/image_pairing/.+",
    # rc9（Owner 2026-12-02：快速缩略图不当普通图片、目录名重复番号）：应用层测试、rc9 报告与证据；核心包只改 rc6 已授权的 planning/paths.py
    r"tests/app_rc9/.+", r"docs/review/RC9_.+", r"docs/acceptance/evidence/RC9_EVIDENCE/.+",
    # rc10（Owner 2026-12-02：.trickplay 文件夹跟着影片走）：应用层测试、rc10 报告与证据；核心包零改动
    r"tests/app_rc10/.+", r"docs/review/RC10_.+", r"docs/acceptance/evidence/RC10_EVIDENCE/.+",
    # rc11（审核报告 A1–A3 / B2 / B3）：同片不同版本 / 广告 / _FFCC 归档目录 / 日文标题；应用层测试、rc11 报告与证据；核心包零改动
    r"tests/app_rc11/.+", r"docs/review/RC11_.+", r"docs/acceptance/evidence/RC11_EVIDENCE/.+",
    # rc12（rc11 审计 P1-1 / P1-2 / P2-1…P2-5 / P3，修复任务卡 F1–F10）：时间对齐比对 / 归档修复 / MKV·TS；应用层测试、rc12 报告与证据；核心包零改动
    r"tests/app_rc12/.+", r"docs/review/RC12_.+", r"docs/acceptance/evidence/RC12_EVIDENCE/.+",
    # rc13（rc12 审核 P1 R12-01，修复任务卡 G1–G8）：同号文件规则 R1–R12 / 整组待确认；应用层测试、rc13 报告与证据；核心包零改动
    r"tests/app_rc13/.+", r"docs/review/RC13_.+", r"docs/acceptance/evidence/RC13_EVIDENCE/.+",
    # FFCC-RC3-LIVE-20261201（提交 b1e80b5，只含文档）：来源可用性专项评估报告（EL-071：该提交当时未跑本门禁）
    r"docs/review/METADATA_SOURCE_ASSESSMENT_20261201\.md",
    *[re.escape(name) for name in AUTHORIZED_TEST_FILES],
)
ZERO_DIFF = (
    r"src/fc2_metadata_core/.+",
    r"src/fc2_organizer/(?!planning/(?:policy|planner|paths)\.py$|execution/validation\.py$|orchestration/recognition\.py$).+",
    r"adapters/amane/.+", r"pyproject\.toml",
    r"docs/PROJECT_GOVERNANCE_ACCELERATION\.md", r"CLAUDE\.md",
    r"docs/specifications/(?!PHASE6_C1_).+",
    r"docs/review/(?!V1_|G\d_|g\d_|RC3_|RC4_|RC5_|RC6_|RC7_|RC8_|RC9_|RC10_|RC11_|RC12_|RC13_|METADATA_SOURCE_ASSESSMENT_20261201\.md$).+",
    r"docs/acceptance/evidence/(?!P6_C1_|PHASE7_|PHASE8_|RC3_EVIDENCE/|RC4_EVIDENCE/|RC5_EVIDENCE/|RC6_EVIDENCE/|RC7_EVIDENCE/|RC8_EVIDENCE/|RC9_EVIDENCE/|RC10_EVIDENCE/|RC11_EVIDENCE/|RC12_EVIDENCE/|RC13_EVIDENCE/).+",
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


def unauthorised_commits(name: str, commits: set[str]) -> set[str]:
    """改动了已关闭测试 ``name``、却没有针对这个文件的授权的提交。"""
    return {commit for commit in commits if (name, commit) not in AUTHORIZED_TEST_CHANGES}


def test_closed_tests_changed_only_in_the_authorised_commits():
    for name in AUTHORIZED_TEST_FILES:
        commits = {line[:7] for line in git("log", "--format=%H", f"{FROZEN_BASE}..HEAD", "--", f"{PREFIX}{name}").splitlines()}
        assert unauthorised_commits(name, commits) == set(), (name, commits)
    other_tests = [n for n in changed()
                   if n.startswith("tests/") and not re.match(r"tests/(amane_batch|app_v1|app_rc3|app_rc4|app_rc5|app_rc6|app_rc7|app_rc8|app_rc9|app_rc10|app_rc11|app_rc12|app_rc13)/", n)]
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


def test_rc4_extension_does_not_open_closed_scopes():
    """rc4 红孪生：只接受 rc4 的新增面；rc4 的修复全部在应用层，核心包（含图片 / 番号 / 来源适配器）仍必须零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("tests/app_rc4/test_rc4_imaging.py", "tools/rc4_release_gate.py", "tools/rc4_finalize_release.py",
                 "docs/review/RC4_LIVE_PRODUCTION_TEST_REPORT.md", "docs/acceptance/evidence/RC4_EVIDENCE/x.json",
                 "src/fc2_organizer_app/imaging.py", "src/fc2_organizer_app/selfcheck.py"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_organizer/images/jpeg.py", "src/fc2_organizer/images/acquisition.py",
                 "src/fc2_metadata_core/sources/adapters/av123.py", "src/fc2_metadata_core/aggregation/defaults.py",
                 "src/fc2_metadata_core/normalize/fc2_number.py"):
        assert zero(name), name
    for name in ("tools/rc4_anything_else.py", "tests/unit/images/test_images_jpeg.py",
                 "docs/acceptance/evidence/RC4_OTHER.json"):
        assert not allowed(name), name


def test_rc6_core_authorisation_is_exactly_four_files_and_nothing_else():
    """rc6 红孪生：只有逐个列出的 4 个文件可以改；同一包里的其它文件（执行器、图片、材料化……）与元数据核心仍必须零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer/planning/policy.py", "src/fc2_organizer/planning/planner.py",
                 "src/fc2_organizer/planning/paths.py", "src/fc2_organizer/execution/validation.py",
                 "tests/app_rc6/test_rc6_titles.py", "docs/review/RC6_LIVE_PRODUCTION_TEST_REPORT.md",
                 "docs/acceptance/evidence/RC6_EVIDENCE/x.json"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_organizer/execution/transfer.py", "src/fc2_organizer/execution/seal.py",
                 "src/fc2_organizer/planning/models.py", "src/fc2_organizer/planning/__init__.py",
                 "src/fc2_organizer/materialization/atomic.py", "src/fc2_organizer/images/jpeg.py",
                 "src/fc2_metadata_core/normalize/fc2_number.py", "src/fc2_metadata_core/aggregation/merge.py"):
        assert zero(name) and not allowed(name), name


def test_rc7_core_authorisation_is_exactly_one_more_file_and_the_grammar_stays_frozen():
    """rc7 红孪生：只多授权 orchestration/recognition.py 一个文件；Phase 1 语法（fc2_number.py，Amane 插件固定）与同包其它文件仍零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer/orchestration/recognition.py", "tests/app_rc7/test_rc7_names.py",
                 "docs/review/RC7_LIVE_PRODUCTION_TEST_REPORT.md", "docs/acceptance/evidence/RC7_EVIDENCE/x.json"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_metadata_core/normalize/fc2_number.py", "src/fc2_organizer/orchestration/preview.py",
                 "src/fc2_organizer/orchestration/models.py", "src/fc2_organizer/discovery/scanner.py",
                 "src/fc2_organizer/execution/transfer.py"):
        assert zero(name) and not allowed(name), name


def test_r3d_06_an_authorised_commit_is_valid_only_for_its_own_file():
    """R3D-06 红孪生：授权按（文件，提交）配对——rc3 功能提交 3dc3c11 不能顺带修改其它已关闭测试。"""
    assert unauthorised_commits("tests/amane_compat/test_amane_compat_evidence_reconciliation.py", {"3dc3c11"}) == set()
    assert unauthorised_commits("tests/amane_adapter/test_amane_missing_core.py", {"3dc3c11"}) == {"3dc3c11"}
    assert unauthorised_commits("tests/unit/execution/test_execution_seal.py", {"90f7392"}) == {"90f7392"}
    assert unauthorised_commits("tests/amane_compat/test_amane_compat_scope_gate.py", {"21a088a"}) == {"21a088a"}


def test_rc9_changes_only_the_rc6_authorised_paths_file_in_the_core():
    """rc9 红孪生：标题开头重复番号的清理在 rc6 已授权的 planning/paths.py（纯函数）里；没有新增任何核心文件授权，Phase 1 语法仍零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer/planning/paths.py", "tests/app_rc9/test_rc9_names_and_sheets.py",
                 "docs/review/RC9_REVIEW.md", "docs/acceptance/evidence/RC9_EVIDENCE/x.json",
                 "tools/image_pairing/ffcc_dirty_repair.py"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_metadata_core/normalize/fc2_number.py", "src/fc2_organizer/planning/models.py",
                 "src/fc2_organizer/execution/transfer.py", "src/fc2_organizer/discovery/scanner.py"):
        assert zero(name) and not allowed(name), name


def test_rc10_changes_only_the_application_layer():
    """rc10 红孪生：``.trickplay`` 文件夹跟着影片走只改应用层（``fc2_organizer_app``）；核心包（含传输原语 ``execution/transfer.py``）零 diff，
    没有新增任何核心文件授权。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer_app/sidecar_trickplay.py", "tests/app_rc10/test_rc10_trickplay.py",
                 "docs/review/RC10_REVIEW.md", "docs/acceptance/evidence/RC10_EVIDENCE/x.json"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_organizer/execution/transfer.py", "src/fc2_organizer/execution/_fs.py",
                 "src/fc2_metadata_core/normalize/fc2_number.py"):
        assert zero(name) and not allowed(name), name


def test_rc11_changes_only_the_application_layer():
    """rc11 红孪生：同片不同版本 / 广告 / 归档目录 / 日文标题只改应用层（``fc2_organizer_app``）；核心包（含元数据聚合模型）零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer_app/dedup.py", "src/fc2_organizer_app/archive.py", "tests/app_rc11/test_rc11_title.py",
                 "docs/review/RC11_REVIEW.md", "docs/acceptance/evidence/RC11_EVIDENCE/x.json"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_metadata_core/aggregation/models.py", "src/fc2_metadata_core/models/metadata.py",
                 "src/fc2_organizer/execution/transfer.py"):
        assert zero(name) and not allowed(name), name



def test_rc12_changes_only_the_application_layer():
    """rc12 红孪生：时间对齐比对 / 归档修复 / MKV·TS 读取只改应用层（``fc2_organizer_app``）；核心包零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer_app/trickfp.py", "src/fc2_organizer_app/mediainfo.py", "tests/app_rc12/real_prints.json",
                 "docs/review/RC12_F1_CALIBRATION.md", "docs/acceptance/evidence/RC12_EVIDENCE/x.json"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_metadata_core/aggregation/models.py", "src/fc2_organizer/execution/transfer.py",
                 "src/fc2_metadata_core/models/metadata.py"):
        assert zero(name) and not allowed(name), name


def test_rc8_adds_no_new_core_file_and_the_grammar_stays_frozen():
    """rc8 红孪生：识别仍只改 rc7 授权的 orchestration/recognition.py（新增 fc3372316 的折叠）；Phase 1 语法与其它核心文件仍零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer/orchestration/recognition.py", "tests/app_rc8/test_rc8_names.py",
                 "docs/review/RC8_LIVE_PRODUCTION_TEST_REPORT.md", "docs/acceptance/evidence/RC8_EVIDENCE/x.json",
                 "tools/image_pairing/ffcc_image_pairing.py"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_metadata_core/normalize/fc2_number.py", "src/fc2_organizer/orchestration/preview.py",
                 "src/fc2_organizer/discovery/scanner.py", "src/fc2_organizer/execution/transfer.py"):
        assert zero(name) and not allowed(name), name


def test_rc13_changes_only_the_application_layer():
    """rc13 红孪生：同号文件规则 R1–R12 / 整组待确认 / _FFCC 起点说明只改应用层（``fc2_organizer_app``）；核心包零 diff。"""
    def allowed(name):
        return any(re.fullmatch(p, name) for p in ALLOWED)

    def zero(name):
        return any(re.fullmatch(p, name) for p in ZERO_DIFF)

    for name in ("src/fc2_organizer_app/dedup.py", "src/fc2_organizer_app/multipart.py", "tests/app_rc13/test_rc13_rules.py",
                 "docs/review/RC13_REVIEW.md", "docs/acceptance/evidence/RC13_EVIDENCE/x.json"):
        assert allowed(name) and not zero(name), name
    for name in ("src/fc2_metadata_core/aggregation/models.py", "src/fc2_organizer/execution/transfer.py",
                 "src/fc2_organizer/discovery/__init__.py", "docs/review/RC14_REVIEW.md"):
        assert not allowed(name), name
    for name in ("src/fc2_metadata_core/aggregation/models.py", "src/fc2_organizer/execution/transfer.py"):
        assert zero(name), name
