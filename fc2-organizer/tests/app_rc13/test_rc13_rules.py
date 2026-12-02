"""rc13（rc12 审核 P1 R12-01，《FFCC rc13 修复任务卡》G1–G6）：同号文件按 R1–R12 决定去向——一个番号在库里只放一部完整的片，
完整版优先，拿不准整组进“待确认”。

媒体是合成的最小 MP4 文件头（时长 / 分辨率）。缩略图比较用假的指纹：每个文件一个编号，``_Relations`` 按文件名给出两两关系，
这样每条规则都能精确地构造出来（真实指纹的用例在 ``app_rc12/test_rc12_dedup.py``）。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fc2_organizer_app import dedup, trickfp
from fc2_organizer_app.archive import undo_archive
from fc2_organizer_app.multipart import analyse
from fc2_organizer_app.report import preview_rows, result_rows, status_counts, status_summary_text

from app_rc11._media import mp4_bytes
from app_v1._support import Lab, success_film


class _Item:
    def __init__(self, path):
        self.source_path = str(path)


def _video(path: Path, seconds: float | None, width=1920, height=1080, pad=1000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if seconds is None:
        path.write_bytes(b"not a readable mp4 " + bytes(pad))          # 读不出时长
    else:
        path.write_bytes(mp4_bytes(seconds, width, height, pad=pad))
    return path


class _Relations:
    """``relations[(名字甲, 名字乙)] = 关系``；没写的两个文件 → 没有结论。``unprinted`` 里的文件没有缩略图。"""

    def __init__(self, monkeypatch, relations: dict, unprinted=()):
        self.relations = {}
        for (a, b), kind in relations.items():
            self.relations[(a, b)] = kind
            self.relations[(b, a)] = kind
        self.unprinted = set(unprinted)
        self.names: list[str] = []
        monkeypatch.setattr(dedup, "fingerprint_for", self.fingerprint_for)
        monkeypatch.setattr(dedup, "compare", self.compare)

    def fingerprint_for(self, path):
        name = os.path.basename(path)
        if name in self.unprinted:
            return None
        if name not in self.names:
            self.names.append(name)
        return trickfp.Fingerprint(((0, self.names.index(name)),), 1, 1)

    def compare(self, a, b, *, duration_a=None, duration_b=None):
        name_a, name_b = self.names[a.frames[0][1]], self.names[b.frames[0][1]]
        kind = self.relations.get((name_a, name_b))
        if kind is None:
            return trickfp.Relation(None)
        suspect = kind == "suspect"
        kind = "segment" if suspect else kind
        da, db = duration_a or 0, duration_b or 0
        ratio = min(da, db) / max(da, db) if da and db else 0.0
        return trickfp.Relation(kind, 0.5, 0, 100, 50, 10, ratio, 1.0, 1.0, "a" if da <= db else "b", suspect)


def _names(paths) -> list[str]:
    return sorted(Path(p).name for p in paths)


def _sides(analysis) -> list:
    return [s for sides in analysis.sides.values() for s in sides]


def _held(analysis) -> str:
    ((category, reason),) = analysis.held.values()
    assert category == "hold"
    return reason


# ---------------------------------------------------------------- R3 读不出时长

def test_r3_a_file_without_a_readable_duration_goes_alone_to_confirmation(tmp_path, monkeypatch):
    _Relations(monkeypatch, {})
    full = _video(tmp_path / "a" / "FC2-PPV-4700001.mp4", 3600)
    broken = _video(tmp_path / "b" / "FC2-PPV-4700001 big.mp4", None, pad=5000)
    analysis = analyse([_Item(full), _Item(broken)])
    assert [i.source_path for i in analysis.items] == [str(full)] and not analysis.held and not analysis.sets
    (side,) = _sides(analysis)
    assert side.path == str(broken) and side.category == "hold" and "R3" in side.reason and "时长读不出" in side.reason
    assert analysis.rules["FC2-4700001"] == "R3"


def test_r3_a_confirmed_different_segment_without_duration_stays_in_its_set(tmp_path, monkeypatch):
    """偏离说明（TC-06 4568698）：缩略图确认它和同组每个文件都是不同的片段 → 照旧作为分段（否则 3 段的作品会少一段）。"""
    names = [f"FC2-PPV-4700002-cd{k}.mp4" for k in (1, 2, 3)]
    _Relations(monkeypatch, {(names[0], names[1]): "segment", (names[0], names[2]): "segment", (names[1], names[2]): "segment"})
    paths = [_video(tmp_path / n, s, pad=1000 + k) for k, (n, s) in enumerate(zip(names, (None, 3000, 2000)))]
    analysis = analyse([_Item(p) for p in paths])
    (part_set,) = analysis.sets.values()
    assert part_set.count == 3 and not _sides(analysis)


# ---------------------------------------------------------------- R4 / R5 完整版 + 分段

def test_r4_the_complete_film_wins_over_higher_resolution_parts(tmp_path, monkeypatch):
    """原则 2（用户 2026-12-02）：完整版优先，即使分段的分辨率更高。"""
    full, one, two = "FC2-PPV-4700003.mp4", "FC2PPV-4700003-1.mp4", "FC2PPV-4700003-2.mp4"
    _Relations(monkeypatch, {(one, full): "contained", (two, full): "contained", (one, two): "segment"})
    paths = [_video(tmp_path / full, 3600, 1280, 720), _video(tmp_path / "p" / one, 2000, 3840, 2160, pad=1001),
             _video(tmp_path / "p" / two, 1600, 3840, 2160, pad=1002)]
    analysis = analyse([_Item(p) for p in paths])
    assert [Path(i.source_path).name for i in analysis.items] == [full] and not analysis.sets and not analysis.held
    sides = _sides(analysis)
    assert _names(s.path for s in sides) == [one, two]
    assert all(s.category == "duplicate" and "已有完整版" in s.reason and s.kept == str(paths[0]) for s in sides)
    assert analysis.rules["FC2-4700003"] == "R4"


def test_r4_a_short_part_without_a_verdict_counts_by_total_length(tmp_path, monkeypatch):
    full, one, two = "FC2-PPV-4700004.mp4", "FC2PPV-4700004-1.mp4", "FC2PPV-4700004-2.mp4"
    _Relations(monkeypatch, {(one, full): "contained"})                  # -2 只有 500 秒：缩略图没有结论
    paths = [_video(tmp_path / full, 3600), _video(tmp_path / one, 3000, pad=1001), _video(tmp_path / two, 500, pad=1002)]
    analysis = analyse([_Item(p) for p in paths])
    assert [Path(i.source_path).name for i in analysis.items] == [full]
    assert all("97%" in s.reason for s in _sides(analysis) if s.path.endswith(two))


def test_r4_an_old_part_named_complete_film_is_not_blocked_as_a_lone_part(tmp_path, monkeypatch):
    """旧版 FFCC 把完整版改名成 -1：它包含其余全部文件 → 是完整版（``wholes``，不按“单独的分段”阻塞）。"""
    full, two, three = "FC2PPV-4700005-1.mp4", "FC2PPV-4700005-2.mp4", "FC2PPV-4700005-3.mp4"
    _Relations(monkeypatch, {(two, full): "contained", (three, full): "contained"})
    paths = [_video(tmp_path / full, 3600), _video(tmp_path / two, 1800, pad=1001), _video(tmp_path / three, 1700, pad=1002)]
    analysis = analyse([_Item(p) for p in paths])
    (kept,) = [i.source_path for i in analysis.items]
    assert Path(kept).name == full and os.path.normcase(kept) in analysis.wholes


def test_r5_only_some_parts_contained_holds_the_whole_group(tmp_path, monkeypatch):
    full, one, two = "FC2-PPV-4700006.mp4", "FC2PPV-4700006-1.mp4", "FC2PPV-4700006-2.mp4"
    _Relations(monkeypatch, {(one, full): "contained", (two, full): "segment"})
    paths = [_video(tmp_path / full, 3600), _video(tmp_path / one, 2000, pad=1001), _video(tmp_path / two, 1500, pad=1002)]
    analysis = analyse([_Item(p) for p in paths])
    reason = _held(analysis)
    assert "R5" in reason and not analysis.sets and all(s.category == "hold" for s in _sides(analysis))
    for name, text in ((full, "3,600 秒，1920×1080"), (one, "2,000 秒"), (two, "1,500 秒")):
        assert f"{name}（{text}" in reason
    assert "建议：保留完整版 " + full in reason


def test_r5_parts_summing_to_the_complete_film_without_thumbnails_hold_the_group(tmp_path, monkeypatch):
    full, one, two = "FC2-PPV-4700007.mp4", "FC2PPV-4700007-1.mp4", "FC2PPV-4700007-2.mp4"
    _Relations(monkeypatch, {}, unprinted={full, one, two})
    paths = [_video(tmp_path / full, 3600, 1280, 720), _video(tmp_path / one, 1800, pad=1001), _video(tmp_path / two, 1700, pad=1002)]
    reason = _held(analyse([_Item(p) for p in paths]))
    assert "R5" in reason and "97%" in reason


def test_r5_a_part_named_file_as_long_as_all_the_others_holds_the_group(tmp_path, monkeypatch):
    """4589371：-cd1（11,292 秒）= 其余 7 段之和——完整版混在分段里。"""
    names = [f"FC2-PPV-4700008-cd{k}.mp4" for k in (1, 2, 3)]
    _Relations(monkeypatch, {}, unprinted=set(names))
    paths = [_video(tmp_path / n, s, pad=1000 + k) for k, (n, s) in enumerate(zip(names, (5000, 2600, 2400)))]
    assert "R5" in _held(analyse([_Item(p) for p in paths]))


# ---------------------------------------------------------------- R6 / R7 版本

def test_r6_versions_keep_the_best_and_archive_the_rest(tmp_path, monkeypatch):
    big, small = "FC2-PPV-4700009 big.mp4", "FC2-PPV-4700009 small.mp4"
    _Relations(monkeypatch, {(big, small): "version"})
    paths = [_video(tmp_path / big, 3590, 1920, 1080), _video(tmp_path / small, 3600, 1280, 720, pad=1001)]
    analysis = analyse([_Item(p) for p in paths])
    assert [Path(i.source_path).name for i in analysis.items] == [big]
    (side,) = _sides(analysis)
    assert side.category == "duplicate" and "R6" in side.reason and analysis.rules["FC2-4700009"] == "R6"


def test_r7_the_best_version_60_seconds_shorter_holds_the_group(tmp_path, monkeypatch):
    big, small = "FC2-PPV-4700010 big.mp4", "FC2-PPV-4700010 small.mp4"
    _Relations(monkeypatch, {(big, small): "version"})
    paths = [_video(tmp_path / big, 3500, 1920, 1080), _video(tmp_path / small, 3600, 1280, 720, pad=1001)]
    reason = _held(analyse([_Item(p) for p in paths]))
    assert "R7" in reason and "短 100 秒" in reason and f"保留 {big}（画质更好）" in reason


# ---------------------------------------------------------------- R8 分辨率不同、时长几乎一样

@pytest.mark.parametrize("relation", [None, "suspect"])
def test_r8_different_resolution_nearly_equal_length_holds_the_group(tmp_path, monkeypatch, relation):
    a, b = "FC2-PPV-4700011-1.mp4", "FC2-PPV-4700011-2.mp4"
    _Relations(monkeypatch, {(a, b): relation} if relation else {})
    paths = [_video(tmp_path / a, 3600, 1920, 1080), _video(tmp_path / b, 3500, 1280, 720, pad=1001)]
    analysis = analyse([_Item(p) for p in paths])
    assert not analysis.sets and "R8" in _held(analysis)


def test_r8_landscape_and_portrait_are_never_confirmed_as_different_parts(tmp_path, monkeypatch):
    """4594364：横屏 / 竖屏的画面无法比较，缩略图的“不同片段”不算确认。"""
    a, b = "FC2-PPV-4700012-01.mp4", "FC2-PPV-4700012-02.mp4"
    _Relations(monkeypatch, {(a, b): "segment"})
    paths = [_video(tmp_path / a, 3600, 1920, 1080), _video(tmp_path / b, 3550, 1080, 1920, pad=1001)]
    assert "R8" in _held(analyse([_Item(p) for p in paths]))


def test_r8_same_resolution_identical_length_without_a_verdict_holds_the_group(tmp_path, monkeypatch):
    a, b = "FC2-PPV-4700013-1.mp4", "FC2-PPV-4700013-2.mp4"
    _Relations(monkeypatch, {})
    paths = [_video(tmp_path / a, 3600), _video(tmp_path / b, 3600, pad=1001)]
    assert "完全一样" in _held(analyse([_Item(p) for p in paths]))


# ---------------------------------------------------------------- R9 / R10 两套分段

def _two_sets(tmp_path, number, second_lengths):
    a1, a2 = f"FC2-PPV-{number}-1.mp4", f"FC2-PPV-{number}-2.mp4"
    b1, b2 = f"FC2PPV-{number}-1.mp4", f"FC2PPV-{number}-2.mp4"
    paths = [_video(tmp_path / "hd" / a1, 2000, 1920, 1080), _video(tmp_path / "hd" / a2, 500, 1920, 1080, pad=1001),
             _video(tmp_path / "sd" / b1, second_lengths[0], 1280, 720, pad=1002),
             _video(tmp_path / "sd" / b2, second_lengths[1], 1280, 720, pad=1003)]
    return paths, (a1, a2, b1, b2)


def test_r9_two_sets_of_the_same_film_keep_the_higher_resolution_set(tmp_path, monkeypatch):
    paths, (a1, a2, b1, b2) = _two_sets(tmp_path, "4700014", (1990, 505))
    _Relations(monkeypatch, {(b1, a1): "contained"})
    analysis = analyse([_Item(p) for p in paths])
    (part_set,) = analysis.sets.values()
    assert [Path(p).name for p in part_set.members] == [a1, a2]
    assert _names(s.path for s in _sides(analysis)) == [b1, b2]
    assert all(s.category == "duplicate" and "R9" in s.reason for s in _sides(analysis))


def test_r10_two_sets_that_differ_in_length_hold_the_group(tmp_path, monkeypatch):
    paths, (a1, _a2, b1, _b2) = _two_sets(tmp_path, "4700015", (1700, 300))
    _Relations(monkeypatch, {(b1, a1): "contained"})
    analysis = analyse([_Item(p) for p in paths])
    reason = _held(analysis)
    assert "R10" in reason and "两套分段" in reason and len(_sides(analysis)) == 3


# ---------------------------------------------------------------- R11 完整版 + 附加短片

def test_r11_a_short_extra_clip_is_held_and_the_complete_film_is_organised(tmp_path, monkeypatch):
    full, clip = "fc4700016.mp4", "4700016_sp.mp4"
    _Relations(monkeypatch, {(clip, full): "segment"})
    folder = tmp_path / "FC2-PPV-4700016"
    paths = [_video(folder / full, 3600), _video(folder / clip, 400, pad=1001)]
    analysis = analyse([_Item(p) for p in paths])
    assert [Path(i.source_path).name for i in analysis.items] == [full] and not analysis.held
    (side,) = _sides(analysis)
    assert side.category == "hold" and "R11" in side.reason and "extras" in side.reason and "Jellyfin" in side.reason


# ---------------------------------------------------------------- 原则 1 / R12

def test_principle_1_two_standalone_films_with_only_a_suspect_match_hold_the_group(tmp_path, monkeypatch):
    a, b = "FC2-PPV-4700017 a.mp4", "FC2-PPV-4700017 b.mp4"
    _Relations(monkeypatch, {(a, b): "suspect"})
    paths = [_video(tmp_path / a, 4100), _video(tmp_path / b, 2177, pad=1001)]
    assert "原则 1" in _held(analyse([_Item(p) for p in paths]))


def test_r12_without_thumbnails_two_standalone_films_are_numbered_with_a_warning(tmp_path, monkeypatch):
    """任务卡备注：没有缩略图、又不属于 R5 / R8 的组 → R12 编号。"""
    a, b = "FC2-PPV-4700018 a.mp4", "FC2-PPV-4700018 b.mp4"
    _Relations(monkeypatch, {}, unprinted={a, b})
    paths = [_video(tmp_path / a, 4000), _video(tmp_path / b, 3100, pad=1001)]
    analysis = analyse([_Item(p) for p in paths])
    (part_set,) = analysis.sets.values()
    assert part_set.plain and part_set.count == 2 and "没有可比对的缩略图" in part_set.warning


def test_r12_same_resolution_nearly_equal_parts_are_numbered_with_a_warning(tmp_path, monkeypatch):
    """4543006（1,967 / 2,060 秒，都是 1080p）：仍是 2 段，加提醒。"""
    a, b = "FC2-PPV-4700019-cd1.mp4", "FC2-PPV-4700019-cd2.mp4"
    _Relations(monkeypatch, {(a, b): None})
    paths = [_video(tmp_path / a, 1967), _video(tmp_path / b, 2060, pad=1001)]
    analysis = analyse([_Item(p) for p in paths])
    (part_set,) = analysis.sets.values()
    assert part_set.count == 2 and not part_set.plain and "时长几乎一样" in part_set.warning


def test_r12_real_parts_confirmed_as_different_have_no_warning(tmp_path, monkeypatch):
    names = [f"FC2-PPV-4700020-cd{k}.mp4" for k in (1, 2, 3)]
    _Relations(monkeypatch, {(names[0], names[1]): "segment", (names[0], names[2]): "segment", (names[1], names[2]): "segment"})
    paths = [_video(tmp_path / n, s, pad=1000 + k) for k, (n, s) in enumerate(zip(names, (3000, 2900, 1200)))]
    analysis = analyse([_Item(p) for p in paths])
    (part_set,) = analysis.sets.values()
    assert part_set.count == 3 and part_set.warning == "" and analysis.rules["FC2-4700020"] == "R12"


# ---------------------------------------------------------------- G4：整组待确认走完整链路

def test_a_held_group_is_reported_alike_in_preview_and_result_and_can_be_undone(tmp_path, monkeypatch):
    """预览写的去向 = 执行结果；原因.txt 写一遍完整原因（每个文件的时长 / 分辨率 / 大小、建议保留哪份）；undo-archive 全部还原。"""
    a, b = "FC2-PPV-4700021-1.mp4", "FC2-PPV-4700021-2.mp4"
    lab = Lab(tmp_path, [success_film("a", f"w/{a}", "FC2-4700021")])
    first = lab.src / "w" / a
    first.write_bytes(mp4_bytes(3600, 1920, 1080, pad=2000))
    second = _video(lab.src / "w" / b, 3550, 1280, 720, pad=1500)
    _Relations(monkeypatch, {})

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            run = await session.execute(round_)
            session.abandon()
            return rows, run
    rows, run = lab.run(scenario())
    results = result_rows(run)
    assert [(r.status_code, Path(r.source_path).name) for r in rows] == [("HELD", a), ("HOLD", b)]
    assert [(r.status_code, Path(r.source_path).name) for r in results] == [("HELD", a), ("HOLD", b)]
    for before, after in zip(rows, results):
        assert "R8" in before.reason and before.reason == after.reason
        assert "_FFCC\\待确认\\FC2-4700021" in before.destination and "_FFCC\\待确认\\FC2-4700021" in after.destination
    assert "待确认 1" in status_summary_text(results) and status_counts(results)["BLOCKED"] == 0
    held_dir = lab.src / "_FFCC" / "待确认" / "FC2-4700021"
    assert sorted(p.name for p in held_dir.glob("*.mp4")) == [a, b] and lab.tree(lab.library) == []
    notes = (held_dir / "原因.txt").read_text(encoding="utf-8")
    assert notes.count("3,600 秒，1920×1080") == 1 and f"同 {a}（同一组，原因见上）" in notes
    assert dict(undo_archive(run.archive_log)) == {str(second): "已还原", str(first): "已还原"}
    assert first.is_file() and second.is_file()
