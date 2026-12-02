"""rc11 的小项：B6（文件名与文件夹名番号不一致的提醒）、B7（库里 FC2-PPV-xxxx 目录也算已有作品目录）、
C4（rescrape 认得 <名>-poster.jpg）、C5（--utf8-output / --log-file）。"""

from __future__ import annotations

import io
import sys

from fc2_organizer_app import cli
from fc2_organizer_app.rescrape import scan_library
from fc2_organizer_app.report import preview_rows
from fc2_organizer_app.workflow import library_work_directories

from app_v1._support import Lab, success_film


def test_a_number_mismatch_between_file_and_folder_is_warned_about(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4400002 other/FC2-PPV-4400001.mp4", "FC2-4400001")])

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            return await session.preview(discovery.items, discovery=discovery)
    (row,) = preview_rows(lab.run(scenario()))
    assert "与所在文件夹名里的番号" in row.gaps and "4400002" in row.gaps and "4400001" in row.gaps


def test_matching_or_missing_folder_numbers_give_no_warning(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4400003 t/FC2-PPV-4400003.mp4", "FC2-4400003"),
                         success_film("b", "misc/FC2-PPV-4400004.mp4", "FC2-4400004")])

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            return await session.preview(discovery.items, discovery=discovery)
    assert all("文件夹名里的番号" not in row.gaps for row in preview_rows(lab.run(scenario())))


def test_library_directories_named_fc2_ppv_are_recognised_as_existing_works(tmp_path):
    for name in ("FC2-4400010 a", "FC2-PPV-4400011 b", "FC2PPV-4400012", "FC2 PPV 4400013 d", "not a work"):
        (tmp_path / name).mkdir()
    found = library_work_directories(str(tmp_path))
    assert set(found) == {"FC2-4400010", "FC2-4400011", "FC2-4400012", "FC2-4400013"}


def test_rescrape_counts_the_renamed_images_next_to_the_video_as_present(tmp_path):
    work = tmp_path / "FC2-4400020 title"
    work.mkdir()
    (work / "FC2-4400020 title.mp4").write_bytes(b"v")
    (work / "FC2-4400020 title-poster.jpg").write_bytes(b"p")
    (work / "FC2-4400020 title-fanart.jpg").write_bytes(b"f")
    (entry,) = scan_library(str(tmp_path)).entries
    assert "poster" not in entry.missing and "fanart" not in entry.missing and "thumb" in entry.missing


def test_log_file_receives_utf8_output_and_the_console_is_restored(tmp_path, monkeypatch, capsys):
    log = tmp_path / "out.log"
    args = cli.build_parser().parse_args(["--log-file", str(log), "--utf8-output", "config"])
    handle = cli._apply_output_options(args)
    original = sys.stdout
    try:
        print("標題 ♡ テスト")
    finally:
        handle.close()
    assert "標題 ♡ テスト" in log.read_text(encoding="utf-8")
    assert isinstance(original, cli._Tee)


def test_undo_archive_command_restores_files(tmp_path, capsys):
    from fc2_organizer_app.archive import ArchiveLog
    root = tmp_path / "src"
    (root / "d").mkdir(parents=True)
    video = root / "d" / "a.mp4"
    video.write_bytes(b"x")
    log = ArchiveLog(str(root), stamp="u1")
    log.move(str(video), "duplicate", "FC2-1", "测试")
    assert not video.exists()
    assert cli.main(["--home", str(tmp_path / "home"), "undo-archive", log.csv_path]) == 0
    assert video.read_bytes() == b"x" and "已还原" in capsys.readouterr().out
