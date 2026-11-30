"""V1.0 应用层业务闭环（Owner 合同 C1 / C2 / C3 / F13 / F14 / F15 / F17）：真实 P4 链路 + 真实文件（合成）+ 字幕。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fc2_organizer.orchestration import BatchOutcome, ExecutionDisposition, PreviewState
from fc2_organizer_app.companions import CompanionStatus, find_companions, move_companion, plan_companions
from fc2_organizer_app.journal import EntryState, RunJournal, pending_runs, verify_run

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes


def _by_number(preview_or_result, number):
    return next(item for item in preview_or_result.items if item.canonical_number == number)


def test_full_loop_moves_video_artifacts_and_subtitles_and_keeps_unrelated_files(tmp_path):
    films = [success_film("a", "FC2-PPV-1000001.mp4", "FC2-1000001", directory="dl/x"),
             success_film("b", "[广告] fc2ppv_1000002 [HD].mkv", "FC2-1000002", directory="dl/y")]
    lab = Lab(tmp_path, films)
    lab.write("dl/x/FC2-PPV-1000001.srt", b"srt-a")
    lab.write("dl/x/FC2-PPV-1000001.zh.ass", b"ass-a-zh")
    lab.write("dl/y/[广告] fc2ppv_1000002 [HD].chs.srt", b"srt-b")
    lab.write("dl/y/random-other.srt", b"unrelated")  # 不归属任何视频：必须原地保留

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            assert [i.state for i in round_.preview.items] == [PreviewState.READY, PreviewState.READY]
            run = await session.execute(round_)
            return round_, run

    round_, run = lab.run(scenario())
    assert run.result.outcome is BatchOutcome.SUCCESS
    a = _by_number(round_.preview, "FC2-1000001")
    b = _by_number(round_.preview, "FC2-1000002")
    # F13：预览中的计划就是实际结果
    for item in (a, b):
        assert os.path.isfile(item.final_media_path)
        assert not os.path.exists(item.source_path)
    stem_a = Path(a.final_media_path).stem
    stem_b = Path(b.final_media_path).stem
    target_a = Path(a.target_directory)
    assert (target_a / f"{stem_a}.srt").read_bytes() == b"srt-a"
    assert (target_a / f"{stem_a}.zh.ass").read_bytes() == b"ass-a-zh"
    assert (Path(b.target_directory) / f"{stem_b}.chs.srt").read_bytes() == b"srt-b"
    # F15：字幕没有串到其它作品
    assert not any(name.endswith(".srt") and stem_a in name for name in os.listdir(b.target_directory))
    assert [o.status for o in run.companion_outcomes] == [CompanionStatus.MOVED] * 3
    # 源目录：只剩无关字幕
    assert lab.tree(lab.src) == ["dl/y/random-other.srt"]
    # 日志：finished，核验全部 COMPLETED
    journal = Path(run.journal_path)
    assert pending_runs(lab.home) == []
    assert {v.state for v in verify_run(journal)} == {EntryState.COMPLETED}


def test_failed_film_keeps_its_subtitle_in_place_and_is_retried_alone(tmp_path):
    good = success_film("g", "FC2-PPV-1000011.mp4", "FC2-1000011")
    flaky = success_film("f", "FC2-PPV-1000012.mp4", "FC2-1000012")
    # 第一次三个来源都 NOT_FOUND（元数据失败），第二次恢复
    flaky = with_outcomes(flaky, {sid: (fail_outcome("NOT_FOUND"),) + outs for sid, outs in flaky.scripts})
    lab = Lab(tmp_path, [good, flaky])
    sub = lab.write("FC2-PPV-1000012.srt", b"flaky-sub")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            first = await session.execute(round_)
            failed = _by_number(first.result, "FC2-1000012")
            assert failed.disposition is ExecutionDisposition.NOT_READY
            assert sub.exists()  # F17：失败条目的源与字幕原样保留
            assert [o.status for o in first.companion_outcomes] == []  # 未 READY 的条目没有字幕计划
            retry_round = await session.preview_retry(first)
            assert [i.canonical_number for i in retry_round.preview.items] == ["FC2-1000012"]  # F10：只重试失败项
            second = await session.execute(retry_round)
            merged = session.merge(first, second)
            return merged, retry_round

    merged, retry_round = lab.run(scenario())
    assert merged.result.outcome is BatchOutcome.SUCCESS
    item = _by_number(retry_round.preview, "FC2-1000012")
    assert (Path(item.target_directory) / (Path(item.final_media_path).stem + ".srt")).read_bytes() == b"flaky-sub"
    assert not sub.exists()


def test_subtitle_changed_after_preview_is_skipped_and_left_in_place(tmp_path):
    lab = Lab(tmp_path, [success_film("c", "FC2-PPV-1000021.mp4", "FC2-1000021")])
    sub = lab.write("FC2-PPV-1000021.srt", b"v1")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            sub.write_bytes(b"version two, longer")  # 预览之后、执行之前被修改
            return await session.execute(round_)

    run = lab.run(scenario())
    assert run.result.outcome is BatchOutcome.SUCCESS
    assert [o.status for o in run.companion_outcomes] == [CompanionStatus.SKIPPED_CHANGED]
    assert sub.read_bytes() == b"version two, longer"


def test_companion_never_overwrites_an_existing_target(tmp_path):
    src = tmp_path / "s"
    dst = tmp_path / "d"
    src.mkdir()
    dst.mkdir()
    (src / "v.mp4").write_bytes(b"v")
    (src / "v.srt").write_bytes(b"new")
    (dst / "T.srt").write_bytes(b"existing")
    found, ambiguous = find_companions([str(src / "v.mp4")])
    assert ambiguous == []
    plans, refused = plan_companions(0, str(dst / "T.mp4"), found[str(src / "v.mp4")])
    assert refused == [] and len(plans) == 1
    outcome = move_companion(plans[0])
    assert outcome.status is CompanionStatus.CONFLICT
    assert (dst / "T.srt").read_bytes() == b"existing"
    assert (src / "v.srt").read_bytes() == b"new"


def test_ambiguous_and_prefix_subtitles_are_attributed_conservatively(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    for name in ("abc.mp4", "abc.mkv", "abc.srt", "abc part2.mp4", "abc part2.srt", "abc part2.en.srt",
                 "abcdef.srt", "abc.this-is-a-very-long-other-film-name-not-a-tag.srt"):
        (d / name).write_bytes(b"x")
    videos = [str(d / n) for n in ("abc.mp4", "abc.mkv", "abc part2.mp4")]
    found, ambiguous = find_companions(videos)
    # abc.srt 同时匹配 abc.mp4 与 abc.mkv（同长度主名）⇒ 歧义，不归属
    assert str(d / "abc.srt") in ambiguous
    assert found[str(d / "abc.mp4")] == [] and found[str(d / "abc.mkv")] == []
    # 最长主名优先：part2 的字幕只归属 part2
    assert sorted(s for s, _ in found[str(d / "abc part2.mp4")]) == [str(d / "abc part2.en.srt"), str(d / "abc part2.srt")]
    # "abcdef.srt" 不以 "abc." 开头；过长的中间段不当作语言标记
    flat = [s for pairs in found.values() for s, _ in pairs]
    assert str(d / "abcdef.srt") not in flat
    assert str(d / "abc.this-is-a-very-long-other-film-name-not-a-tag.srt") not in flat


def test_interrupted_run_is_detected_and_verified_read_only(tmp_path):
    src = tmp_path / "src"
    lib = tmp_path / "lib"
    home = tmp_path / "home"
    for p in (src, lib):
        p.mkdir()
    (src / "a.mp4").write_bytes(b"aaaa")             # NOT_STARTED
    (src / "b.mp4").write_bytes(b"bbbb")             # PUBLISHED_SOURCE_KEPT
    (lib / "B").mkdir()
    (lib / "B" / "B.mp4").write_bytes(b"bbbb")
    (lib / "C").mkdir()                              # COMPLETED（源已不在）
    (lib / "C" / "C.mp4").write_bytes(b"cccc")
    (lib / "D").mkdir()                              # DIRECTORY_ONLY + 残留临时文件
    (src / "d.mp4").write_bytes(b"dddd")
    (lib / "D" / (".fc2tmp-" + "0" * 32 + ".part")).write_bytes(b"dd")
    entries = [
        {"source_path": str(src / "a.mp4"), "source_size": 4, "target_directory": str(lib / "A"), "target_media_path": str(lib / "A" / "A.mp4")},
        {"source_path": str(src / "b.mp4"), "source_size": 4, "target_directory": str(lib / "B"), "target_media_path": str(lib / "B" / "B.mp4")},
        {"source_path": str(src / "c.mp4"), "source_size": 4, "target_directory": str(lib / "C"), "target_media_path": str(lib / "C" / "C.mp4")},
        {"source_path": str(src / "d.mp4"), "source_size": 4, "target_directory": str(lib / "D"), "target_media_path": str(lib / "D" / "D.mp4")},
    ]
    journal = RunJournal(home, entries, library_root=str(lib), label="crash-sim")  # 从不 finish：模拟进程退出
    assert pending_runs(home) == []                    # 所属进程（本测试进程）仍在运行：不是“未正常结束”
    data = json.loads(journal.path.read_text(encoding="utf-8"))
    data["owner_pid"] = 0                              # 所属进程已不存在 = 崩溃
    journal.path.write_text(json.dumps(data), encoding="utf-8")
    before = sorted(str(p) for p in tmp_path.rglob("*") if "home" not in p.parts)
    assert pending_runs(home) == [journal.path]
    states = [v.state for v in verify_run(journal.path)]
    assert states == [EntryState.NOT_STARTED, EntryState.PUBLISHED_SOURCE_KEPT, EntryState.COMPLETED,
                      EntryState.DIRECTORY_ONLY]
    assert verify_run(journal.path)[3].leftover_temporaries
    after = sorted(str(p) for p in tmp_path.rglob("*") if "home" not in p.parts)
    assert before == after  # 核验只读
