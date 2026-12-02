"""rc7（Owner：“原来里面的图片就忽略不复制了吗？最好也可以处理重命名后归过去”）：影片旁边的图片随影片移动并改名到作品目录。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fc2_organizer_app import sidecar_images
from fc2_organizer_app.journal import EntryState, finish_companions, verify_run
from fc2_organizer_app.report import preview_rows, result_rows
from fc2_organizer_app.sidecar_images import find_images, image_target_name, plan_images

from app_v1._support import Lab, success_film

JPEG = b"\xff\xd8\xff\xe0" + b"user-image-"


def _run(lab: Lab, *, abandon=True):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            run = await session.execute(round_)
            if abandon:
                session.abandon()
            return rows, run
    return lab.run(scenario())


def test_images_in_the_works_own_folder_are_moved_and_renamed(tmp_path):
    film = success_film("a", "FC2-PPV-4565638 title/FC2PPV 4565638.mp4", "FC2-4565638")
    lab = Lab(tmp_path, [film])
    folder = "FC2-PPV-4565638 title"
    # rc9：``1.jpg`` / ``2.PNG`` 这类纯数字名是播放器的快速缩略图，不再当截图搬（见 tests/app_rc9）；这里用别的名字
    for name, data in (("cover.jpg", b"c"), ("shot1.jpg", b"1"), ("shot2.PNG", b"2"), ("fanart.webp", b"f")):
        lab.write(f"{folder}/{name}", JPEG + data)
    preview, run = _run(lab)
    assert "图片 cover.jpg → FC2-4565638-poster.jpg" in preview[0].subtitles          # 预览就能看到图片会被改成什么名字
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", (row.gaps, row.reason)
    work = lab.library / "FC2-4565638"
    names = sorted(p.name for p in work.iterdir() if p.is_file())
    assert "FC2-4565638-poster.jpg" in names and "FC2-4565638-fanart.webp" in names
    assert "FC2-4565638-image1.jpg" in names and "FC2-4565638-image2.png" in names        # 扩展名小写；按文件名顺序编号
    assert not list((lab.src / folder).glob("*.jpg")) and not list((lab.src / folder).glob("*.PNG"))   # 源图片已移走
    assert (work / "FC2-4565638-poster.jpg").read_bytes() == JPEG + b"c"                  # 字节原样


def test_images_never_overwrite_and_do_not_collide_with_source_artwork(tmp_path):
    film = success_film("a", "w/FC2-PPV-1800001.mp4", "FC2-1800001")
    lab = Lab(tmp_path, [film])
    lab.write("w/poster.jpg", JPEG + b"mine")          # 与来源写入的 poster.jpg 同名：目标是 <名>-poster.jpg，不冲突
    lab.write("w/thumb.jpg", JPEG + b"mine-thumb")
    _preview, run = _run(lab)
    work = lab.library / "FC2-1800001"
    assert (work / "FC2-1800001-poster.jpg").read_bytes() == JPEG + b"mine"
    assert (work / "FC2-1800001-thumb.jpg").read_bytes() == JPEG + b"mine-thumb"
    assert result_rows(run)[0].status_code == "SUCCESS"


def test_images_without_a_number_in_the_source_root_or_in_shared_folders_are_not_moved(tmp_path):
    films = [success_film("a", "FC2-PPV-1800001.mp4", "FC2-1800001"),                    # 源目录根部
             success_film("b", "shared/FC2-PPV-1800002.mp4", "FC2-1800002"),
             success_film("c", "shared/FC2-PPV-1800003.mp4", "FC2-1800003")]
    lab = Lab(tmp_path, films)
    lab.write("wallpaper.jpg", JPEG)                                                     # 根部无号图片：不知道属于谁
    lab.write("shared/who.jpg", JPEG)                                                    # 目录里有两部作品：不知道属于谁
    lab.write("shared/FC2-PPV-1800002.jpg", JPEG + b"b")                                 # 名字里有番号：属于 1800002
    _preview, run = _run(lab)
    assert (lab.src / "wallpaper.jpg").is_file() and (lab.src / "shared" / "who.jpg").is_file()
    assert (lab.library / "FC2-1800002" / "FC2-1800002-image1.jpg").read_bytes() == JPEG + b"b"
    assert not list((lab.library / "FC2-1800003").glob("*.jpg")) or all(
        "who" not in p.name for p in (lab.library / "FC2-1800003").glob("*.jpg"))


def test_image_with_another_works_number_is_left_alone(tmp_path):
    film = success_film("a", "d/FC2-PPV-1800001.mp4", "FC2-1800001")
    lab = Lab(tmp_path, [film])
    lab.write("d/FC2-PPV-1800009.jpg", JPEG)           # 别的作品的图片
    lab.write("d/FC2-PPV-1800001 and FC2-PPV-1800009.jpg", JPEG)   # 同时写了两个番号：无法确定
    _preview, run = _run(lab)
    assert (lab.src / "d" / "FC2-PPV-1800009.jpg").is_file()
    assert (lab.src / "d" / "FC2-PPV-1800001 and FC2-PPV-1800009.jpg").is_file()
    assert not list((lab.library / "FC2-1800001").glob("*-image*.jpg"))


def test_multipart_work_gets_the_images_once_named_after_the_work(tmp_path):
    films = [success_film("a", "w/FC2-PPV-1800001-1.mp4", "FC2-1800001")]
    lab = Lab(tmp_path, films)
    lab.write("w/FC2-PPV-1800001-2.mp4", b"second part")
    lab.write("w/cover.jpg", JPEG)
    _preview, run = _run(lab)
    work = lab.library / "FC2-1800001"
    assert sorted(p.name for p in work.glob("*.mp4")) == ["FC2-1800001-cd1.mp4", "FC2-1800001-cd2.mp4"]
    assert (work / "FC2-1800001-poster.jpg").is_file()


def test_failed_image_move_keeps_the_source_and_is_reported(tmp_path, monkeypatch):
    film = success_film("a", "w/FC2-PPV-1800001.mp4", "FC2-1800001")
    lab = Lab(tmp_path, [film])
    lab.write("w/cover.jpg", JPEG)
    from fc2_organizer_app import workflow
    from fc2_organizer_app.companions import CompanionOutcome, CompanionStatus, move_companion
    real = move_companion

    def flaky(plan):
        if plan.kind == "image":
            return CompanionOutcome(plan, CompanionStatus.FAILED, "disk full")
        return real(plan)

    monkeypatch.setattr(workflow, "move_companion", flaky)
    _preview, run = _run(lab, abandon=False)
    (row,) = result_rows(run)
    assert row.status_code == "PARTIAL" and "1 张图片未移动" in row.gaps and "disk full" in row.gaps
    assert (lab.src / "w" / "cover.jpg").read_bytes() == JPEG                           # 源图片还在
    assert "图片未移动" in row.status


def test_crash_recovery_finishes_pending_images(tmp_path, monkeypatch):
    """影片已入库、图片没来得及移动（日志里有记录）：``finish_companions`` 按记录的目标路径补完。"""
    film = success_film("a", "w/FC2-PPV-1800001.mp4", "FC2-1800001")
    lab = Lab(tmp_path, [film])
    lab.write("w/cover.jpg", JPEG)
    from fc2_organizer_app import workflow
    from fc2_organizer_app.companions import CompanionOutcome, CompanionStatus
    monkeypatch.setattr(workflow, "move_companion",
                        lambda plan: CompanionOutcome(plan, CompanionStatus.SKIPPED_CHANGED, "simulated crash before the move"))
    _preview, run = _run(lab, abandon=True)
    assert (lab.src / "w" / "cover.jpg").is_file()
    monkeypatch.undo()
    results = finish_companions(Path(run.journal_path))
    assert [status for _source, status in results] == ["moved"], results
    assert (lab.library / "FC2-1800001" / "FC2-1800001-poster.jpg").read_bytes() == JPEG
    assert not (lab.src / "w" / "cover.jpg").exists()
    (entry,) = verify_run(Path(run.journal_path))
    assert entry.state is EntryState.COMPLETED


@pytest.mark.parametrize("original,expected", [
    ("cover.jpg", "X-poster.jpg"), ("Poster.PNG", "X-poster.png"), ("封面.jpg", "X-poster.jpg"),
    ("folder.jpg", "X-poster.jpg"), ("backdrop.webp", "X-fanart.webp"), ("thumb.jpg", "X-thumb.jpg"),
    ("1.jpg", "X-image1.jpg"), ("IMG_0001.JPEG", "X-image1.jpeg"),
])
def test_target_names(original, expected):
    assert image_target_name("X", original, set(), [0]) == expected


def test_target_names_never_repeat():
    taken: set[str] = set()
    counter = [0]
    names = [image_target_name("X", n, taken, counter) for n in ("cover.jpg", "folder.jpg", "a.jpg", "b.jpg")]
    assert names == ["X-poster.jpg", "X-image1.jpg", "X-image2.jpg", "X-image3.jpg"]


def test_too_many_images_are_not_moved(tmp_path, monkeypatch):
    work = tmp_path / "w"
    work.mkdir()
    (work / "FC2-PPV-1800001.mp4").write_bytes(b"v")
    for i in range(sidecar_images.MAX_IMAGES_PER_WORK + 1):
        (work / f"{i:03}.jpg").write_bytes(JPEG)
    assert find_images(str(work / "FC2-PPV-1800001.mp4"), "FC2-1800001", str(tmp_path)) == []


def test_directory_is_listed_once_per_round_not_once_per_item(tmp_path, monkeypatch):
    """独立评审 R7-02：扁平目录里有很多影片 / 图片时，目录只读一次。"""
    for i in range(30):
        (tmp_path / f"FC2-PPV-18{i:05}.mp4").write_bytes(b"v")
        (tmp_path / f"FC2-PPV-18{i:05}.jpg").write_bytes(JPEG)
    calls = []
    real = sidecar_images._fs.list_names
    monkeypatch.setattr(sidecar_images._fs, "list_names", lambda d: calls.append(d) or real(d))
    cache: dict = {}
    for i in range(30):
        found = find_images(str(tmp_path / f"FC2-PPV-18{i:05}.mp4"), f"FC2-18{i:05}", str(tmp_path.parent), cache)
        assert [os.path.basename(p) for p in found] == [f"FC2-PPV-18{i:05}.jpg"]
    assert len(calls) == 1


def test_numberless_image_is_found_in_a_retry_round_after_the_video_has_left(tmp_path):
    """独立评审 R7-04：影片已入库、源视频已不在目录里时，仍是这部作品唯一的归属者（目录里没有别的作品的视频）。"""
    work = tmp_path / "w"
    work.mkdir()
    (work / "cover.jpg").write_bytes(JPEG)
    found = find_images(str(work / "FC2-PPV-1800001.mp4"), "FC2-1800001", str(tmp_path))
    assert [os.path.basename(p) for p in found] == ["cover.jpg"]
    (work / "FC2-PPV-1800002.mp4").write_bytes(b"other work")                    # 目录里还有别的作品：不是专用目录
    assert find_images(str(work / "FC2-PPV-1800001.mp4"), "FC2-1800001", str(tmp_path)) == []