"""rc3 工作包 A：对 rc2 代码的复现探针。每个测试断言**正确**行为；在 rc2（f4b1524）上失败即证明缺陷真实存在。

编号对应 ERROR_LEDGER 的 EL-028 起（见 docs/review/RC3_FUNCTIONAL_REVIEW.md）。
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fc2_organizer_app.journal import RunJournal, clean_incomplete, mark_reviewed, pending_runs, verify_run, EntryState
from fc2_organizer_app.report import ReportRow, export_report

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump


def _all_fail(film):
    return with_outcomes(film, {sid: (fail_outcome("NOT_FOUND"),) for sid in ("fc2db_net", "javdb", "av123")})


# ---------------------------------------------------------------- B01 预览与执行一致性（GUI）

def test_b01_failed_new_preview_must_not_leave_the_old_preview_executable(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1000001.mp4", "FC2-1000001")])
    other = tmp_path / "library2"
    other.mkdir()
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    flags = install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert enabled(app, "organize")
        app.library_var.set(str(other))
        flags["on"] = True
        app.on_preview()
        pump(root, app)
        assert not enabled(app, "organize"), "新预览失败后，旧预览仍可执行"
    finally:
        close(root, app)


def test_b01_failed_re_preview_of_the_same_directories_drops_the_old_preview(tmp_path, monkeypatch):
    # 红孪生 M02 揭示：上一个探针同时改了目录，目录绑定掩盖了“新一轮开始前丢弃旧预览”。这里目录与配置都不变。
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1000001.mp4", "FC2-1000001")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    flags = install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert enabled(app, "organize")
        flags["on"] = True
        app.on_preview()
        pump(root, app)
        assert app.round is None and not enabled(app, "organize"), "同目录重新预览失败后，旧预览仍可执行"
    finally:
        close(root, app)


def test_b01_changing_the_library_after_preview_invalidates_it(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1000001.mp4", "FC2-1000001")])
    other = tmp_path / "library2"
    other.mkdir()
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert enabled(app, "organize")
        app.library_var.set(str(other))
        root.update()
        assert not enabled(app, "organize"), "界面显示新目录时，仍可按旧预览整理到旧目录"
    finally:
        close(root, app)


def test_b05_first_round_without_any_ready_item_still_offers_retry(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [_all_fail(success_film("a", "FC2-PPV-1000001.mp4", "FC2-1000001"))])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        assert not enabled(app, "organize")
        assert enabled(app, "retry"), "第一轮全部未取得元数据时没有任何失败重试入口"
    finally:
        close(root, app)


def test_e03_metadata_phase_has_a_stop_button(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1000001.mp4", "FC2-1000001")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.busy = True
        app.phase = "metadata"
        app._update_buttons()
        assert enabled(app, "stop"), "获取元数据阶段只能通过关闭窗口停止"
    finally:
        app.busy = False
        close(root, app)


# ---------------------------------------------------------------- B02 字幕归属

def test_b02_subtitle_of_a_sibling_video_outside_the_batch_is_not_attributed(tmp_path):
    from fc2_organizer_app.companions import find_companions
    d = tmp_path / "dl"
    d.mkdir()
    (d / "FC2-PPV-1000001.mp4").write_bytes(b"v")
    (d / "FC2-PPV-1000001.rmvb").write_bytes(b"v")   # 未被扫描（扩展名不在默认列表）的同名视频
    (d / "FC2-PPV-1000001.srt").write_bytes(b"s")
    found, ambiguous = find_companions([str(d / "FC2-PPV-1000001.mp4")])
    assert found[str(d / "FC2-PPV-1000001.mp4")] == [], "字幕被判给批内视频，而目录中还有同名的其它视频"


def test_b02_retry_subset_does_not_make_an_ambiguous_subtitle_unique(tmp_path):
    from fc2_organizer_app.companions import find_companions
    d = tmp_path / "dl"
    d.mkdir()
    for name in ("abc.mp4", "abc.mkv", "abc.srt"):
        (d / name).write_bytes(b"x")
    _found, ambiguous = find_companions([str(d / "abc.mp4"), str(d / "abc.mkv")])
    assert ambiguous == [str(d / "abc.srt")]
    found, ambiguous = find_companions([str(d / "abc.mkv")])   # 重试轮只含其中一个
    assert found[str(d / "abc.mkv")] == [] and ambiguous == [str(d / "abc.srt")]


def test_b02_an_unrecognised_tag_is_not_treated_as_a_language_marker(tmp_path):
    from fc2_organizer_app.companions import find_companions
    d = tmp_path / "dl"
    d.mkdir()
    (d / "FC2-PPV-1000001.mp4").write_bytes(b"v")
    (d / "FC2-PPV-1000001.Some Other Film.srt").write_bytes(b"s")
    (d / "FC2-PPV-1000001.zh-CN.srt").write_bytes(b"s")
    found, _ambiguous = find_companions([str(d / "FC2-PPV-1000001.mp4")])
    names = [Path(p).name for p, _s in found[str(d / "FC2-PPV-1000001.mp4")]]
    assert names == ["FC2-PPV-1000001.zh-CN.srt"]


# ---------------------------------------------------------------- B03 日志与核验

def _journal(home: Path, entries, *, owner_pid=None, owner_created=None, state="started") -> Path:
    journal = RunJournal(home, entries, library_root=str(home), label="probe")
    data = json.loads(journal.path.read_text(encoding="utf-8"))
    if owner_pid is not None:
        data["owner_pid"], data["owner_created"] = owner_pid, owner_created
    data["state"] = state
    journal.path.write_text(json.dumps(data), encoding="utf-8")
    return journal.path


def test_b03_a_journal_of_this_process_whose_run_was_abandoned_can_still_be_verified(tmp_path):
    home = tmp_path / "home"
    src = tmp_path / "src.mp4"
    src.write_bytes(b"12345")
    target_dir = tmp_path / "lib" / "FC2-1"
    target_dir.mkdir(parents=True)
    entry = {"index": 0, "source_path": str(src), "source_size": 5, "target_directory": str(target_dir),
             "target_media_path": str(target_dir / "FC2-1.mp4"), "artifacts": [], "companions": []}
    journal = RunJournal(home, [entry], library_root=str(tmp_path / "lib"), label="probe")
    journal.finish({}, incomplete=True)
    assert pending_runs(home) == []          # 仍可在会话内续传：不列出
    # 会话放弃了该结果（重新扫描 / 预览；rc3 起由 OrganizerSession.abandon() 释放）之后，GUI 承诺它会出现在核验中
    from fc2_organizer_app import journal as journal_module
    if hasattr(journal_module, "release_active"):
        journal_module.release_active(journal.path)
    assert pending_runs(home) == [journal.path], "本进程放弃的未完成记录在本次运行中永远无法核验"
    assert "已删除本软件" in clean_incomplete(journal.path)[0][1]


def test_b03_corrupt_journal_shapes_do_not_crash_listing_or_verification(tmp_path):
    home = tmp_path / "home"
    (home / "journal").mkdir(parents=True)
    bad_list = home / "journal" / "run-20260101-000000-00000001.json"
    bad_list.write_text("[]", encoding="utf-8")
    bad_entry = home / "journal" / "run-20260101-000000-00000002.json"
    bad_entry.write_text(json.dumps({"state": "started", "owner_pid": 0, "entries": [{"source_path": 1}, "x"]}),
                         encoding="utf-8")
    pending = pending_runs(home)
    assert set(pending) == {bad_list, bad_entry}
    for path in pending:
        try:
            verify_run(path)
        except (OSError, ValueError):
            pass   # 约定：无法读取 → OSError / ValueError，界面据此显示“文件损坏”


def test_b03_a_finished_incomplete_journal_of_another_running_process_is_not_marked_reviewed(tmp_path):
    from fc2_organizer_app.journal import _process_identity
    home = tmp_path / "home"
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        time.sleep(0.3)
        created = _process_identity(child.pid)[1]
        path = _journal(home, [], owner_pid=child.pid, owner_created=created, state="finished_incomplete")
        mark_reviewed(path)
        assert json.loads(path.read_text(encoding="utf-8"))["state"] == "finished_incomplete", \
            "另一个仍在运行的窗口可续传的记录被标记为已核验"
    finally:
        child.kill()


def test_b03_same_size_replacement_of_the_target_is_not_reported_completed(tmp_path):
    home = tmp_path / "home"
    src = tmp_path / "src.mp4"
    target_dir = tmp_path / "lib" / "FC2-1"
    target_dir.mkdir(parents=True)
    target = target_dir / "FC2-1.mp4"
    src.write_bytes(b"ORIGINAL")
    entry = {"index": 0, "source_path": str(src), "source_size": 8, "target_directory": str(target_dir),
             "target_media_path": str(target), "artifacts": [], "companions": []}
    from fc2_organizer_app import journal as journal_module
    if hasattr(journal_module, "file_identity"):   # rc3 起执行日志记录源文件身份
        entry["source_identity"] = journal_module.file_identity(str(src))
    legacy = dict(entry, source_identity=None)
    path = _journal(home, [entry], owner_pid=0)
    os.replace(src, target)               # 整理完成（同卷改名）
    [verified] = verify_run(path)
    assert verified.state is EntryState.COMPLETED                      # 正确的那个文件：已完成
    target.unlink()
    target.write_bytes(b"REPLACED")       # 被其它软件替换为同大小文件
    states = {v.state for v in verify_run(path)}
    assert EntryState.COMPLETED not in states, "同大小替换后仍报告为已完成"
    # 旧日志（没有身份记录）只能按大小核对：必须明确标注，而不是静默报告“已完成”
    legacy_path = _journal(home, [legacy], owner_pid=0)
    [old] = verify_run(legacy_path)
    assert old.identity_checked is False and "只能按大小" in old.guidance


@pytest.mark.skipif(os.name != "nt", reason="Windows junction")
def test_b03_clean_incomplete_does_not_follow_a_junction(tmp_path):
    home = tmp_path / "home"
    src = tmp_path / "src.mp4"
    src.write_bytes(b"12345")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    other_temp = elsewhere / (".fc2tmp-" + "a" * 32 + ".part")
    other_temp.write_bytes(b"another instance is writing")
    target_dir = tmp_path / "lib" / "FC2-1"
    target_dir.parent.mkdir(parents=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(target_dir), str(elsewhere)], check=True,
                   capture_output=True)
    entry = {"index": 0, "source_path": str(src), "source_size": 5, "target_directory": str(target_dir),
             "target_media_path": str(target_dir / "FC2-1.mp4"), "artifacts": [], "companions": []}
    path = _journal(home, [entry], owner_pid=0)
    clean_incomplete(path)
    assert other_temp.exists(), "清理沿 junction 删除了另一位置的临时文件"


# ---------------------------------------------------------------- E04 报告

def _row(title="t"):
    return ReportRow(index=0, source_path="C:\\a.mp4", number="FC2-1", status="成功", reason="", target_media_path="",
                     title=title, field_sources="", subtitles="", warnings="", retryable="")


def test_e04_two_exports_in_the_same_second_do_not_overwrite_each_other(tmp_path):
    first = export_report([_row("first")], tmp_path, label="r")
    second = export_report([_row("second")], tmp_path, label="r")
    assert first[0] != second[0], "同秒两次导出写到同一文件（旧报告被静默覆盖）"


def test_e04_csv_cells_from_sources_cannot_become_formulas(tmp_path):
    _json, csv_path = export_report([_row('=HYPERLINK("http://x","y")')], tmp_path, label="r")
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    title = rows[1][rows[0].index("标题")]          # 按表头定位（列顺序变化不会让断言落到空列上而“假绿”）
    assert title.endswith('HYPERLINK("http://x","y")'), title
    assert not title.startswith("="), "来自外部来源的标题以 = 开头写入 CSV，Excel 会当作公式"
