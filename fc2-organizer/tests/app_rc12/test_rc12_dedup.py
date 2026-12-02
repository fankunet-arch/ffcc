"""rc12（rc11 审计 P1-1 / P2-2 / P2-5，F1 / F2 / F5 / F8）：按时间对齐的画面比对与同号文件的处理。

TC-01 … TC-06、TC-13 用审计镜像上的**真实指纹**（``real_prints.json``，见 ``_real``）；阈值的校准数据也写在这里（F1 校准表）。"""

from __future__ import annotations

import itertools
import os
from pathlib import Path

import pytest

from fc2_organizer_app import dedup, trickfp
from fc2_organizer_app.multipart import analyse
from fc2_organizer_app.report import preview_rows, result_rows
from fc2_organizer_app.workflow import executable_count

from app_rc11._media import mp4_bytes, write_sheets
from app_rc12._real import fingerprint, groups, materialize
from app_v1._support import Lab, success_film


class _Item:
    def __init__(self, path):
        self.source_path = str(path)


def _analyse(tmp_path, monkeypatch, number):
    paths = materialize(tmp_path / "src", number, monkeypatch, dedup)
    return paths, analyse([_Item(p) for p in paths])


def _relation(number: str, a: int, b: int) -> trickfp.Relation:
    files = groups()[number]["files"]
    return trickfp.compare(fingerprint(files[a]), fingerprint(files[b]),
                           duration_a=files[a]["duration"], duration_b=files[b]["duration"])


def _pairs(number: str):
    files = groups()[number]["files"]
    for a, b in itertools.combinations(range(len(files)), 2):
        if files[a]["print"] and files[b]["print"]:
            yield a, b, _relation(number, a, b)


# ---------------------------------------------------------------- F1 校准表（真实样本）

VERSIONS = ["4569231", "4595448", "4591784", "4592756", "4588964", "4597473"]
PART_VS_FULL = ["4588403", "4569514", "4592316", "4591062", "4586357", "4586837", "4588324", "4590692", "4590972",
                "4592312", "4593313", "4593518", "4594742", "4595444", "4595480", "4597160", "4597479", "4598677"]
REAL_PARTS = ["4570572", "4569407", "4535193", "4568698", "4569422", "4592313"]


@pytest.mark.parametrize("number", VERSIONS)
def test_calibration_true_versions_are_versions(number):
    """真版本：时长比 0.967–1.00、一致的格分布在 10 个十分位、一致比例 13–39%（4588964 的一份缩略图只生成到 6000 秒，按原始格序号对齐）。"""
    (relation,) = [r for _a, _b, r in _pairs(number)]
    assert relation.kind == "version"
    assert relation.duration_ratio >= 0.96 and relation.deciles == 10 and relation.aligned >= 0.13


@pytest.mark.parametrize("number", PART_VS_FULL)
def test_calibration_a_part_is_never_a_version_of_the_full_film(number):
    """分段对完整版：时长比 0.14–0.94 → ``contained``（一份是另一份的一部分），绝不是 ``version``；
    唯一例外 4591021 的 -1（5730 秒）与完整版（5835 秒）时长比 0.98，按规则是 version，由“能单独成片优先”保留完整版（见 TC-05）。"""
    relations = [r for _a, _b, r in _pairs(number)]
    assert any(r.kind == "contained" for r in relations)
    assert not any(r.kind == "version" for r in relations)
    for r in relations:
        if r.kind == "contained":
            assert r.duration_ratio < trickfp.VERSION_DURATION_RATIO and r.cover_short >= 0.8 and r.deciles >= 7


def test_calibration_4591021_part_one_is_nearly_the_whole_film():
    kinds = {(a, b): r.kind for a, b, r in _pairs("4591021")}
    files = [f["name"] for f in groups()["4591021"]["files"]]
    assert kinds[(files.index("FC2-PPV-4591021.mp4"), files.index("FC2PPV-4591021-1.mp4"))] == "version"


@pytest.mark.parametrize("number", REAL_PARTS)
def test_calibration_real_parts_match_only_in_a_few_deciles(number):
    """真分段之间：最多 4 个十分位有一致（片头 / 片尾、固定机位），全部是 ``segment``、不提醒；太短的分段（去掉首尾不足 5 分钟）不下结论。"""
    for _a, _b, relation in _pairs(number):
        assert relation.kind in ("segment", None) and not relation.suspect and relation.deciles <= 4


def test_calibration_weak_but_spread_matches_are_only_suspects():
    """4588428（10%、10 个十分位）、4595758（4%、9 个十分位）、4601993（10%、7 个十分位、时长比 0.53）：只提醒。"""
    for number in ("4588428", "4595758", "4601993"):
        relations = [r for _a, _b, r in _pairs(number)]
        assert any(r.suspect for r in relations) and not any(r.kind in ("version", "contained") for r in relations)


def test_calibration_old_fake_parts_show_containment():
    """4534438：cd5（约 8950 秒）包含 cd1 / cd2 / cd3（一致 94% / 56% / 70%）——rc6–rc10 留下的假分段。"""
    kinds = [r.kind for _a, _b, r in _pairs("4534438")]
    assert kinds.count("contained") == 3


def test_identical_thumbnails_are_versions_and_different_films_are_segments(tmp_path):
    a = tmp_path / "a.mp4"
    b = tmp_path / "b.mp4"
    c = tmp_path / "c.mp4"
    for path, seed in ((a, 1), (b, 1), (c, 2)):
        path.write_bytes(mp4_bytes(1100, 1280, 720))
        write_sheets(path, seed, frames=110, quality=60 if path == b else 80)
    fa, fb, fc = (trickfp.fingerprint_for(str(p)) for p in (a, b, c))
    assert trickfp.compare(fa, fb, duration_a=1100, duration_b=1100).kind == "version"
    assert trickfp.compare(fa, fc, duration_a=1100, duration_b=1100).kind == "segment"


def test_a_part_cut_out_of_a_film_is_contained_not_a_version(tmp_path):
    """合成：完整版 200 格（2000 秒），分段是其中第 40–140 格（1000 秒）。"""
    full = tmp_path / "full.mp4"
    full.write_bytes(mp4_bytes(2000, 1280, 720))
    write_sheets(full, 5, frames=200)
    whole = trickfp.fingerprint_for(str(full))
    part = trickfp.Fingerprint(tuple((i - 40, h) for i, h in whole.frames if 40 <= i < 140), 100, 100)
    relation = trickfp.compare(whole, part, duration_a=2000, duration_b=1000)
    assert relation.kind == "contained" and relation.offset == -40 and relation.shorter == "b"


# ---------------------------------------------------------------- TC-01 … TC-06、TC-13（真实指纹 + 分组规则）

@pytest.mark.parametrize("number", VERSIONS)
def test_tc01_true_versions_keep_one_and_mark_the_other_a_duplicate(tmp_path, monkeypatch, number):
    paths, analysis = _analyse(tmp_path, monkeypatch, number)
    (kept,) = [i.source_path for i in analysis.items]
    (sides,) = analysis.sides.values()
    (side,) = sides
    assert side.category == "duplicate" and side.path != kept and "同一部片的不同版本" in side.reason
    assert not analysis.sets


def test_tc01_4569231_keeps_the_1080p_copy(tmp_path, monkeypatch):
    paths, analysis = _analyse(tmp_path, monkeypatch, "4569231")
    (kept,) = [Path(i.source_path).name for i in analysis.items]
    assert kept == "fc2-4569231.mp4"                         # 4324 秒 1920×1080；另一份 4440 秒 1280×720 进重复


def test_tc02_full_film_and_its_two_parts_are_all_organised_and_nothing_is_archived(tmp_path, monkeypatch):
    paths, analysis = _analyse(tmp_path, monkeypatch, "4588403")
    assert not analysis.sides and not analysis.held
    (part_set,) = analysis.sets.values()
    assert part_set.plain and Path(part_set.members[0]).name == "FC2-PPV-4588403.mp4"   # 完整版排在第一个（-1）
    assert part_set.count == 3 and "包含在" in part_set.warning and "没有归档任何文件" in part_set.warning


def test_tc03_the_library_keeps_the_complete_film_and_the_second_half(tmp_path, monkeypatch):
    paths, analysis = _analyse(tmp_path, monkeypatch, "4592316")
    assert not analysis.sides
    (part_set,) = analysis.sets.values()
    names = {Path(p).name for p in part_set.members}
    assert names == {"FC2PPV-4592316-0.mp4", "FC2PPV-4592316-1.mp4", "FC2PPV-4592316-2.mp4", "FC2PPV-4592316-3.mp4"}


def test_tc04_full_film_with_five_parts_archives_nothing(tmp_path, monkeypatch):
    paths, analysis = _analyse(tmp_path, monkeypatch, "4591062")
    assert not analysis.sides
    (part_set,) = analysis.sets.values()
    assert part_set.count == 6 and Path(part_set.members[0]).name == "FC2-PPV-4591062.mp4"


TC05 = ["4586357", "4586837", "4588324", "4590692", "4590972", "4591021", "4592312", "4593313", "4593518", "4594742",
        "4595444", "4595480", "4597160", "4597479", "4598677"]


@pytest.mark.parametrize("number", TC05)
def test_tc05_the_complete_single_file_never_goes_to_duplicates(tmp_path, monkeypatch, number):
    paths, analysis = _analyse(tmp_path, monkeypatch, number)
    standalone = [p for p in paths if dedup.standalone(str(p))]
    full = max(standalone, key=lambda p: groups()[number]["files"][[q.name for q in paths].index(p.name)]["duration"] or 0)
    archived = {os.path.normcase(s.path) for sides in analysis.sides.values() for s in sides}
    assert os.path.normcase(str(full)) not in archived
    kept = {os.path.normcase(i.source_path) for i in analysis.items}
    members = {os.path.normcase(m) for s in analysis.sets.values() for m in s.members}
    assert os.path.normcase(str(full)) in kept | members


@pytest.mark.parametrize("number,count", [("4570572", 7), ("4569407", 4), ("4535193", 3), ("4568698", 3), ("4569422", 2)])
def test_tc06_real_parts_are_organised_as_cd_parts_with_nothing_archived(tmp_path, monkeypatch, number, count):
    paths, analysis = _analyse(tmp_path, monkeypatch, number)
    assert not analysis.sides and not analysis.held
    (part_set,) = analysis.sets.values()
    assert part_set.count == count and not part_set.plain and part_set.warning == ""


def test_tc13_old_fake_parts_are_flagged_and_left_alone(tmp_path, monkeypatch):
    paths, analysis = _analyse(tmp_path, monkeypatch, "4534438")
    assert not analysis.sides
    (part_set,) = analysis.sets.values()
    assert part_set.count == 5 and not part_set.plain and "疑似以前整理成假分段" in part_set.warning


@pytest.mark.parametrize("number", ["4588428", "4601993"])
def test_weak_matches_are_organised_with_a_warning_only(tmp_path, monkeypatch, number):
    paths, analysis = _analyse(tmp_path, monkeypatch, number)
    assert not analysis.sides
    (part_set,) = analysis.sets.values()
    assert "疑似" in part_set.warning


# ---------------------------------------------------------------- F2：保留者能单独成片；预览去向与执行一致

def test_a_lone_part_never_wins_over_a_whole_film(tmp_path, monkeypatch):
    """rc11：-2 分段分辨率高，被选为“最好的一份”，整条按单独的分段阻塞。rc12：能单独成片优先。"""
    whole = tmp_path / "w" / "FC2-PPV-4100010.mp4"
    part = tmp_path / "p" / "FC2PPV-4100010-2.mp4"
    for k, (path, (w, h)) in enumerate(((whole, (1280, 720)), (part, (3840, 2160)))):
        path.parent.mkdir(parents=True)
        path.write_bytes(mp4_bytes(3600, w, h, pad=1000 + k))
    same = trickfp.Relation("version", 0.3, 0, 300, 90, 10, 1.0, 1.0, 1.0)
    monkeypatch.setattr(dedup, "fingerprint_for", lambda p: trickfp.Fingerprint(((0, 0),), 1, 1))
    monkeypatch.setattr(dedup, "compare", lambda a, b, **k: same)
    analysis = analyse([_Item(whole), _Item(part)])
    assert [i.source_path for i in analysis.items] == [str(whole)]


def test_versions_that_all_carry_part_suffixes_are_not_deduplicated(tmp_path, monkeypatch):
    first = tmp_path / "a" / "FC2PPV-4100011-1.mp4"
    second = tmp_path / "b" / "FC2PPV-4100011-3.mp4"
    for k, path in enumerate((first, second)):
        path.parent.mkdir(parents=True)
        path.write_bytes(mp4_bytes(3600, 1920, 1080, pad=1000 + k))
    monkeypatch.setattr(dedup, "fingerprint_for", lambda p: trickfp.Fingerprint(((0, 0),), 1, 1))
    monkeypatch.setattr(dedup, "compare", lambda a, b, **k: trickfp.Relation("version", 0.3, 0, 300, 90, 10, 1.0, 1.0, 1.0))
    analysis = analyse([_Item(first), _Item(second)])
    assert not analysis.sides
    (part_set,) = analysis.sets.values()
    assert "都带分段后缀" in part_set.warning


def test_tc02_full_chain_is_not_blocked_and_nothing_goes_to_ffcc(tmp_path, monkeypatch):
    """TC-02 走真实 P4 链路：结果不是阻塞；三份都进媒体库；_FFCC 里没有“重复”。"""
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-4588403/FC2-PPV-4588403.mp4", "FC2-4588403")])
    for path in (lab.src / "FC2-PPV-4588403").iterdir():
        path.unlink()
    materialize(lab.src, "4588403", monkeypatch, dedup)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            run = await session.execute(round_)
            session.abandon()
            return round_, rows, run
    round_, rows, run = lab.run(scenario())
    assert executable_count(round_) == 1 and rows[0].status_code == "READY"
    assert "归档" not in rows[0].destination
    videos = sorted(p for p in lab.tree(lab.library) if p.endswith(".mp4"))
    assert videos == ["FC2-4588403/FC2-4588403-1.mp4", "FC2-4588403/FC2-4588403-2.mp4", "FC2-4588403/FC2-4588403-3.mp4"]
    assert not any("重复" in p for p in lab.tree(lab.src))


@pytest.mark.parametrize("number, folder, first, marker", [
    ("4588403", "FC2-PPV-4588403", "FC2-PPV-4588403.mp4", "包含在"),
    ("4534438", "FC2-4534438", None, "疑似以前整理成假分段"),
    ("4601993", "FC2-PPV-4601993", None, "疑似"),
])
def test_the_dedup_warning_of_the_preview_is_kept_in_the_result(tmp_path, monkeypatch, number, folder, first, marker):
    """rc12 TC-15 实测发现：多分段组的“包含 / 疑似 / 疑似以前整理成假分段”提醒只在预览里，结果的“缺口”里丢了。
    结果是 Owner 事后核对的依据（例：4601993 需人工确认），两边都要有同一句提醒。"""
    lab = Lab(tmp_path, [success_film("a", f"{folder}/{first or 'x.mp4'}", f"FC2-{number}")])
    for path in (lab.src / folder).iterdir():
        path.unlink()
    materialize(lab.src, number, monkeypatch, dedup)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            run = await session.execute(round_)
            session.abandon()
            return rows, run
    rows, run = lab.run(scenario())
    (preview_row,) = [r for r in rows if r.number == f"FC2-{number}" and r.status_code == "READY"]
    (result_row,) = [r for r in result_rows(run) if r.number == f"FC2-{number}" and r.status_code != "DUPLICATE"]
    warning = next(part for part in preview_row.gaps.split("；") if marker in part)
    assert result_row.status_code in ("SUCCESS", "PARTIAL") and warning in result_row.gaps


def test_preview_does_not_promise_archiving_when_the_kept_item_will_not_run(tmp_path):
    """rc11：保留的那条阻塞时，预览仍写“整理后归档”。rc12：写明留在原处，与执行结果一致（执行时也确实不动）。"""
    lab = Lab(tmp_path, [success_film("a", "x/FC2-PPV-4100012-2.mp4", "FC2-4100012")])
    copy = lab.src / "y" / "FC2-PPV-4100012-2.mp4"                     # 逐字节相同的副本；两份都是单独的 -2 分段
    copy.parent.mkdir(parents=True)
    copy.write_bytes((lab.src / "x" / "FC2-PPV-4100012-2.mp4").read_bytes())

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            try:
                await session.execute(round_)
            except Exception:       # noqa: BLE001 - 没有可执行的条目
                pass
            return rows
    rows = lab.run(scenario())
    main, side = rows
    assert main.status_code == "BLOCKED"
    assert "整理后归档" not in main.destination and "留在原处" in main.destination
    assert side.status_code == "DUPLICATE" and "留在原处" in side.destination
    assert copy.is_file() and not (lab.src / "_FFCC").exists()


# ---------------------------------------------------------------- F8 / TC-14：读不出质量时不凭大小定胜负

def _mkv_garbage(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x1aE\xdf\xa3" + bytes(200))            # EBML 头，但没有 Segment：读不出


def test_tc14_mkv_and_mp4_of_one_film_go_to_confirmation_not_decided_by_size(tmp_path, monkeypatch):
    mkv = tmp_path / "a" / "FC2-PPV-4100013.mkv"
    _mkv_garbage(mkv)
    mp4 = tmp_path / "b" / "FC2-PPV-4100013.mp4"
    mp4.parent.mkdir(parents=True)
    mp4.write_bytes(mp4_bytes(3600, 1280, 720, pad=10))       # 比 MKV 小
    monkeypatch.setattr(dedup, "fingerprint_for", lambda p: trickfp.Fingerprint(((0, 0),), 1, 1))
    monkeypatch.setattr(dedup, "compare", lambda a, b, **k: trickfp.Relation("version", 0.3, 0, 300, 90, 10, 1.0, 1.0, 1.0))
    analysis = analyse([_Item(mkv), _Item(mp4)])
    (sides,) = analysis.sides.values()
    (side,) = sides
    assert side.category == "hold" and "读不出" in side.reason and "请确认" in side.reason
    assert not any(s.category == "duplicate" for s in sides)


def test_a_readable_mkv_is_compared_like_an_mp4(tmp_path, monkeypatch):
    from app_rc12.test_rc12_media import mkv_bytes
    mkv = tmp_path / "a" / "FC2-PPV-4100014.mkv"
    mkv.parent.mkdir(parents=True)
    mkv.write_bytes(mkv_bytes(3600.0, 3840, 2160))
    mp4 = tmp_path / "b" / "FC2-PPV-4100014.mp4"
    mp4.parent.mkdir(parents=True)
    mp4.write_bytes(mp4_bytes(3600, 1280, 720, pad=100000))   # 比 MKV 大，但分辨率低
    monkeypatch.setattr(dedup, "fingerprint_for", lambda p: trickfp.Fingerprint(((0, 0),), 1, 1))
    monkeypatch.setattr(dedup, "compare", lambda a, b, **k: trickfp.Relation("version", 0.3, 0, 300, 90, 10, 1.0, 1.0, 1.0))
    analysis = analyse([_Item(mkv), _Item(mp4)])
    assert [i.source_path for i in analysis.items] == [str(mkv)]
    (sides,) = analysis.sides.values()
    assert [s.category for s in sides] == ["duplicate"]
