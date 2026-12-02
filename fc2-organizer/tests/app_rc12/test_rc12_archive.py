"""rc12（rc11 审计 P1-2 / P2-1 / P2-3 / P2-4 / P3，F3 / F4 / F6 / F7 / F9 / F10）：``_FFCC`` 归档目录与报告。"""

from __future__ import annotations

import asyncio
import csv
import os
import stat
from pathlib import Path

import pytest

from fc2_organizer_app import archive, archiving, cli
from fc2_organizer_app.archive import ArchiveLog, ArchiveLogError, undo_archive
from fc2_organizer_app.engines import RetryingEngine
from fc2_organizer_app.report import export_report, preview_rows, result_rows
from fc2_organizer_app.rescrape import scan_library
from fc2_organizer_app.workflow import OrganizerSession, executable_count

from app_rc11._media import mp4_bytes, write_sheets
from app_rc3.test_rc3_cli import _answers, _wire
from app_v1._support import Lab, success_film


def _organize(lab: Lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            run = await session.execute(round_)
            session.abandon()
            return round_, rows, run
    return lab.run(scenario())


# ---------------------------------------------------------------- F3 / TC-07

def test_tc07_nested_ffcc_folders_are_never_scanned(tmp_path):
    root = tmp_path / "NEST"
    for relative in ("A/_FFCC/重复/FC2-4569231/FC2-PPV-4569231.mp4", "A/_FFCC/待确认/FC2-4586523/ad.mp4",
                     "B/_ffcc/x/FC2-PPV-4000002.mp4", "C/FC2-PPV-4000003.mp4"):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mp4_bytes(1800, 1280, 720, pad=len(relative)))
    found = [Path(item.source_path).name for item in OrganizerSession.scan(str(root)).items]
    assert found == ["FC2-PPV-4000003.mp4"]
    assert OrganizerSession.scan(str(root / "A" / "_FFCC")).items == ()      # 直接扫描归档目录本身也不整理


def test_tc07_rescrape_skips_nested_ffcc_folders(tmp_path):
    root = tmp_path / "LIB"
    for relative in ("FC2-4000004/FC2-4000004.mp4", "old/_FFCC/重复/FC2-4000005/FC2-4000005.mp4"):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mp4_bytes(1800, 1280, 720, pad=len(relative)))
    numbers = [e.number for e in scan_library(str(root)).entries]
    assert numbers == ["FC2-4000004"]


# ---------------------------------------------------------------- F4 / TC-08 / TC-09

def _residue_lab(tmp_path, extra: dict[str, bytes]) -> Lab:
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4300101 t/FC2-PPV-4300101.mp4", "FC2-4300101")])
    for relative, content in {"movie.nfo": b"<movie/>", "folder.jpg": b"\xff\xd8jpg", "backdrop.jpg": b"\xff\xd8b",
                              "extrafanart/fanart1.jpg": b"\xff\xd8e", **extra}.items():
        lab.write(f"FC2-PPV-4300101 t/{relative}", content)
    return lab


def test_tc08_a_folder_left_with_player_files_and_extrafanart_is_archived_as_residue(tmp_path):
    lab = _residue_lab(tmp_path, {})
    _organize(lab)
    assert not (lab.src / "FC2-PPV-4300101 t").exists()
    tree = lab.tree(lab.src)
    base = "_FFCC/已处理残留/FC2-4300101/FC2-PPV-4300101 t/"
    assert {base + n for n in ("movie.nfo", "extrafanart/fanart1.jpg")} <= set(tree)
    # folder.jpg / backdrop.jpg 随影片进了媒体库（rc7 旁边图片规则：改名为 <番号>-poster / -fanart）
    library = lab.tree(lab.library)
    assert "FC2-4300101/FC2-4300101-poster.jpg" in library and "FC2-4300101/FC2-4300101-fanart.jpg" in library


def test_standard_player_names_are_residue_without_a_number():
    numbers = {"4300101"}
    for name in ("folder.jpg", "backdrop.jpg", "landscape.jpg", "poster.jpg", "fanart.jpg", "thumb.jpg", "banner.jpg",
                 "movie.nfo", "FOLDER.JPG"):
        assert archiving._is_residue(name, numbers), name
    assert not archiving._is_residue("cover.jpg", numbers)                    # 不带番号、也不是标准文件名的图片
    assert not archiving._is_residue("FC2-PPV-4999999.jpg", numbers)          # 别的番号
    assert not archiving._is_residue("movie.srt", numbers)


@pytest.mark.parametrize("extra", [{"other.srt": b"1\n"}, {"notes.zip": b"PK"}, {"FC2-PPV-4999999.nfo": b"<movie/>"},
                                   {"sub/x.jpg": b"\xff\xd8"}, {"extrafanart/readme.txt": b"x"}])
def test_tc09_a_folder_with_anything_else_is_left_alone(tmp_path, extra):
    lab = _residue_lab(tmp_path, extra)
    _organize(lab)
    assert (lab.src / "FC2-PPV-4300101 t" / "movie.nfo").is_file()
    assert not any("已处理残留" in p for p in lab.tree(lab.src))


def test_residue_no_longer_requires_every_output_to_be_moved(tmp_path, monkeypatch):
    """rc11 要求这部作品的每个产出都是 moved；rc12 只看目录里还有没有影片 / 别的东西。"""
    from fc2_organizer_app.companions import CompanionStatus
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4300102 t/FC2-PPV-4300102.mp4", "FC2-4300102")])
    lab.write("FC2-PPV-4300102 t/FC2-PPV-4300102.nfo", b"<movie/>")
    round_, _rows, run = _organize(lab)
    assert not (lab.src / "FC2-PPV-4300102 t").exists()
    assert any(p.startswith("_FFCC/已处理残留/FC2-4300102/") for p in lab.tree(lab.src))
    assert CompanionStatus.MOVED  # 类型存在（rc11 的条件已删除）


# ---------------------------------------------------------------- F6 / TC-10

def test_tc10_cli_archives_when_only_held_items_exist(tmp_path, monkeypatch, capsys):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4586523 t/promo.mp4", "FC2-4586523")])
    (lab.src / "FC2-PPV-4586523 t" / "promo.mp4").write_bytes(mp4_bytes(60, 1280, 720, pad=500))
    (lab.src / "FC2-PPV-4586523 t" / "promo2.mp4").write_bytes(mp4_bytes(45, 1280, 720, pad=700))
    _wire(monkeypatch, lab)
    prompts = _answers(monkeypatch, "y")
    code = cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library)])
    out = capsys.readouterr().out
    assert "待确认" in prompts[0] and code == 1
    tree = lab.tree(lab.src)
    assert "_FFCC/待确认/FC2-4586523/promo.mp4" in tree and "_FFCC/待确认/FC2-4586523/promo2.mp4" in tree
    (log,) = [p for p in tree if p.startswith("_FFCC/记录-")]
    rows = list(csv.reader(open(lab.src / log, encoding="utf-8-sig")))
    assert sum(1 for r in rows if r[5] == "moved") == 2 and "已移进 _FFCC：2 项" in out
    assert lab.tree(lab.library) == []


# ---------------------------------------------------------------- F7 / TC-11

def _read_only(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("时间,类别,原路径,新路径,原因,结果,说明\n", encoding="utf-8-sig")
    os.chmod(path, stat.S_IREAD)


def test_tc11_an_unwritable_log_moves_nothing_and_raises(tmp_path):
    root = tmp_path / "src"
    (root / "d").mkdir(parents=True)
    video = root / "d" / "a.mp4"
    video.write_bytes(b"x")
    _read_only(root / "_FFCC" / "记录-ro.csv")
    log = ArchiveLog(str(root), stamp="ro")
    try:
        with pytest.raises(ArchiveLogError):
            log.move(str(video), "duplicate", "FC2-1", "测试")
        assert video.is_file() and log.error
        with pytest.raises(ArchiveLogError):          # 之后的每一步都直接拒绝
            log.move(str(video), "duplicate", "FC2-1", "测试")
    finally:
        os.chmod(root / "_FFCC" / "记录-ro.csv", stat.S_IWRITE | stat.S_IREAD)
    assert not (root / "_FFCC" / "重复").exists()


def test_tc11_full_run_with_an_unwritable_log_reports_the_error_and_moves_nothing(tmp_path, monkeypatch, capsys):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4300103 t/promo.mp4", "FC2-4300103")])
    (lab.src / "FC2-PPV-4300103 t" / "promo.mp4").write_bytes(mp4_bytes(60, 1280, 720, pad=500))
    _read_only(lab.src / "_FFCC" / "记录-ro.csv")
    monkeypatch.setattr(archiving, "ArchiveLog", lambda root, stamp=None: ArchiveLog(root, stamp="ro"))
    _wire(monkeypatch, lab)
    _answers(monkeypatch, "y")
    try:
        code = cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library)])
    finally:
        os.chmod(lab.src / "_FFCC" / "记录-ro.csv", stat.S_IWRITE | stat.S_IREAD)
    err = capsys.readouterr().err
    assert code == 2 and "写不进去" in err and "归档已停止" in err
    assert (lab.src / "FC2-PPV-4300103 t" / "promo.mp4").is_file()


def test_tc11_a_successful_run_whose_archive_log_fails_exits_with_2(tmp_path, monkeypatch, capsys):
    """整理本身成功，但归档记录写不进去：副本不移动，退出码 2（不是 0），错误输出说明。"""
    lab = Lab(tmp_path, [success_film("a", "a/FC2-PPV-4300107.mp4", "FC2-4300107")])
    copy = lab.src / "b" / "FC2-PPV-4300107.mp4"
    copy.parent.mkdir(parents=True)
    copy.write_bytes((lab.src / "a" / "FC2-PPV-4300107.mp4").read_bytes())
    _read_only(lab.src / "_FFCC" / "记录-ro.csv")
    monkeypatch.setattr(archiving, "ArchiveLog", lambda root, stamp=None: ArchiveLog(root, stamp="ro"))
    _wire(monkeypatch, lab)
    try:
        code = cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library), "--yes"])
    finally:
        os.chmod(lab.src / "_FFCC" / "记录-ro.csv", stat.S_IWRITE | stat.S_IREAD)
    err = capsys.readouterr().err
    assert code == 2 and "写不进去" in err
    assert copy.is_file() and "FC2-4300107/FC2-4300107.mp4" in lab.tree(lab.library)


def test_tc11_interrupted_after_the_rename_can_still_be_undone(tmp_path, monkeypatch):
    """改名之后、写结果行之前中断：只有“pending”行，undo 仍按磁盘实际情况还原。"""
    root = tmp_path / "src"
    (root / "d").mkdir(parents=True)
    video = root / "d" / "a.mp4"
    video.write_bytes(b"film")
    log = ArchiveLog(str(root), stamp="cut")
    real = log._append_csv
    calls = []

    def flaky(record):
        calls.append(record.status)
        if record.status == "moved":
            raise ArchiveLogError("磁盘满")
        real(record)
    monkeypatch.setattr(log, "_append_csv", flaky)
    with pytest.raises(ArchiveLogError):
        log.move(str(video), "duplicate", "FC2-1", "测试")
    assert calls == ["pending", "moved"] and not video.exists()
    assert dict(undo_archive(log.csv_path)) == {str(video): "已还原"} and video.read_bytes() == b"film"


def test_undo_skips_a_pending_step_that_never_moved(tmp_path):
    root = tmp_path / "src"
    (root / "d").mkdir(parents=True)
    video = root / "d" / "a.mp4"
    video.write_bytes(b"film")
    log = ArchiveLog(str(root), stamp="p")
    log._append_csv(archive.ArchiveRecord("duplicate", str(video), str(root / "_FFCC" / "重复" / "a.mp4"), "r", "pending"))
    results = dict(undo_archive(log.csv_path))
    assert "没有移动" in results[str(video)] and video.is_file()


# ---------------------------------------------------------------- F9：副本自己一行

def test_duplicate_copies_have_their_own_rows_in_exported_reports(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "a/FC2-PPV-4300104 big.mp4", "FC2-4300104")])
    big = lab.src / "a" / "FC2-PPV-4300104 big.mp4"
    big.write_bytes(mp4_bytes(1100, 1920, 1080, pad=5000))
    small = lab.src / "b" / "FC2-PPV-4300104 small.mp4"
    small.parent.mkdir(parents=True)
    small.write_bytes(mp4_bytes(1100, 1280, 720, pad=3000))
    write_sheets(big, 3, frames=110)
    write_sheets(small, 3, frames=110, scale=0.8, quality=45)
    round_, rows, run = _organize(lab)
    _json, csv_path = export_report(result_rows(run), lab.home / "reports", label="result")
    text = Path(csv_path).read_text(encoding="utf-8-sig")
    assert "FC2-PPV-4300104 small.mp4" in text and "重复副本" in text
    side = [r for r in result_rows(run) if r.source_path.endswith("small.mp4")]
    assert side and side[0].status_code == "DUPLICATE" and "已归档" in side[0].destination


def test_side_rows_do_not_change_the_summary_counts(tmp_path):
    from fc2_organizer_app.report import status_counts
    lab = Lab(tmp_path, [success_film("a", "a/FC2-PPV-4300105.mp4", "FC2-4300105")])
    copy = lab.src / "b" / "FC2-PPV-4300105.mp4"
    copy.parent.mkdir(parents=True)
    copy.write_bytes((lab.src / "a" / "FC2-PPV-4300105.mp4").read_bytes())
    _round, _rows, run = _organize(lab)
    counts = status_counts(result_rows(run))
    assert counts["SUCCESS"] == 1 and sum(counts.values()) == 1


# ---------------------------------------------------------------- F10：网络 / 限流波动时自动重试一次

class _Status:
    def __init__(self, status):
        self.status = status


class _Result:
    def __init__(self, ok: bool, status=None):
        from fc2_metadata_core.models.source_result import SourceStatus
        self.metadata = object() if ok else None
        self.source_results = (_Status(status or SourceStatus.NETWORK_ERROR),)


class _Flaky:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def aggregate(self, number):
        self.calls += 1
        return self.outcomes.pop(0)


def test_a_timeout_then_success_is_retried_once_after_a_delay():
    slept = []

    async def sleep(seconds):
        slept.append(seconds)
    inner = _Flaky([_Result(False), _Result(True)])
    engine = RetryingEngine(inner, delay=15.0, sleep=sleep)
    result = asyncio.run(engine.aggregate("FC2-1"))
    assert result.metadata is not None and inner.calls == 2 and slept == [15.0] and engine.retried == {"FC2-1": True}


def test_not_found_everywhere_is_not_retried():
    from fc2_metadata_core.models.source_result import SourceStatus
    inner = _Flaky([_Result(False, SourceStatus.NOT_FOUND)])
    engine = RetryingEngine(inner, delay=0.0)
    assert asyncio.run(engine.aggregate("FC2-2")).metadata is None and inner.calls == 1 and engine.retried == {}


def test_a_second_failure_keeps_the_first_result_and_is_reported():
    from fc2_organizer_app.report import _retry_text

    async def sleep(_seconds):
        return None
    first = _Result(False)
    engine = RetryingEngine(_Flaky([first, _Result(False)]), sleep=sleep)
    assert asyncio.run(engine.aggregate("FC2-3")) is first and engine.retried == {"FC2-3": False}

    class Holder:
        metadata_retries = {"FC2-3": False, "FC2-4": True}
    assert "重试后成功" in _retry_text(Holder, "FC2-4") and "仍未取得" in _retry_text(Holder, "FC2-3")
    assert _retry_text(Holder, "FC2-5") == ""


def test_the_preview_report_says_retried_and_succeeded(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4300106.mp4", "FC2-4300106")])

    async def scenario():
        async with lab.session() as session:
            session._bundle.retries = {"FC2-4300106": True}
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return preview_rows(round_), executable_count(round_)
    rows, runnable = lab.run(scenario())
    assert runnable == 1 and "自动重试后成功" in rows[0].gaps
