"""rc11（审核报告 A1 / A2 / A3 / B2）：同片不同版本、已整理过的 ``-cdN`` 来源、广告 / 样片、``_FFCC`` 归档目录。

媒体都是合成的：最小 MP4 文件头（时长 / 分辨率）+ 用固定种子低频图案拼成的 trickplay 拼图；
画面一致的两个“版本”= 同一种子、不同缩放 / 压缩质量；不同的片 = 不同种子。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fc2_organizer_app import dedup, trickfp
from fc2_organizer_app.archive import ArchiveLog, is_archive_path, undo_archive
from fc2_organizer_app.mediainfo import read_media_info
from fc2_organizer_app.multipart import analyse, trailing_info
from fc2_organizer_app.report import preview_rows, result_rows
from fc2_organizer_app.workflow import executable_count

from app_rc11._media import mp4_bytes, write_sheets
from app_v1._support import Lab, success_film


class _Item:
    def __init__(self, path):
        self.source_path = str(path)


def _video(path: Path, seconds=1800, width=1920, height=1080, pad=1000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(mp4_bytes(seconds, width, height, pad=pad))
    return path


# ---------------------------------------------------------------- mediainfo

def test_media_info_reads_duration_and_resolution(tmp_path):
    info = read_media_info(str(_video(tmp_path / "a.mp4", 123.5, 1280, 720)))
    assert info is not None and info.width == 1280 and info.height == 720 and abs(info.duration_seconds - 123.5) < 0.01


@pytest.mark.parametrize("content", [b"", b"not an mp4 at all", b"\x00\x00\x00\x08free"])
def test_media_info_returns_none_for_unreadable_files(tmp_path, content):
    path = tmp_path / "b.mp4"
    path.write_bytes(content)
    assert read_media_info(str(path)) is None


def test_media_info_ignores_other_extensions(tmp_path):
    path = tmp_path / "c.mkv"
    path.write_bytes(mp4_bytes(10, 100, 100))
    assert read_media_info(str(path)) is None


# ---------------------------------------------------------------- A2：来源文件名末尾的 -cdN

@pytest.mark.parametrize("stem,expected", [
    ("FC2-PPV-1234567 title-cd1", ("cd", 1)), ("FC2-PPV-1234567 title-cd12", ("cd", 12)), ("x part2", ("part", 2)),
    ("FC2-PPV-1234567 title", None), ("FC2-PPV-1234567 title-1", None), ("FC2-PPV-1234567 2020", None),
])
def test_trailing_info_only_recognises_keyword_suffixes(stem, expected):
    assert trailing_info(stem + ".mp4") == expected


def test_already_organised_cd_names_stay_cd_names(tmp_path):
    """审核报告 A2：``<番号> <标题>-cd1.mp4`` / ``-cd2.mp4``（上一轮整理的结果）不能被改编成 ``-1`` / ``-2``。"""
    names = ["FC2-PPV-4000001 長いタイトル-cd1.mp4", "FC2-PPV-4000001 長いタイトル-cd2.mp4"]
    # rc13：分辨率相同、时长完全一样又没有缩略图可区分的两个文件整组待确认（R8），分段给不同的时长
    items = [_Item(_video(tmp_path / "w" / n, seconds=1800 - 300 * i, pad=100 * i + 1000)) for i, n in enumerate(names)]
    (part_set,) = analyse(items).sets.values()
    assert not part_set.plain and part_set.count == 2


def test_bare_numeric_suffix_is_recognised_only_for_a_complete_1_to_n_set(tmp_path):
    complete = [_Item(_video(tmp_path / "a" / f"FC2-PPV-4000002 title-{k}.mp4", seconds=2000 - 300 * k, pad=1000 + k))
                for k in (1, 2)]
    (part_set,) = analyse(complete).sets.values()
    assert not part_set.plain
    gap = [_Item(_video(tmp_path / "b" / f"FC2-PPV-4000003 title-{k}.mp4", seconds=2000 - 300 * k, pad=1000 + k)) for k in (1, 3)]
    (part_set,) = analyse(gap).sets.values()
    assert part_set.plain                       # 不是 1..N：不能确定是分段，保持 rc6 的按先后编号


# ---------------------------------------------------------------- A1：同一部片的不同版本

def _two_versions(tmp_path, *, seed_b=1, scale=0.8):
    big = _video(tmp_path / "a" / "FC2-PPV-4100001 big.mp4", width=1920, height=1080, pad=5000)
    small = _video(tmp_path / "b" / "FC2-PPV-4100001 small.mp4", width=1280, height=720, pad=3000)
    write_sheets(big, 1)
    write_sheets(small, seed_b, scale=scale, quality=45)
    return big, small


def test_fingerprint_matches_the_same_film_in_another_encode_and_rejects_another_film(tmp_path):
    """rc12：``similarity`` 换成按时间对齐的 ``compare``（rc11 审计 P1-1）。"""
    big, small = _two_versions(tmp_path)
    other = _video(tmp_path / "c" / "other.mp4")
    write_sheets(other, 2)
    a, b, c = (trickfp.fingerprint_for(str(p)) for p in (big, small, other))
    same = trickfp.compare(a, b, duration_a=1800, duration_b=1800)
    different = trickfp.compare(a, c, duration_a=1800, duration_b=1800)
    assert same.kind == "version" and same.aligned >= 0.9 and same.deciles == 10
    assert different.kind == "segment" and not different.suspect


def test_fingerprint_without_enough_frames_is_no_verdict(tmp_path):
    video = _video(tmp_path / "x.mp4", seconds=300)
    write_sheets(video, 1, frames=30)
    other = _video(tmp_path / "y.mp4", seconds=300)
    write_sheets(other, 1, frames=30)
    relation = trickfp.compare(trickfp.fingerprint_for(str(video)), trickfp.fingerprint_for(str(other)),
                               duration_a=300, duration_b=300)
    assert relation.kind is None                 # 5 分钟去掉首尾各 3 分钟后不足以下结论


def test_same_film_two_versions_keeps_the_better_one_and_marks_the_other_a_duplicate(tmp_path):
    big, small = _two_versions(tmp_path)
    analysis = analyse([_Item(big), _Item(small)])
    assert not analysis.sets and not analysis.notes
    (kept,) = [i.source_path for i in analysis.items]
    assert kept == str(big)                                      # 分辨率更高的留下
    (side,) = analysis.sides[os.path.normcase(str(big))]
    assert side.path == str(small) and side.category == "duplicate" and "同一部片的不同版本" in side.reason


def test_different_films_with_the_same_number_remain_parts(tmp_path):
    first = _video(tmp_path / "a" / "FC2-PPV-4100002 x.mp4", pad=1111)
    second = _video(tmp_path / "b" / "FC2-PPV-4100002 y.mp4", pad=2222)
    write_sheets(first, 1)
    write_sheets(second, 2)
    analysis = analyse([_Item(first), _Item(second)])
    (part_set,) = analysis.sets.values()
    assert part_set.plain and part_set.count == 2 and not analysis.sides and not part_set.warning


def test_without_thumbnails_two_different_files_are_numbered_with_a_warning(tmp_path):
    first = _video(tmp_path / "a" / "FC2-PPV-4100003 x.mp4", pad=1111)
    second = _video(tmp_path / "b" / "FC2-PPV-4100003 y.mp4", seconds=1500, pad=2222)     # rc13：等长同分辨率会整组待确认（R8）
    (part_set,) = analyse([_Item(first), _Item(second)]).sets.values()
    assert part_set.plain and "没有可比对的缩略图" in part_set.warning


def test_a_weak_but_spread_match_is_only_warned_about(tmp_path, monkeypatch):
    """rc12：分布很广但比例偏低（suspect）只提醒。rc13（R8，取代 rc12 的期望）：两个长片分辨率不同、时长一样、缩略图没有确认
    → 整组待确认，不再按分段编号（rc12 审核 R12-01：这样的组在库里成了同一部片的两份）。"""
    big, small = _two_versions(tmp_path)
    monkeypatch.setattr(dedup, "compare", lambda a, b, **k: trickfp.Relation("segment", 0.06, 0, 100, 6, 9, 1.0, 1.0, 1.0,
                                                                             "a", True))
    analysis = analyse([_Item(big), _Item(small)])
    assert not analysis.sets
    ((category, reason),) = analysis.held.values()
    assert category == "hold" and "R8" in reason


def test_a_declared_cd_set_is_compared_but_never_deduplicated(tmp_path, monkeypatch):
    """rc12（F5）：写明分段序号的完整分段组也比较画面。rc13（G2，取代 rc12 的“只提醒”）：判为同一部片的版本、又都带分段后缀
    （旧版 FFCC 整理成的假分段）→ 整组待确认；仍然不自动删掉任何一份。"""
    items = [_Item(_video(tmp_path / f"FC2-PPV-4100004-cd{k}.mp4", pad=1000 + k)) for k in (1, 2)]
    for item in items:
        write_sheets(Path(item.source_path), 7)
    analysis = analyse(items)
    assert not analysis.sets and not any(s.category == "duplicate" for ss in analysis.sides.values() for s in ss)
    ((category, reason),) = analysis.held.values()
    assert category == "hold" and "都带分段后缀" in reason


def test_byte_identical_copies_are_hashed_once_and_collapsed(tmp_path):
    a = _video(tmp_path / "a" / "FC2-PPV-4100005.mp4")
    b = tmp_path / "b" / "FC2-PPV-4100005.mp4"
    b.parent.mkdir(parents=True)
    b.write_bytes(a.read_bytes())
    analysis = analyse([_Item(a), _Item(b)])
    (side,) = analysis.sides[os.path.normcase(str(a))]
    assert side.path == str(b) and "逐字节相同" in side.reason


# ---------------------------------------------------------------- A3：广告 / 样片

def test_short_video_without_a_number_in_its_name_is_held_as_a_suspected_ad(tmp_path):
    ad = _video(tmp_path / "FC2-PPV-4200001 title" / "promo.mp4", seconds=95)
    analysis = analyse([_Item(ad)])
    assert analysis.held[os.path.normcase(str(ad))][0] == "hold" and "疑似广告" in analysis.held[os.path.normcase(str(ad))][1]


@pytest.mark.parametrize("name,seconds", [("FC2-PPV-4200002.mp4", 95), ("promo.mp4", 600)])
def test_short_video_with_its_own_number_or_a_long_video_is_not_held(tmp_path, name, seconds):
    video = _video(tmp_path / "FC2-PPV-4200002 title" / name, seconds=seconds)
    assert not analyse([_Item(video)]).held


def test_ad_next_to_the_film_is_held_and_the_film_stays(tmp_path):
    film = _video(tmp_path / "FC2-PPV-4200003 t" / "FC2-PPV-4200003.mp4", seconds=2400)
    ad = _video(tmp_path / "FC2-PPV-4200003 t" / "ad.mp4", seconds=40)
    analysis = analyse([_Item(film), _Item(ad)])
    assert [i.source_path for i in analysis.items] == [str(film)]
    (side,) = analysis.sides[os.path.normcase(str(film))]
    assert side.path == str(ad) and side.category == "hold" and "疑似广告" in side.reason


# ---------------------------------------------------------------- 归档目录

def test_archive_moves_never_overwrites_and_can_be_undone(tmp_path):
    root = tmp_path / "src"
    (root / "d").mkdir(parents=True)
    first, second = root / "d" / "a.mp4", root / "d" / "b.mp4"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    log = ArchiveLog(str(root), stamp="t1")
    r1 = log.move(str(first), "duplicate", "FC2-1", "测试")
    (root / "_FFCC" / "重复" / "FC2-1" / "b.mp4").write_bytes(b"occupied")           # 目标已被占用
    r2 = log.move(str(second), "duplicate", "FC2-1", "测试")
    assert r1.status == r2.status == "moved" and r2.archived.endswith("b (2).mp4")
    assert (root / "_FFCC" / "重复" / "FC2-1" / "b.mp4").read_bytes() == b"occupied"
    assert (root / "_FFCC" / "重复" / "FC2-1" / "原因.txt").is_file() and Path(log.csv_path).is_file()
    results = dict(undo_archive(log.csv_path))
    assert set(results.values()) == {"已还原"} and first.read_bytes() == b"one" and second.read_bytes() == b"two"


def test_archive_refuses_paths_outside_the_source_and_links(tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"x")
    log = ArchiveLog(str(root), stamp="t2")
    assert log.move(str(outside), "hold", "k", "r").status == "skipped" and outside.is_file()
    assert is_archive_path(str(root / "_FFCC" / "x" / "y.mp4"), str(root)) and not is_archive_path(str(root / "x.mp4"), str(root))


# ---------------------------------------------------------------- 完整流程（真实 P4 链路）

def _organize(lab: Lab, *, abandon: bool = True):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            run = await session.execute(round_)
            if abandon:
                session.abandon()
            return round_, rows, run, discovery
    return lab.run(scenario())


def test_two_versions_of_one_film_end_with_one_in_the_library_and_the_other_archived(tmp_path):
    big_film = success_film("a", "a/FC2-PPV-4300001 big.mp4", "FC2-4300001")
    lab = Lab(tmp_path, [big_film])
    big = lab.src / "a" / "FC2-PPV-4300001 big.mp4"
    big.write_bytes(mp4_bytes(1800, 1920, 1080, pad=5000))
    small = _video(lab.src / "b" / "FC2-PPV-4300001 small.mp4", width=1280, height=720, pad=3000)
    write_sheets(big, 1)
    write_sheets(small, 1, scale=0.8, quality=45)
    round_, preview, run, _ = _organize(lab)
    assert executable_count(round_) == 1
    row, side = preview                                          # rc12（F9）：副本自己一行
    assert "重复" in row.destination and "small.mp4" in row.destination
    assert side.status == "重复副本" and side.source_path.endswith("small.mp4") and "整理后归档" in side.destination
    result, side_result = result_rows(run)
    assert result.status_code == "SUCCESS" and "已归档" in result.destination
    assert side_result.status_code == "DUPLICATE" and "已归档" in side_result.destination
    tree = lab.tree(lab.src)
    assert any(p.startswith("_FFCC/重复/FC2-4300001/FC2-PPV-4300001 small.mp4") for p in tree)
    assert any(p.startswith("_FFCC/重复/FC2-4300001/FC2-PPV-4300001 small.trickplay/") for p in tree)    # 缩略图跟着副本
    assert sum(1 for p in lab.tree(lab.library) if p.endswith(".mp4")) == 1
    assert not (lab.src / "b").exists()                                                                # 空目录已清理


def test_an_ad_is_not_organised_and_is_archived_for_confirmation(tmp_path):
    film = success_film("a", "FC2-PPV-4300002 t/promo.mp4", "FC2-4300002")
    lab = Lab(tmp_path, [film])
    (lab.src / "FC2-PPV-4300002 t" / "promo.mp4").write_bytes(mp4_bytes(60, 1280, 720, pad=500))
    round_, preview, run, _ = _organize(lab)
    assert executable_count(round_) == 0
    # rc13：待确认的条目单独统计（HELD），不再算作“阻塞”
    assert preview[0].status_code == "HELD" and "疑似广告" in preview[0].reason and "待确认" in preview[0].destination
    assert any(p.startswith("_FFCC/待确认/FC2-4300002/promo.mp4") for p in lab.tree(lab.src))
    assert lab.tree(lab.library) == []


def test_the_archive_is_not_scanned_again(tmp_path):
    film = success_film("a", "FC2-PPV-4300003 t/promo.mp4", "FC2-4300003")
    lab = Lab(tmp_path, [film])
    (lab.src / "FC2-PPV-4300003 t" / "promo.mp4").write_bytes(mp4_bytes(60, 1280, 720, pad=500))
    _organize(lab)
    again = lab.session().scan(str(lab.src))
    assert again.items == ()


def test_leftover_junk_of_an_organised_work_is_archived_as_residue_and_the_folder_disappears(tmp_path):
    film = success_film("a", "FC2-PPV-4300004 t/FC2-PPV-4300004.mp4", "FC2-4300004")
    lab = Lab(tmp_path, [film])
    lab.write("FC2-PPV-4300004 t/FC2-PPV-4300004.nfo", b"<movie/>")
    lab.write("FC2-PPV-4300004 t/readme.txt", b"site ad")
    _organize(lab)
    tree = lab.tree(lab.src)
    assert not (lab.src / "FC2-PPV-4300004 t").exists()
    assert any(p.startswith("_FFCC/已处理残留/FC2-4300004/FC2-PPV-4300004 t/readme.txt") for p in tree)


def test_a_folder_with_something_unknown_is_left_alone(tmp_path):
    film = success_film("a", "FC2-PPV-4300005 t/FC2-PPV-4300005.mp4", "FC2-4300005")
    lab = Lab(tmp_path, [film])
    lab.write("FC2-PPV-4300005 t/notes.zip", b"PK")
    _organize(lab)
    assert (lab.src / "FC2-PPV-4300005 t" / "notes.zip").is_file()
    assert not (lab.src / "_FFCC").exists()


def test_two_different_films_with_one_number_are_numbered_and_each_keeps_its_own_trickplay_folder(tmp_path):
    """审核报告 A1 的反面：画面不同的两个文件是真分段 → ``-1`` / ``-2``，各自的 .trickplay 文件夹跟着改名（短路径，实际移动）。"""
    lab = Lab(tmp_path, [success_film("a", "d/FC2-PPV-4300006 first.mp4", "FC2-4300006")])
    first = lab.src / "d" / "FC2-PPV-4300006 first.mp4"
    first.write_bytes(mp4_bytes(1500, 1280, 720, pad=1111))
    second = _video(lab.src / "e" / "FC2-PPV-4300006 second.mp4", seconds=1400, pad=2222)
    write_sheets(first, 21)
    write_sheets(second, 22)
    round_, preview, run, _ = _organize(lab)
    assert executable_count(round_) == 1 and preview[0].status_code == "READY"
    work = lab.library / "FC2-4300006"
    assert sorted(p.name for p in work.glob("*.mp4")) == ["FC2-4300006-1.mp4", "FC2-4300006-2.mp4"]
    assert (work / "FC2-4300006-1.trickplay" / "320 - 10x10" / "0.jpg").is_file()
    assert (work / "FC2-4300006-2.trickplay" / "320 - 10x10" / "0.jpg").is_file()
    assert not (lab.src / "_FFCC").exists() or not any("重复" in p for p in lab.tree(lab.src))
