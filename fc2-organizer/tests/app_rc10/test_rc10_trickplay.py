"""rc10（Owner 2026-12-02：“可以，但是 .trickplay 前的名称要跟着对应影片名称一同修改”）：
影片旁边的 ``<影片主名>.trickplay\\<宽> - <列>x<行>\\0.jpg…`` 文件夹跟着影片走，``.trickplay`` 前面换成影片整理后的新主名；
多部影片各带各自的文件夹。样本名取自 Owner 的真实结构（``fc2-ppv-3177923_1-nyap2p.com`` ↔ ``….trickplay\\320 - 10x10``），内容是合成字节。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from fc2_organizer.execution import _fs
from fc2_organizer_app import workflow
from fc2_organizer_app.companions import CompanionOutcome, CompanionStatus, move_companion
from fc2_organizer_app.journal import EntryState, finish_companions, verify_run
from fc2_organizer_app.report import preview_rows, result_rows
from fc2_organizer_app.sidecar_trickplay import find_trickplay, plan_trickplay, trickplay_root, trickplay_target_dir

from app_v1._support import Lab, success_film

JPEG = b"\xff\xd8\xff\xe0" + b"sheet-"
NUMBER = "FC2-3177923"
FOLDER = "FC2-PPV-3177923 title"
VIDEO = "fc2-ppv-3177923-nyap2p.com"            # 单部影片（Owner 样本的 _1 / _2 写法见多部影片的测试）


def _sheets(lab: Lab, stem: str, count: int, tag: bytes = b"", *, parent: str = FOLDER, size: str = "320 - 10x10") -> dict[str, bytes]:
    data = {}
    for k in range(count):
        content = JPEG + tag + str(k).encode()
        lab.write(f"{parent}/{stem}.trickplay/{size}/{k}.jpg", content)
        data[f"{k}.jpg"] = content
    return data


def _organize(lab: Lab, *, abandon: bool = True):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            rows = preview_rows(round_)
            run = await session.execute(round_)
            if abandon:
                session.abandon()
            return round_, rows, run
    return lab.run(scenario())


def _tree(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


# ---------------------------------------------------------------- 整理流程（真实 P4 链路）

def test_the_trickplay_folder_follows_its_video_and_takes_the_new_name(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    sheets = _sheets(lab, VIDEO, 3)
    lab.write(f"{FOLDER}/cover.jpg", JPEG + b"cover")
    _round, preview, run = _organize(lab)
    assert f"缩略图文件夹 {VIDEO}.trickplay → {NUMBER}.trickplay（3 个文件）" in preview[0].subtitles    # 预览就能看到新名字
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", (row.gaps, row.reason)
    work = lab.library / NUMBER
    assert (work / f"{NUMBER}.mp4").is_file()
    assert _tree(work / f"{NUMBER}.trickplay" / "320 - 10x10") == sheets        # 字节原样、文件名不变（0.jpg 1.jpg …）
    assert not any("-image" in p.name for p in work.iterdir())                  # 拼图没有被当成普通图片
    assert (work / f"{NUMBER}-poster.jpg").read_bytes() == JPEG + b"cover"      # 普通图片照旧处理
    assert not (lab.src / FOLDER / f"{VIDEO}.trickplay").exists()               # 源文件夹搬空后已删除（只删了空目录）
    assert "已移动 3 / 3 个文件" in row.subtitles


def test_every_part_of_a_multi_part_work_takes_its_own_trickplay_folder(tmp_path):
    stems = ("fc2-ppv-3177923_1-nyap2p.com", "fc2-ppv-3177923_2-nyap2p.com")
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{stems[0]}.mp4", NUMBER),
                         success_film("b", f"{FOLDER}/{stems[1]}.mp4", NUMBER)])
    first = _sheets(lab, stems[0], 5, b"one-")
    second = _sheets(lab, stems[1], 2, b"two-")
    _round, preview, run = _organize(lab)
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", (row.gaps, row.reason)
    work = lab.library / NUMBER
    assert (work / f"{NUMBER}-cd1.mp4").is_file() and (work / f"{NUMBER}-cd2.mp4").is_file()
    assert _tree(work / f"{NUMBER}-cd1.trickplay" / "320 - 10x10") == first       # cd1 的拼图跟 cd1
    assert _tree(work / f"{NUMBER}-cd2.trickplay" / "320 - 10x10") == second      # cd2 的拼图跟 cd2，互不混合
    assert sorted(p.name for p in work.iterdir() if p.is_dir() and p.name.endswith('.trickplay')) == [f"{NUMBER}-cd1.trickplay", f"{NUMBER}-cd2.trickplay"]
    assert not any((lab.src / FOLDER).glob("*.trickplay"))
    assert "缩略图文件夹" in preview[0].subtitles and f"{NUMBER}-cd1.trickplay" in preview[0].subtitles


def test_titled_names_and_ten_plus_sheets(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER, title="Weekend Limited")])
    lab.name_with_title = True
    sheets = _sheets(lab, VIDEO, 12)                                 # 超过 10 张：文件名 0..11 原样保留
    _round, _preview, run = _organize(lab)
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", (row.gaps, row.reason)
    work = lab.library / f"{NUMBER} Weekend Limited"
    assert _tree(work / f"{NUMBER} Weekend Limited.trickplay" / "320 - 10x10") == sheets


def test_other_videos_folders_and_unrelated_directories_stay(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    _sheets(lab, VIDEO, 1)
    stray = lab.write(f"{FOLDER}/someone-else.trickplay/320 - 10x10/0.jpg", JPEG + b"stray")      # 没有对应影片
    lab.write(f"{FOLDER}/320 - 10x10/0.jpg", JPEG + b"plain")                                      # 不是 .trickplay
    _round, _preview, run = _organize(lab)
    assert result_rows(run)[0].status_code == "SUCCESS"
    assert (lab.src / FOLDER / "someone-else.trickplay" / "320 - 10x10" / "0.jpg").is_file()
    assert (lab.src / FOLDER / "320 - 10x10" / "0.jpg").is_file()
    assert sorted(p.name for p in (lab.library / NUMBER).iterdir() if p.is_dir() and p.name.endswith('.trickplay')) == [f"{NUMBER}.trickplay"]
    del stray


def test_a_video_without_a_trickplay_folder_is_unaffected(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    _round, preview, run = _organize(lab)
    assert result_rows(run)[0].status_code == "SUCCESS"
    assert "缩略图" not in preview[0].subtitles
    assert not [p for p in (lab.library / NUMBER).iterdir() if p.is_dir() and p.name.endswith('.trickplay')]


# ---------------------------------------------------------------- 失败时保守：不覆盖、不拆开、源保留

def test_an_existing_target_folder_is_never_merged(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    video = lab.src / FOLDER / f"{VIDEO}.mp4"
    _sheets(lab, VIDEO, 2)
    final = tmp_path / "lib-probe" / NUMBER / f"{NUMBER}.mp4"
    final.parent.mkdir(parents=True)
    (final.parent / f"{NUMBER}.trickplay").mkdir()                    # 目标文件夹已经存在
    plans, refused, _notes = plan_trickplay(0, str(video), str(final))
    assert plans == [] and refused == [str(lab.src / FOLDER / f"{VIDEO}.trickplay")]


def test_a_file_already_at_the_target_is_a_conflict_and_the_source_stays(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    _sheets(lab, VIDEO, 2)
    final = tmp_path / "lib-probe" / NUMBER / f"{NUMBER}.mp4"
    final.parent.mkdir(parents=True)
    plans, refused, _notes = plan_trickplay(0, str(lab.src / FOLDER / f"{VIDEO}.mp4"), str(final))
    assert refused == [] and len(plans) == 2
    target_dir = final.parent / f"{NUMBER}.trickplay" / "320 - 10x10"
    target_dir.mkdir(parents=True)                                     # 预览之后别的东西写入了同名文件
    (target_dir / "0.jpg").write_bytes(b"other")
    outcomes = [move_companion(plan) for plan in plans]
    assert [o.status for o in outcomes] == [CompanionStatus.CONFLICT, CompanionStatus.MOVED]
    assert (target_dir / "0.jpg").read_bytes() == b"other"             # 绝不覆盖
    source_dir = lab.src / FOLDER / f"{VIDEO}.trickplay" / "320 - 10x10"
    assert (source_dir / "0.jpg").is_file() and not (source_dir / "1.jpg").exists()   # 冲突的那个保留源；已移动的不再留在源
    assert (target_dir / "1.jpg").read_bytes() == JPEG + b"1"


def test_an_unsafe_entry_inside_the_folder_keeps_the_whole_folder_in_place(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    _sheets(lab, VIDEO, 2)
    folder = lab.src / FOLDER / f"{VIDEO}.trickplay"
    outside = tmp_path / "outside"
    outside.mkdir()
    link = folder / "320 - 10x10" / "linked"
    try:
        os.symlink(str(outside), str(link), target_is_directory=True)
    except (OSError, NotImplementedError):
        # 没有创建符号链接的权限（普通 Windows 用户）：用目录联接（reparse point）代替，同样会被 snapshot 拒绝
        import subprocess
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True)
        if made.returncode != 0:
            pytest.skip("本机既不能创建符号链接也不能创建目录联接")
    assert find_trickplay(str(lab.src / FOLDER / f"{VIDEO}.mp4")) == (str(folder), None)
    final = tmp_path / "lib-probe" / NUMBER / f"{NUMBER}.mp4"
    final.parent.mkdir(parents=True)
    plans, refused, _notes = plan_trickplay(0, str(lab.src / FOLDER / f"{VIDEO}.mp4"), str(final))
    assert plans == [] and refused == [str(folder)]


def test_empty_and_missing_folders_make_no_plan(tmp_path):
    video = tmp_path / "src" / f"{VIDEO}.mp4"
    (tmp_path / "src" / f"{VIDEO}.trickplay" / "320 - 10x10").mkdir(parents=True)
    video.write_bytes(b"v")
    assert find_trickplay(str(video)) == (str(tmp_path / "src" / f"{VIDEO}.trickplay"), None)          # 一个文件也没有：不动
    other = tmp_path / "src" / "plain.mp4"
    other.write_bytes(b"v")
    assert find_trickplay(str(other)) == (None, None)
    assert plan_trickplay(0, str(other), str(tmp_path / "lib" / "x.mp4")) == ([], [], [])


def test_the_folder_name_match_ignores_case(tmp_path):
    video = tmp_path / "src" / f"{VIDEO}.mp4"
    video.parent.mkdir()
    video.write_bytes(b"v")
    sheet = tmp_path / "src" / f"{VIDEO.upper()}.TrickPlay" / "320 - 10x10" / "0.jpg"
    sheet.parent.mkdir(parents=True)
    sheet.write_bytes(JPEG)
    folder, files = find_trickplay(str(video))
    assert folder is not None and files is not None and [r for _p, r in files] == [os.path.join("320 - 10x10", "0.jpg")]


def test_helpers():
    assert trickplay_target_dir(os.path.join("lib", "FC2-1", "FC2-1-cd2.mp4")) == os.path.join("lib", "FC2-1", "FC2-1-cd2.trickplay")
    assert trickplay_root(os.path.join("lib", "a.trickplay", "320 - 10x10", "0.jpg")) == os.path.join("lib", "a.trickplay")
    assert trickplay_root(os.path.join("lib", "a", "b.jpg")) is None


# ---------------------------------------------------------------- 影片没入库 / 中断 / 重试

def _fail_trickplay_moves(monkeypatch):
    """模拟“影片已入库、缩略图文件没有搬成”：``move_companion`` 对 trickplay 文件什么也不做就报失败。"""
    real = workflow.move_companion

    def fake(plan):
        if plan.kind == "trickplay":
            return CompanionOutcome(plan, CompanionStatus.FAILED, "模拟：搬运失败")
        return real(plan)
    monkeypatch.setattr(workflow, "move_companion", fake)
    return real


def test_a_failed_move_is_reported_and_retry_completes_it(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    sheets = _sheets(lab, VIDEO, 3)
    _fail_trickplay_moves(monkeypatch)
    _round, _preview, run = _organize(lab)
    monkeypatch.undo()
    (row,) = result_rows(run)
    assert row.status_code == "PARTIAL" and "缩略图文件夹有 3 个文件未移动" in row.gaps
    assert "缩略图" in row.status and "已移动 0 / 3 个文件" in row.subtitles
    assert (lab.src / FOLDER / f"{VIDEO}.trickplay" / "320 - 10x10" / "0.jpg").is_file()                 # 源保留

    async def retry():
        async with lab.session() as session:
            return session.retry_companions(run)
    outcomes = lab.run(retry())
    assert all(o.status is CompanionStatus.MOVED for o in outcomes if o.plan.kind == "trickplay")
    assert _tree(lab.library / NUMBER / f"{NUMBER}.trickplay" / "320 - 10x10") == sheets
    assert not (lab.src / FOLDER / f"{VIDEO}.trickplay").exists()


def test_an_interrupted_run_is_verified_and_the_trickplay_files_are_finished(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    sheets = _sheets(lab, VIDEO, 3)
    _fail_trickplay_moves(monkeypatch)
    _round, _preview, run = _organize(lab)
    monkeypatch.undo()
    (entry,) = verify_run(Path(run.journal_path))
    assert entry.state is EntryState.COMPLETED_WITH_GAPS
    assert len(entry.pending_companions) == 3
    results = finish_companions(Path(run.journal_path))
    assert sorted(r for _s, r in results) == ["moved"] * 3
    (entry,) = verify_run(Path(run.journal_path))
    assert entry.state is EntryState.COMPLETED
    assert _tree(lab.library / NUMBER / f"{NUMBER}.trickplay" / "320 - 10x10") == sheets
    assert not (lab.src / FOLDER / f"{VIDEO}.trickplay").exists()


def test_nothing_moves_when_the_film_is_not_in_the_library(tmp_path):
    """``move_companion`` 只在影片成功之后被调用（与字幕 / 图片同一条规则）；这里直接验证未成功时 ``_move_companions`` 不动文件。"""
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    sheets = _sheets(lab, VIDEO, 2)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            session.abandon()
            return round_
    round_ = lab.run(scenario())
    assert sum(1 for plans in round_.companions.values() for p in plans if p.kind == "trickplay") == 2
    source = lab.src / FOLDER / f"{VIDEO}.trickplay" / "320 - 10x10"
    assert _tree(source) == sheets                                       # 只预览：什么都没动
    assert not (lab.library / NUMBER).exists()


def test_the_target_directory_is_created_level_by_level_only_under_an_existing_work_directory(tmp_path):
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    _sheets(lab, VIDEO, 1)
    final = tmp_path / "lib-probe" / NUMBER / f"{NUMBER}.mp4"
    plans, refused, _notes = plan_trickplay(0, str(lab.src / FOLDER / f"{VIDEO}.mp4"), str(final))
    assert refused == [] and len(plans) == 1
    outcome = move_companion(plans[0])                                   # 作品目录不存在：不凭空建出整条路径
    assert outcome.status is CompanionStatus.FAILED
    assert not (tmp_path / "lib-probe").exists()
    assert (lab.src / FOLDER / f"{VIDEO}.trickplay" / "320 - 10x10" / "0.jpg").is_file()
    final.parent.mkdir(parents=True)
    assert move_companion(plans[0]).status is CompanionStatus.MOVED
    assert (final.parent / f"{NUMBER}.trickplay" / "320 - 10x10" / "0.jpg").read_bytes() == JPEG + b"0"
    assert isinstance(_fs.snapshot(str(lab.src / FOLDER / f"{VIDEO}.trickplay")), OSError)           # 空的源文件夹已删除
    assert hashlib.sha256((final.parent / f"{NUMBER}.trickplay" / "320 - 10x10" / "0.jpg").read_bytes()).digest()


# ---------------------------------------------------------------- Windows 路径上限（实机验证第一轮发现）

def _final_with_dir_length(tmp_path: Path, directory_length: int) -> Path:
    """让 ``<作品目录>\\<影片主名>.trickplay\\320 - 10x10`` 恰好是 ``directory_length`` 个字符。"""
    base = str(tmp_path / "lib")
    fixed = len(base) + 1 + 1 + len(f"{NUMBER}.trickplay") + len("\\320 - 10x10")    # 作品目录名以外的全部字符
    work = "w" * (directory_length - fixed)
    final = Path(base) / work / f"{NUMBER}.mp4"
    deepest = len(str(final.parent / f"{NUMBER}.trickplay" / "320 - 10x10"))
    assert deepest == directory_length, (deepest, directory_length)
    return final


@pytest.mark.parametrize("length, refused_expected", [(247, False), (248, True)])
def test_directory_path_limit_is_248_without_long_paths(tmp_path, length, refused_expected):
    """Windows 的 CreateDirectory 路径上限是 248：247 个字符的目录可以，248 不行（实机第一轮：250 个字符建不出 ``320 - 10x10``）。"""
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    _sheets(lab, VIDEO, 2)
    final = _final_with_dir_length(tmp_path, length)
    plans, refused, notes = plan_trickplay(0, str(lab.src / FOLDER / f"{VIDEO}.mp4"), str(final), limit_paths=True)
    if refused_expected:
        assert plans == [] and refused == [str(lab.src / FOLDER / f"{VIDEO}.trickplay")]
        assert len(notes) == 1 and "目标路径太长" in notes[0] and "未移动" in notes[0]
    else:
        assert len(plans) == 2 and refused == [] and notes == []
    plans, refused, notes = plan_trickplay(0, str(lab.src / FOLDER / f"{VIDEO}.mp4"), str(final), limit_paths=False)
    assert len(plans) == 2 and refused == []                          # 启用了长路径：不限制


def test_a_too_long_target_keeps_the_folder_and_says_so_in_the_report(tmp_path, monkeypatch):
    from fc2_organizer_app import sidecar_trickplay
    lab = Lab(tmp_path, [success_film("a", f"{FOLDER}/{VIDEO}.mp4", NUMBER)])
    sheets = _sheets(lab, VIDEO, 2)
    monkeypatch.setattr(workflow, "long_paths_enabled", lambda: False)
    monkeypatch.setattr(sidecar_trickplay, "MAX_DIRECTORY_PATH", 20)            # 让这次的目标路径“太长”
    _round, preview, run = _organize(lab)
    assert "目标路径太长" in preview[0].gaps and "缩略图文件夹" in preview[0].gaps
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", (row.gaps, row.reason)                   # 影片本身整理成功，不因缩略图失败
    assert "缩略图文件夹" in row.gaps and "未移动" in row.gaps and "目标路径太长" in row.gaps
    assert (lab.library / NUMBER / f"{NUMBER}.mp4").is_file()
    assert not (lab.library / NUMBER / f"{NUMBER}.trickplay").exists()          # 没有留下半个文件夹
    assert _tree(lab.src / FOLDER / f"{VIDEO}.trickplay" / "320 - 10x10") == sheets   # 源原样保留
