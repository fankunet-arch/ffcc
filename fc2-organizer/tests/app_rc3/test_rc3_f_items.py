"""rc3 工作包 F：F02 发布构建器证据完整性、F03 多番号文件不移动、F04 token 的 DPAPI 保护。"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

from fc2_organizer_app import settings as settings_module
from fc2_organizer_app.settings import SettingsError, clear_token, read_token, write_token

from app_v1._support import Lab, success_film

ROOT = Path(__file__).resolve().parents[2]


def _builder():
    spec = importlib.util.spec_from_file_location("build_v1_release_under_test", ROOT / "tools" / "build_v1_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- F02 发布构建器

def _fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    evidence = repo / "docs" / "acceptance" / "evidence"
    (evidence / "PHASE8_RC1_50ID" / "nested" / "deeper").mkdir(parents=True)
    (evidence / "PHASE8_RC1_50ID" / "nested" / "deeper" / "gate.json").write_text("{}", encoding="utf-8")
    (evidence / "PHASE8_RC1_50ID" / "summary.md").write_text("ok", encoding="utf-8")
    (evidence / "RC3_EVIDENCE").mkdir()
    (evidence / "RC3_EVIDENCE" / "scenarios.jsonl").write_text("{}\n", encoding="utf-8")
    for name in ("P6_C1_V_FATAL_K1.json", "P6_C1_HOST_MATRIX.json", "PHASE8_INSTALL_CYCLE_RC2_20261130.jsonl",
                 "PHASE7_FS_SAFETY_EVIDENCE_RC2_20261130.jsonl"):
        (evidence / name).write_text("x", encoding="utf-8")
    (repo / "docs" / "review").mkdir(parents=True)
    (repo / "docs" / "review" / "G1_X.md").write_text("review", encoding="utf-8")
    return repo


def test_f02_nested_evidence_is_copied_and_verified(tmp_path):
    builder = _builder()
    repo, release = _fake_repo(tmp_path), tmp_path / "release"
    release.mkdir()
    copied = builder.copy_review_and_evidence(repo, release)
    assert "evidence/PHASE8_RC1_50ID/nested/deeper/gate.json" in copied
    assert (release / "evidence/PHASE8_RC1_50ID/nested/deeper/gate.json").is_file()
    builder.verify_release_extras(release, copied, builder.REQUIRED_EVIDENCE)     # 完整：通过


@pytest.mark.parametrize("damage", ["drop_nested", "alter_nested", "missing_required", "empty_required_dir"])
def test_f02_red_twins_incomplete_release_fails_the_build(tmp_path, damage):
    builder = _builder()
    repo, release = _fake_repo(tmp_path), tmp_path / "release"
    release.mkdir()
    copied = builder.copy_review_and_evidence(repo, release)
    target = release / "evidence/PHASE8_RC1_50ID/nested/deeper/gate.json"
    if damage == "drop_nested":
        target.unlink()
    elif damage == "alter_nested":
        target.write_text('{"tampered": 1}', encoding="utf-8")
    elif damage == "missing_required":
        (release / "evidence/P6_C1_HOST_MATRIX.json").unlink()
        copied.pop("evidence/P6_C1_HOST_MATRIX.json")
    else:
        (release / "evidence/RC3_EVIDENCE/scenarios.jsonl").unlink()
        copied.pop("evidence/RC3_EVIDENCE/scenarios.jsonl")
    with pytest.raises(SystemExit):
        builder.verify_release_extras(release, copied, builder.REQUIRED_EVIDENCE)


# ---------------------------------------------------------------- F03 多番号文件

def test_f03_a_file_name_with_two_different_numbers_is_blocked_and_not_moved(tmp_path):
    films = [success_film("two", "FC2-PPV-1400001 FC2-PPV-1400002.mp4", "FC2-1400001"),
             success_film("one", "FC2-PPV-1400003.mp4", "FC2-1400003")]
    lab = Lab(tmp_path, films)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return round_, await session.execute(round_)

    from fc2_organizer_app.report import preview_rows, result_rows
    from fc2_organizer_app.workflow import executable_count
    round_, run = lab.run(scenario())
    assert len(round_.number_conflicts) == 1 and executable_count(round_) == 1
    rows = {Path(r.source_path).name: r for r in result_rows(run)}
    blocked = rows["FC2-PPV-1400001 FC2-PPV-1400002.mp4"]
    assert blocked.status_code == "BLOCKED" and "多个不同的 FC2 番号" in blocked.reason
    assert (lab.src / "FC2-PPV-1400001 FC2-PPV-1400002.mp4").exists()          # 源文件原地不动
    assert rows["FC2-PPV-1400003.mp4"].status_code == "SUCCESS"
    assert {r.status_code for r in preview_rows(round_)} == {"BLOCKED", "READY"}


def test_f03_frozen_grammar_is_unchanged():
    from fc2_metadata_core.normalize import normalize_fc2_number
    assert normalize_fc2_number("fc2ppv 1234567.mp4").canonical is None            # OD-4 未裁决：保持冻结语法
    assert normalize_fc2_number("[广告] fc2ppv_1234567 [HD].mkv").canonical == "FC2-1234567"


# ---------------------------------------------------------------- F04 token 磁盘保护

@pytest.mark.skipif(os.name != "nt", reason="DPAPI")
def test_f04_token_is_stored_encrypted_and_round_trips(tmp_path):
    write_token("secret-TOKEN-123", tmp_path)
    stored = (tmp_path / "amane_token").read_text(encoding="ascii")
    assert stored.startswith(settings_module.DPAPI_PREFIX) and "secret-TOKEN-123" not in stored
    assert read_token(tmp_path) == "secret-TOKEN-123"
    write_token("second-token", tmp_path)                       # 更换
    assert read_token(tmp_path) == "second-token"
    clear_token(tmp_path)                                       # 清除
    assert read_token(tmp_path) is None


@pytest.mark.skipif(os.name != "nt", reason="DPAPI")
def test_f04_legacy_plaintext_token_is_migrated_on_read(tmp_path):
    (tmp_path / "amane_token").write_text("legacy-token-1", encoding="ascii")    # rc2 写出的明文
    assert read_token(tmp_path) == "legacy-token-1"
    assert (tmp_path / "amane_token").read_text(encoding="ascii").startswith(settings_module.DPAPI_PREFIX)
    assert read_token(tmp_path) == "legacy-token-1"


@pytest.mark.skipif(os.name != "nt", reason="DPAPI")
def test_f04_undecryptable_token_gives_a_clear_error(tmp_path):
    (tmp_path / "amane_token").write_text(settings_module.DPAPI_PREFIX + "AAAA", encoding="ascii")
    with pytest.raises(SettingsError, match="无法解密"):
        read_token(tmp_path)
    from fc2_organizer_app.engines import EngineError, build_engine
    from fc2_organizer_app.settings import AppSettings
    with pytest.raises(EngineError):                           # GUI 与 CLI 共用的入口：给出可读错误，不泄漏内容
        build_engine(AppSettings(metadata_mode="amane", amane_acknowledge_metadata_writes=True), tmp_path)
