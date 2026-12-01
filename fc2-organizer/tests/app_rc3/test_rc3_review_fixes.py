"""rc3 独立审核（RC3_INDEPENDENT_REVIEW.md）发现的回归测试：R3-01..R3-13，以及 R3-11 列出的未受守护的机制。"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest

from fc2_organizer_app import journal as journal_module
from fc2_organizer_app.companions import UNATTRIBUTED_OUTSIDE, find_companions, scan_companions
from fc2_organizer_app.engines import EngineError
from fc2_organizer_app.journal import EntryState, RunJournal, clean_incomplete, pending_runs, verify_run
from fc2_organizer_app.locks import BusyError, directory_lock
from fc2_organizer_app.report import ReportRow, export_report, preview_rows, result_rows, status_counts
from fc2_organizer_app.rescrape import scan_library
from fc2_organizer_app.workflow import WorkflowError

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_v1.test_app_interruption import _crashed, _journal
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump


def _fail_then_ok(film):
    table = dict(film.scripts)
    return with_outcomes(film, {sid: (fail_outcome("NOT_FOUND"), *table[sid]) for sid in table})


def _organize(lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return round_, await session.execute(round_)
    return lab.run(scenario())


# ---------------------------------------------------------------- R3-01

def test_r3_01_a_consumed_round_is_refused_before_any_journal_is_written(tmp_path):
    lab = Lab(tmp_path, [_fail_then_ok(success_film("a", "FC2-PPV-2200001.mp4", "FC2-2200001"))])

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            await session.skip_execution(round_)
            with pytest.raises(WorkflowError, match="已经执行过或已用于重试"):
                await session.execute(round_)
            with pytest.raises(WorkflowError):
                await session.skip_execution(round_)

    lab.run(scenario())
    assert not (lab.home / "journal").exists() or list((lab.home / "journal").glob("run-*.json")) == []


def test_r3_01_failed_preview_stage_retry_returns_to_a_retryable_result(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [_fail_then_ok(success_film("a", "FC2-PPV-2200002.mp4", "FC2-2200002"))])
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)

    async def broken(self, run, scope=None):
        raise EngineError("测试：重试时来源不可用")

    try:
        app.on_preview()
        pump(root, app)
        monkeypatch.setattr(gui.OrganizerSession, "preview_retry", broken)
        app.on_retry()
        pump(root, app)
        assert app.run is not None and app.round is None
        assert not enabled(app, "organize") and enabled(app, "retry")
        assert list((lab.home / "journal").glob("run-*.json")) == [] if (lab.home / "journal").exists() else True
    finally:
        close(root, app)


# ---------------------------------------------------------------- R3-02

def test_r3_02_an_empty_extrafanart_directory_does_not_make_an_item_incomplete(tmp_path):
    film = success_film("x", "FC2-PPV-2200011.mp4", "FC2-2200011",
                        images={"poster": (), "fanart": (), "thumb": (), "extra": ()})
    lab = Lab(tmp_path, [film])
    _organize(lab)
    directory = lab.library / "FC2-2200011"
    (directory / "extrafanart").mkdir(exist_ok=True)       # P4 / 用户留下的空目录
    [entry] = scan_library(str(lab.library)).entries
    assert entry.existing["extrafanart"] is True and "extrafanart" not in entry.missing


# ---------------------------------------------------------------- R3-03 / R3-04

@pytest.mark.skipif(os.name != "nt", reason="junction")
def test_r3_03_a_junction_alias_of_a_locked_library_is_also_locked(tmp_path):
    library = tmp_path / "library"
    library.mkdir()
    alias = tmp_path / "alias"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(library)], check=True, capture_output=True)
    with directory_lock(str(library)):
        with pytest.raises(BusyError):
            with directory_lock(str(alias)):
                pass


def test_r3_04_recovery_actions_refuse_while_another_writer_holds_the_library(tmp_path):
    path, entry = _journal(tmp_path, media=False, temp=True)
    with directory_lock(str(tmp_path / "lib")):
        results = clean_incomplete(path)
    assert "正在写入该媒体库" in results[0][1]
    assert Path(entry["target_directory"]).exists()                    # 什么都没删


# ---------------------------------------------------------------- R3-05

def test_r3_05_one_damaged_journal_does_not_stop_the_recovery_of_others(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "lab", [success_film("a", "FC2-PPV-2200021.mp4", "FC2-2200021")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    try:
        bad = lab.home / "journal" / "run-20260101-000000-0000000a.json"
        good, entry = _journal(tmp_path, media=True, nfo=True, sub_moved=False)
        # 把有效记录放进应用的配置目录
        (lab.home / "journal").mkdir(parents=True, exist_ok=True)
        moved = lab.home / "journal" / good.name
        os.replace(good, moved)
        bad.write_text("[]", encoding="utf-8")
        app.on_verify()
        sub = Path(entry["companions"][0]["target"])
        assert sub.exists(), "有效记录的字幕没有被补完"
        assert bad.with_name(bad.name + ".unreadable").exists()          # 损坏的记录改名保留
        assert json.loads(moved.read_text(encoding="utf-8"))["state"] == "reviewed"
    finally:
        close(root, app)


# ---------------------------------------------------------------- R3-06

def test_r3_06_a_running_source_test_is_not_started_twice(tmp_path, monkeypatch):
    import asyncio
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2200031.mp4", "FC2-2200031")])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    calls = []

    async def slow(settings, source_id, **kw):
        from fc2_organizer_app.engines import SourceTestResult
        calls.append(source_id)
        await asyncio.sleep(0.5)
        return SourceTestResult(source_id, "ok", "success", time.time(), 500.0)

    monkeypatch.setattr(gui, "run_source_test", slow)
    try:
        dialog = gui.SettingsDialog(app)
        dialog.test(["av123"])
        dialog.test(["av123"])
        dialog.top.destroy()                                            # 测试中关闭对话框
        deadline = time.monotonic() + 5
        from fc2_organizer_app.engines import load_source_tests
        while "av123" not in load_source_tests(lab.home) and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        assert calls == ["av123"] and "av123" in load_source_tests(lab.home)
    finally:
        close(root, app)


# ---------------------------------------------------------------- R3-07 / R3-08

def test_r3_07_08_preview_counts_ready_and_results_keep_subtitle_notes(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2200041.mp4", "FC2-2200041")])
    lab.write("FC2-PPV-2200041.Other Film.srt", b"s")                 # 标记无法识别 → 不归属
    round_, run = _organize(lab)
    assert status_counts(preview_rows(round_)).get("READY") == 1
    [row] = result_rows(run)
    assert row.status_code == "SUCCESS" and "同目录字幕未归属" in row.gaps and "Other Film" in row.gaps


# ---------------------------------------------------------------- R3-09

def test_r3_09_retry_after_a_settings_change_is_refused(tmp_path, monkeypatch):
    film = with_outcomes(success_film("a", "FC2-PPV-2200051.mp4", "FC2-2200051"),
                         {s: (fail_outcome("NOT_FOUND"),) for s in ("fc2db_net", "javdb", "av123")})
    ok = success_film("b", "FC2-PPV-2200052.mp4", "FC2-2200052")
    lab = Lab(tmp_path, [film, ok])
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        app.on_organize()
        pump(root, app)
        assert enabled(app, "retry")
        app.settings = replace(app.settings, sources=tuple(replace(s, enabled=(not s.enabled) if s.source_id == "javdb" else s.enabled)
                                                           for s in app.settings.sources))
        app.on_retry()
        assert not app.busy and any("设置已改变" in t for k, t in dialogs.log if k == "showwarning")
    finally:
        close(root, app)


def test_r3_09_changing_paths_during_a_retry_preview_restores_the_result(tmp_path, monkeypatch):
    films = [_fail_then_ok(success_film("a", "FC2-PPV-2200061.mp4", "FC2-2200061")),
             success_film("b", "FC2-PPV-2200062.mp4", "FC2-2200062")]
    lab = Lab(tmp_path, films)
    other = tmp_path / "other"
    other.mkdir()
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        app.on_organize()
        pump(root, app)
        executed = app.run
        app.on_retry()
        pump(root, app)
        assert app.round is not None and app.base_run is executed
        app.library_var.set(str(other))
        assert app.run is executed and app.round is None             # 回到之前的结果，没有丢弃
    finally:
        close(root, app)


# ---------------------------------------------------------------- R3-10

def test_r3_10_only_real_language_codes_are_tags(tmp_path):
    d = tmp_path / "dl"
    d.mkdir()
    (d / "FC2-PPV-2200071.mp4").write_bytes(b"v")
    for name in ("FC2-PPV-2200071.cut.srt", "FC2-PPV-2200071.bak.srt", "FC2-PPV-2200071.eng.srt",
                 "FC2-PPV-2200071.zh-Hans.ass", "FC2-PPV-2200071.chs.forced.srt"):
        (d / name).write_bytes(b"s")
    found, _ = find_companions([str(d / "FC2-PPV-2200071.mp4")])
    names = sorted(Path(p).name for p, _s in found[str(d / "FC2-PPV-2200071.mp4")])
    assert names == ["FC2-PPV-2200071.chs.forced.srt", "FC2-PPV-2200071.eng.srt", "FC2-PPV-2200071.zh-Hans.ass"]


# ---------------------------------------------------------------- R3-11：此前没有测试守护的机制

def test_r3_11_clean_refuses_when_the_directory_now_resolves_elsewhere(tmp_path):
    path, entry = _journal(tmp_path, media=False, temp=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["target_real"] = str(tmp_path / "somewhere-else" / "FC2-1")
    path.write_text(json.dumps(data), encoding="utf-8")
    results = clean_incomplete(path)
    assert "实际位置" in results[0][1] and Path(entry["target_directory"]).exists()


def test_r3_11_target_identity_is_recorded_and_used_without_a_source_identity(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2200081.mp4", "FC2-2200081")])
    _round, run = _organize(lab)
    path = Path(run.journal_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    entry = data["entries"][0]
    assert entry["target_identity"]["size"] == os.path.getsize(entry["target_media_path"])
    entry["source_identity"] = None                                   # 等同跨盘：只剩目标身份可比对
    data["state"] = "started"
    path.write_text(json.dumps(data), encoding="utf-8")
    _crashed(path)
    target = Path(entry["target_media_path"])
    size = target.stat().st_size
    target.unlink()
    target.write_bytes(b"Z" * size)
    assert {v.state for v in verify_run(path)} == {EntryState.TARGET_REPLACED}


def test_r3_11_abandon_releases_the_sessions_journals(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2200091.mp4", "FC2-2200091")])
    lab.write("FC2-PPV-2200091.srt", b"s")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            [plan] = round_.companions[0]
            Path(plan.source_path).write_bytes(b"edited")              # 字幕未完成 → finished_incomplete
            run = await session.execute(round_)
            before = pending_runs(lab.home)
            session.abandon()
            return run, before, pending_runs(lab.home)

    run, before, after = lab.run(scenario())
    assert before == [] and after == [Path(run.journal_path)]


def test_r3_11_clean_checks_the_source_identity_not_only_its_size(tmp_path):
    path, entry = _journal(tmp_path, media=False, temp=True)
    source = Path(entry["source_path"])
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["source_identity"] = journal_module.file_identity(str(source))
    path.write_text(json.dumps(data), encoding="utf-8")
    source.unlink()
    source.write_bytes(b"y" * 10)                                      # 同大小的另一个文件
    results = clean_incomplete(path)
    assert "不一致" in results[0][1] and Path(entry["target_directory"]).exists()


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_r3_11_every_formula_prefix_is_escaped(tmp_path, prefix):
    row = ReportRow(index=0, source_path="C:\\a.mp4", number="FC2-1", status="成功", reason="", target_media_path="",
                    title=prefix + "SUM(A1)", field_sources="", subtitles="", warnings="", retryable="")
    _json, csv_path = export_report([row], tmp_path, label="r")
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[1][rows[0].index("标题")] == "'" + prefix + "SUM(A1)"


def test_r3_11_a_longest_owner_outside_the_batch_leaves_the_subtitle_unattributed(tmp_path):
    d = tmp_path / "dl"
    d.mkdir()
    (d / "FC2-PPV-2200101.mp4").write_bytes(b"v")
    (d / "FC2-PPV-2200101.zh.mp4").write_bytes(b"v")                  # 主名更长、但不在本批
    (d / "FC2-PPV-2200101.zh.srt").write_bytes(b"s")
    scan = scan_companions([str(d / "FC2-PPV-2200101.mp4")])
    assert scan.found[str(d / "FC2-PPV-2200101.mp4")] == []
    assert (str(d / "FC2-PPV-2200101.zh.srt"), UNATTRIBUTED_OUTSIDE) in scan.unattributed


# ---------------------------------------------------------------- R3-12 / R3-13

def test_r3_12_rescrape_refuses_when_the_directory_changed_after_the_scan(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-2200111.mp4", "FC2-2200111")])
    _organize(lab)
    (lab.library / "FC2-2200111" / "poster.jpg").unlink()
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    try:
        window = gui.RescrapeWindow(app)
        window.dir_var.set(str(lab.library))
        window.on_scan()
        deadline = time.monotonic() + 10
        while window.future is not None and time.monotonic() < deadline:
            root.update()
        window.dir_var.set(str(tmp_path))
        window.on_run(False)
        assert window.future is None and any("目录已改变" in t for k, t in dialogs.log if k == "showwarning")
        assert not (lab.library / "FC2-2200111" / "poster.jpg").exists()
        window.close()
    finally:
        close(root, app)


def test_r3_13_cancelling_a_later_batch_keeps_the_earlier_failure_code(tmp_path, monkeypatch, capsys):
    from fc2_organizer_app import cli
    from fc2_organizer_app.settings import AppSettings, save_settings
    from app_rc3.test_rc3_cli import _answers, _wire
    bad = with_outcomes(success_film("a", "FC2-PPV-2200121.mp4", "FC2-2200121", images={}),
                        {s: (fail_outcome("NOT_FOUND"),) for s in ("fc2db_net", "javdb", "av123")})
    films = [bad, success_film("b", "FC2-PPV-2200122.mp4", "FC2-2200122", images={}),
             success_film("c", "FC2-PPV-2200123.mp4", "FC2-2200123", images={})]
    lab = Lab(tmp_path, films)
    save_settings(replace(AppSettings(), preview_batch_size=2), lab.home)
    _wire(monkeypatch, lab)
    _answers(monkeypatch, "y", "n", "n")       # 第 1 批确认整理；不重试；第 2 批取消
    code = cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library)])
    assert code == 2
