"""G2 / G3 独立审核发现的回归测试：中断与取消、核验完整性、标记已核验、恢复动作、字幕与合并语义、命令行入口。

全部只作用于 ``tmp_path`` 中的合成文件。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fc2_organizer.execution import ExecutionStatus
from fc2_organizer.orchestration import ExecutionDisposition
from fc2_organizer_app.companions import CompanionOutcome, CompanionStatus
from fc2_organizer_app.journal import (
    EntryState,
    RunJournal,
    clean_incomplete,
    finish_companions,
    mark_reviewed,
    pending_runs,
    verify_run,
)
from fc2_organizer_app.workflow import (
    OrganizerSession,
    RunResult,
    WorkflowError,
    _wlen,
    check_paths,
    film_in_library,
)

from app_v1._support import Lab, success_film

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- G2-02 取消

def test_g2_02_cancel_stops_the_batch_between_items_and_finishes_the_journal(tmp_path):
    films = [success_film(f"f{i}", f"FC2-PPV-{1100000 + i}.mp4", f"FC2-{1100000 + i}") for i in range(12)]
    lab = Lab(tmp_path, films)
    lab.write("FC2-PPV-1100000.srt", b"sub-0")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            task = asyncio.ensure_future(session.execute(round_))
            while not session.executing:
                await asyncio.sleep(0.001)
            assert session.request_cancel()
            return await task

    run = lab.run(scenario())
    dispositions = [item.disposition for item in run.result.items]
    assert ExecutionDisposition.CANCELLED in dispositions          # 停在条目之间
    for item in run.result.items:
        if item.disposition is ExecutionDisposition.CANCELLED:
            assert os.path.exists(item.source_path)                 # 未执行的源文件原样保留
        if film_in_library(item):
            assert not os.path.exists(item.source_path)
    assert pending_runs(lab.home) == []                             # 日志正常结束，不是“中断”
    assert run.result.outcome.value != "success"


# ---------------------------------------------------------------- G2-01 核验完整性 + 恢复动作

def _journal(tmp_path, *, media=True, nfo=False, sub_moved=False, temp=False, other=False, running=False):
    src = tmp_path / "src"
    lib = tmp_path / "lib" / "FC2-1" / "FC2-1.mp4"
    src.mkdir(exist_ok=True)
    lib.parent.mkdir(parents=True, exist_ok=True)
    source = src / "FC2-PPV-1.mp4"
    sub_source = src / "FC2-PPV-1.zh.srt"
    sub_target = lib.with_name("FC2-1.zh.srt")
    nfo_path = lib.with_name("FC2-1.nfo")
    if media:
        lib.write_bytes(b"x" * 10)
    else:
        source.write_bytes(b"x" * 10)
    if nfo:
        nfo_path.write_text("<movie/>", encoding="utf-8")
    if sub_moved:
        sub_target.write_bytes(b"s")
    else:
        sub_source.write_bytes(b"s")
    if temp:
        (lib.parent / (".fc2tmp-" + "a" * 32 + ".part")).write_bytes(b"partial")
    if other:
        (lib.parent / "user-note.txt").write_text("keep", encoding="utf-8")
    entry = {"index": 0, "source_path": str(source), "source_size": 10, "target_directory": str(lib.parent),
             "target_media_path": str(lib), "artifacts": [str(nfo_path)],
             "companions": [{"source": str(sub_source), "target": str(sub_target)}]}
    journal = RunJournal(tmp_path / "home", [entry], library_root=str(tmp_path / "lib"), label="t")
    if not running:
        _crashed(journal.path)      # 默认模拟“进程已崩溃”的日志
    return journal.path, entry


def test_g2_01_media_moved_but_nfo_and_subtitle_missing_is_not_reported_complete(tmp_path):
    path, entry = _journal(tmp_path, media=True, nfo=False, sub_moved=False)
    [verified] = verify_run(path)
    assert verified.state is EntryState.COMPLETED_WITH_GAPS
    assert verified.missing_artifacts == tuple(entry["artifacts"])
    assert verified.pending_companions == (entry["companions"][0]["source"],)


def test_g2_01_fully_finished_entry_is_complete(tmp_path):
    path, _ = _journal(tmp_path, media=True, nfo=True, sub_moved=True)
    assert verify_run(path)[0].state is EntryState.COMPLETED


def test_finish_companions_moves_the_pending_subtitle_without_overwriting(tmp_path):
    path, entry = _journal(tmp_path, media=True, nfo=True, sub_moved=False)
    results = finish_companions(path)
    assert results and results[0][1] == CompanionStatus.MOVED.value
    assert Path(entry["companions"][0]["target"]).read_bytes() == b"s"
    assert not Path(entry["companions"][0]["source"]).exists()
    assert verify_run(path)[0].state is EntryState.COMPLETED


def _crashed(path):
    """把日志改成“所属进程已不存在”的崩溃状态（测试进程自己的 PID 会被视为仍在运行）。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    data["owner_pid"] = 0
    path.write_text(json.dumps(data), encoding="utf-8")


def test_clean_incomplete_removes_only_own_temporaries(tmp_path):
    path, entry = _journal(tmp_path, media=False, temp=True)
    _crashed(path)
    assert verify_run(path)[0].state is EntryState.DIRECTORY_ONLY
    results = clean_incomplete(path)
    assert "已删除本软件" in results[0][1]
    assert not Path(entry["target_directory"]).exists()
    assert Path(entry["source_path"]).read_bytes() == b"x" * 10      # 源文件不受影响


def test_g2d_01_clean_incomplete_never_deletes_user_files_named_like_planned_artifacts(tmp_path):
    # 审核者反例：崩溃后另一个刮削器 / 用户在同名目录放入了 NFO / 图片——它们不是本软件写的，必须保留
    path, entry = _journal(tmp_path, media=False, nfo=True, temp=True)
    _crashed(path)
    directory = Path(entry["target_directory"])
    (directory / "poster.jpg").write_bytes(b"user-poster")
    results = clean_incomplete(path)
    assert (directory / "FC2-1.nfo").read_text(encoding="utf-8") == "<movie/>"
    assert (directory / "poster.jpg").read_bytes() == b"user-poster"
    assert not any(n.startswith(".fc2tmp-") for n in os.listdir(directory))
    assert "未删除" in results[0][1] and "poster.jpg" in results[0][1]


def test_g2d_06_running_journal_is_not_pending_and_recovery_refuses_it(tmp_path):
    path, entry = _journal(tmp_path, media=False, temp=True, running=True)   # owner_pid = 本测试进程（仍在运行）
    assert pending_runs(tmp_path / "home") == []
    assert pending_runs(tmp_path / "home", include_active=True) == [path]
    assert "未做任何操作" in clean_incomplete(path)[0][1]
    mark_reviewed(path)
    assert json.loads(path.read_text(encoding="utf-8"))["state"] == "started"
    assert Path(entry["target_directory"]).exists()


def test_g2_06_finished_incomplete_runs_stay_visible(tmp_path):
    path, _ = _journal(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["state"] = "finished_incomplete"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert pending_runs(tmp_path / "home") == [path]


def test_g2d_05_finish_companions_skips_a_different_file_at_the_same_path(tmp_path):
    path, entry = _journal(tmp_path, media=True, nfo=True, sub_moved=False)
    _crashed(path)
    Path(entry["companions"][0]["source"]).write_bytes(b"a different, longer file")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["companions"][0]["size"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    assert "不一致" in finish_companions(path)[0][1]
    assert Path(entry["companions"][0]["source"]).exists()


def test_clean_incomplete_never_deletes_other_files(tmp_path):
    path, entry = _journal(tmp_path, media=False, temp=True, other=True)
    results = clean_incomplete(path)
    assert "未删除" in results[0][1] and "user-note.txt" in results[0][1]
    assert (Path(entry["target_directory"]) / "user-note.txt").read_text(encoding="utf-8") == "keep"


# ---------------------------------------------------------------- G2-03 标记已核验

def test_g2_03_mark_reviewed_removes_the_run_from_pending_and_keeps_the_file(tmp_path):
    path, _ = _journal(tmp_path)
    assert pending_runs(tmp_path / "home") == [path]
    mark_reviewed(path)
    assert pending_runs(tmp_path / "home") == []
    assert json.loads(path.read_text(encoding="utf-8"))["state"] == "reviewed"


def test_g2_03_unreadable_journal_is_renamed_not_deleted(tmp_path):
    path, _ = _journal(tmp_path)
    path.write_text("{broken", encoding="utf-8")
    assert pending_runs(tmp_path / "home") == [path]
    mark_reviewed(path)
    assert pending_runs(tmp_path / "home") == []
    assert path.with_name(path.name + ".unreadable").exists()


# ---------------------------------------------------------------- G2-04 / G2-05

def test_g2_04_partial_with_media_in_library_counts_as_in_library(tmp_path):
    target = tmp_path / "lib.mp4"
    target.write_bytes(b"x")
    item = SimpleNamespace(disposition=ExecutionDisposition.EXECUTED, execution_status=ExecutionStatus.PARTIAL,
                           final_media_path=str(target), source_path=str(tmp_path / "gone.mp4"))
    assert film_in_library(item)
    item.source_path = str(target)          # 源仍在 = 影片尚未入库
    assert not film_in_library(item)


def test_g2_05_merge_replaces_the_retried_items_companion_outcomes(tmp_path):
    plan = lambda i: SimpleNamespace(item_index=i)  # noqa: E731
    first = RunResult(SimpleNamespace(items=[]), [CompanionOutcome(plan(1), CompanionStatus.SKIPPED_FILM_NOT_DONE, ""),
                                                  CompanionOutcome(plan(2), CompanionStatus.MOVED, "")])
    retry = RunResult(SimpleNamespace(items=[SimpleNamespace(index=1)]),
                      [CompanionOutcome(plan(1), CompanionStatus.MOVED, "")])
    session = OrganizerSession.__new__(OrganizerSession)
    import fc2_organizer_app.workflow as workflow
    original = workflow.merge_retry
    workflow.merge_retry = lambda a, b: SimpleNamespace(items=[])
    try:
        merged = session.merge(first, retry)
    finally:
        workflow.merge_retry = original
    assert sorted((o.plan.item_index, o.status) for o in merged.companion_outcomes) == [
        (1, CompanionStatus.MOVED), (2, CompanionStatus.MOVED)]


# ---------------------------------------------------------------- G2-08 / G2-11

def test_g2_08_path_length_counts_utf16_code_units():
    assert _wlen("a" * 10) == 10
    assert _wlen("𠀀" * 10) == 20   # 非 BMP 字符在 Windows 路径中占 2 个码元


def test_g2_11_library_inside_source_is_rejected(tmp_path):
    (tmp_path / "src" / "lib").mkdir(parents=True)
    with pytest.raises(WorkflowError):
        check_paths(str(tmp_path / "src"), str(tmp_path / "src" / "lib"))
    with pytest.raises(WorkflowError):
        check_paths(str(tmp_path / "src" / "lib"), str(tmp_path / "src"))
    with pytest.raises(WorkflowError):
        check_paths(str(tmp_path / "src"), str(tmp_path / "src"))


# ---------------------------------------------------------------- G3-04 / G3-12 命令行入口（真实子进程）

def _cli(tmp_path, *args, encoding=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["PYTHONPATH"] = os.pathsep.join(str(ROOT / p) for p in ("src",))
    if encoding:
        env["PYTHONIOENCODING"] = encoding
    return subprocess.run([sys.executable, "-m", "fc2_organizer_app", "--home", str(tmp_path / "home"), *args],
                          capture_output=True, env=env, timeout=120)


def test_g3_04_cli_output_survives_a_gbk_pipe_with_unencodable_names(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "FC2-PPV-1234567 ♡ canción.mp4").write_bytes(b"x")
    completed = _cli(tmp_path, "scan", str(src), encoding="gbk")
    assert completed.returncode == 0, completed.stderr.decode("gbk", "replace")[-500:]
    assert b"1234567" in completed.stdout


def test_g3_12_cli_config_verify_and_mark_reviewed(tmp_path):
    library = tmp_path / "library"
    library.mkdir()
    assert _cli(tmp_path, "config", "--library", str(library)).returncode == 0
    bad = _cli(tmp_path, "config", "--amane-url", "http://192.168.1.5:8000")
    assert bad.returncode == 1 and "Amane" in bad.stderr.decode("utf-8", "replace")
    path, _ = _journal(tmp_path)
    out = _cli(tmp_path, "verify")
    assert out.returncode == 0 and b"completed_with_gaps" in out.stdout
    assert _cli(tmp_path, "verify", "--mark-reviewed").returncode == 0
    import locale
    text = _cli(tmp_path, "verify").stdout.decode(locale.getencoding(), "replace")   # 管道输出使用系统代码页
    assert "没有未正常结束的执行记录" in text


# ---------------------------------------------------------------- G3-05 图形界面：损坏的配置

def test_g3_05_gui_reports_a_damaged_settings_file_instead_of_exiting_silently(tmp_path, monkeypatch):
    tkinter = pytest.importorskip("tkinter")
    from fc2_organizer_app import gui
    home = tmp_path / "home"
    home.mkdir()
    (home / "settings.json").write_text("{not json", encoding="utf-8")
    asked = []
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: asked.append(a) or False)
    try:
        assert gui.run_gui(home) == 1
    except tkinter.TclError:
        pytest.skip("no display")
    assert asked and "settings.json" in asked[0][1]
    assert (home / "settings.json").exists()      # 用户拒绝时不改动


# ---------------------------------------------------------------- G2-02（审核者 E3 的复现）：中断落在事件循环上

def test_g2_02_interrupt_reaching_the_event_loop_stops_the_worker_thread_after_the_current_item(tmp_path, monkeypatch):
    import _thread
    import threading
    import time

    import fc2_organizer.execution.executor as executor_mod

    films = [success_film(f"i{n}", f"FC2-PPV-120000{n}.mp4", f"FC2-120000{n}") for n in range(5)]
    lab = Lab(tmp_path, films)
    original = executor_mod.transfer_media
    moved = []

    def slow(*args, **kwargs):
        time.sleep(0.6)
        out = original(*args, **kwargs)
        moved.append(time.monotonic())
        return out

    monkeypatch.setattr(executor_mod, "transfer_media", slow)
    interrupted = {}

    async def go():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            threading.Timer(0.9, _thread.interrupt_main).start()        # 用户按下 Ctrl+C
            await session.execute(round_)

    with pytest.raises(KeyboardInterrupt):
        asyncio.run(go())
    interrupted["at"] = time.monotonic()
    time.sleep(1.5)                                    # 若线程仍在后台运行，这段时间内会继续移动文件
    assert len(moved) <= 2, moved                      # 中断时正在处理的条目完成后即停止
    assert all(t <= interrupted["at"] for t in moved)  # 调用方拿到中断之后，没有任何文件再被移动
    remaining = [f for f in lab.tree(lab.src) if f.endswith(".mp4")]
    assert len(remaining) == 5 - len(moved)


# ---------------------------------------------------------------- G2 第二轮 delta

def test_g2d2_01_pid_reused_by_another_process_does_not_hide_the_crash(tmp_path):
    # 记录的 PID 仍存活（这里用本测试进程模拟一个“无关的复用进程”），但创建时间不同 = 原进程已不在
    path, entry = _journal(tmp_path, media=False, temp=True, running=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["owner_created"] = 1                      # 与当前进程的真实创建时间不同
    path.write_text(json.dumps(data), encoding="utf-8")
    assert pending_runs(tmp_path / "home") == [path]
    assert "已删除本软件" in clean_incomplete(path)[0][1]


def test_g2d2_03_stop_requested_before_execute_starts_is_honoured(tmp_path):
    films = [success_film(f"s{i}", f"FC2-PPV-{1300000 + i}.mp4", f"FC2-{1300000 + i}") for i in range(4)]
    lab = Lab(tmp_path, films)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            session.request_cancel()                       # 例如：刚点了“确认整理”就关窗
            return await session.execute(round_)

    run = lab.run(scenario())
    assert all(item.disposition is ExecutionDisposition.CANCELLED for item in run.result.items)
    assert len([f for f in lab.tree(lab.src) if f.endswith(".mp4")]) == 4


def test_g2d3_01_incomplete_run_of_another_live_session_is_not_touched(tmp_path):
    # 另一个仍在运行的会话（这里用父进程模拟，取其真实创建时间）留下的 finished_incomplete 记录：恢复动作必须拒绝
    from fc2_organizer_app.journal import _process_identity
    path, entry = _journal(tmp_path, media=True, nfo=True, sub_moved=False)
    state, created = _process_identity(os.getppid())
    if state != "alive" or created is None:
        pytest.skip("parent process identity not readable")
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(state="finished_incomplete", owner_pid=os.getppid(), owner_created=created)
    path.write_text(json.dumps(data), encoding="utf-8")
    assert pending_runs(tmp_path / "home") == [path]                    # 仍然列出（可见）
    message = finish_companions(path)[0][1]
    assert "另一个正在运行" in message
    assert Path(entry["companions"][0]["source"]).exists()             # 字幕没有被移动


def test_g2d3_02_unknown_owner_gives_manual_guidance(tmp_path, monkeypatch):
    import fc2_organizer_app.journal as journal
    path, _ = _journal(tmp_path, media=False, temp=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["owner_pid"] = 4242
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(journal, "_process_identity", lambda pid: ("unknown", None))
    assert pending_runs(tmp_path / "home") == [path]                    # 不隐藏
    assert "手工处理" in clean_incomplete(path)[0][1]
