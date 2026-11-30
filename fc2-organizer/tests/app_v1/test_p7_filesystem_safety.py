"""Phase 7（Owner 合同 C2）：真实 Windows 文件系统上的整理安全矩阵——只使用 tmp_path 与本机回环 SMB 共享中的**专用测试子目录**
（合成文件），测试结束后删除该子目录；不触碰任何其它文件。

环境依赖：跨卷用例需要本机共享 ``\\\\127.0.0.1\\smb``（不可用时 SKIP，并在 Phase 7 报告中记为 NOT_RUN）；
ACL 用例使用 ``icacls``（当前用户对自己目录的 deny 规则，无需管理员）。磁盘写满与网络中断需要管理员权限创建小卷 / 停止共享，
本套件不覆盖，由 P4 的 errno 注入测试与 Phase 7 报告中的 BLOCKED 项说明。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from fc2_organizer.orchestration import BatchOutcome, ExecutionDisposition, PreviewState
from fc2_organizer_app.companions import CompanionStatus
from fc2_organizer_app.journal import EntryState, pending_runs, verify_run

from app_v1._support import Lab, success_film

SHARE = r"\\127.0.0.1\smb"
windows_only = pytest.mark.skipif(os.name != "nt", reason="Windows file-system semantics")


def _evidence(name: str, run=None, **extra) -> None:
    """若设置 FFCC_P7_EVIDENCE（JSONL 路径），记录该场景实际观察到的行为（Phase 7 证据）。"""
    target = os.environ.get("FFCC_P7_EVIDENCE")
    if not target:
        return
    import json
    record = {"scenario": name, **extra}
    if run is not None:
        record["outcome"] = run.result.outcome.value
        record["items"] = [{
            "disposition": i.disposition.value,
            "execution_status": i.execution_status.value if i.execution_status else None,
            "issue": None if i.issue is None else f"{i.issue.stage.value}/{i.issue.reason.value}",
            "failure": None if i.execution is None or i.execution.failure is None else
            f"{i.execution.failure.step.value}/{i.execution.failure.kind.value}/errno={i.execution.failure.errno}",
            "transfer_mode": None if i.execution is None or i.execution.transfer_mode is None else i.execution.transfer_mode.value,
            "leftover_temporaries": 0 if i.execution is None else len(i.execution.leftover_temporaries),
        } for i in run.result.items]
        record["companions"] = [o.status.value for o in run.companion_outcomes]
    with open(target, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def share_dir():
    if os.name != "nt" or not os.path.isdir(SHARE):
        pytest.skip("loopback SMB share not available (Phase 7 report: NOT_RUN)")
    path = Path(SHARE) / f"ffcc-p7-test-{uuid.uuid4().hex[:10]}"
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _organize(lab: Lab, *, select_all: bool = True):
    async def go():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            run = await session.execute(round_)
            return round_, run
    return lab.run(go())


@windows_only
def test_c2_cross_volume_move_verifies_content_before_removing_source(tmp_path, share_dir):
    library = share_dir / "library"
    library.mkdir()
    film = success_film("xv", "FC2-PPV-1000701.mp4", "FC2-1000701", size=3 * 1024 * 1024 + 17)
    lab = Lab(tmp_path, [film], library=library)
    lab.write("FC2-PPV-1000701.ja.srt", b"cross-volume-sub")
    expected = hashlib.sha256(film.content).hexdigest()
    round_, run = _organize(lab)
    _evidence("cross_volume", run)
    item = run.result.items[0]
    assert run.result.outcome is BatchOutcome.SUCCESS
    assert item.execution.transfer_mode.value == "cross_volume"     # 真实 EXDEV 回退
    assert _sha(Path(item.final_media_path)) == expected
    assert not (lab.src / film.filename).exists()
    assert [o.status for o in run.companion_outcomes] == [CompanionStatus.MOVED]
    assert (Path(item.target_directory) / (Path(item.final_media_path).stem + ".ja.srt")).read_bytes() == b"cross-volume-sub"
    assert not list(Path(item.target_directory).glob(".fc2tmp-*"))


@windows_only
def test_c2_existing_target_is_never_overwritten(tmp_path):
    lab = Lab(tmp_path, [success_film("ex", "FC2-PPV-1000702.mp4", "FC2-1000702")])

    async def go():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            item = round_.preview.items[0]
            # 预览之后、执行之前，目标位置被别的程序占用
            Path(item.target_directory).mkdir()
            Path(item.final_media_path).write_bytes(b"user's own file")
            return item, await session.execute(round_)

    item, run = lab.run(go())
    _evidence("existing_target", run)
    assert run.result.outcome is not BatchOutcome.SUCCESS
    assert Path(item.final_media_path).read_bytes() == b"user's own file"
    assert (lab.src / "FC2-PPV-1000702.mp4").exists()


@windows_only
def test_c2_unwritable_library_keeps_sources_intact(tmp_path):
    library = tmp_path / "ro-library"
    library.mkdir()
    lab = Lab(tmp_path, [success_film("ro", "FC2-PPV-1000703.mp4", "FC2-1000703")], library=library)
    lab.write("FC2-PPV-1000703.srt", b"s")
    user = os.environ["USERNAME"]
    subprocess.run(["icacls", str(library), "/deny", f"{user}:(W,AD,WD)"], check=True, capture_output=True)
    try:
        round_, run = _organize(lab)
    finally:
        subprocess.run(["icacls", str(library), "/remove:d", user], check=True, capture_output=True)
    _evidence("unwritable_library", run)
    item = run.result.items[0]
    assert item.disposition in (ExecutionDisposition.EXECUTED, ExecutionDisposition.NOT_READY)
    assert run.result.outcome is not BatchOutcome.SUCCESS
    assert (lab.src / "FC2-PPV-1000703.mp4").exists() and (lab.src / "FC2-PPV-1000703.srt").exists()
    assert list(library.iterdir()) == []
    assert item.issue is not None  # 明确的失败原因


@windows_only
def test_c2_locked_source_fails_explicitly_and_loses_nothing(tmp_path):
    film = success_film("lk", "FC2-PPV-1000704.mp4", "FC2-1000704", size=4096)
    lab = Lab(tmp_path, [film])
    source = lab.src / film.filename

    async def go():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            with open(source, "rb"):  # Windows：另一个打开的句柄（无 FILE_SHARE_DELETE）阻止移动 / 删除
                run = await session.execute(round_)
            return run

    run = lab.run(go())
    _evidence("locked_source", run)
    item = run.result.items[0]
    assert run.result.outcome is not BatchOutcome.SUCCESS
    assert item.issue is not None
    assert source.read_bytes() == film.content
    final = Path(item.final_media_path)
    # 允许“已写入目标但源未删除”（发布后无法删源），不允许源丢失或目标不完整
    if final.exists():
        assert final.read_bytes() == film.content


@windows_only
def test_c2_path_beyond_max_path_is_refused_with_a_clear_reason_and_loses_nothing(tmp_path):
    """EL-011：超过 260 字符的条目在执行前被排除并给出明确原因；未超限的同批条目照常整理。"""
    from fc2_organizer_app.report import preview_rows, result_rows
    from fc2_organizer_app.workflow import P4_TEMP_NAME_LENGTH, WINDOWS_MAX_PATH, long_paths_enabled
    if long_paths_enabled():
        pytest.skip("Windows long paths enabled on this machine: the limit does not apply")
    long_film = success_film("lpl", "FC2-PPV-1000705.mp4", "FC2-1000705")   # 7 位
    short_film = success_film("lps", "FC2-PPV-10705.mp4", "FC2-10705")      # 5 位：每条计划路径短 4 字符
    probe_lab = Lab(tmp_path / "probe", [long_film, short_film])

    async def plan(lab):
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            return await session.preview(discovery.items)

    probe = probe_lab.run(plan(probe_lab))
    def rel_max(item):
        paths = [item.final_media_path, item.nfo_target, item.poster_target, item.fanart_target, item.thumb_target]
        lengths = [len(p) for p in paths if p] + [len(item.target_directory) + 1 + P4_TEMP_NAME_LENGTH,
                                                  len(item.extrafanart_directory) + 1 + P4_TEMP_NAME_LENGTH]
        return max(lengths) - len(str(probe_lab.library))
    rel = {i.canonical_number: rel_max(i) for i in probe.preview.items}
    assert rel["FC2-1000705"] > rel["FC2-10705"]
    base = tmp_path / "w"
    pad = WINDOWS_MAX_PATH - rel["FC2-1000705"] - len(str(base)) - 1
    library = base / ("L" * pad)
    library.mkdir(parents=True)
    lab = Lab(tmp_path / "real", [long_film, short_film], library=library)

    async def go():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            return round_, await session.execute(round_)

    round_, run = lab.run(go())
    _evidence("beyond_max_path", run, library_path_length=len(str(library)), flagged=sorted(round_.path_too_long.values()))
    by_number = {i.canonical_number: i for i in run.result.items}
    long_item, short_item = by_number["FC2-1000705"], by_number["FC2-10705"]
    assert set(round_.path_too_long) == {long_item.index}
    assert long_item.disposition is ExecutionDisposition.NOT_SELECTED
    assert (lab.src / long_film.filename).read_bytes() == long_film.content       # 未被触碰
    assert short_item.execution_status.value == "success"                         # 同批其它条目照常
    assert "目标路径过长" in [r for r in preview_rows(round_) if r.number == "FC2-1000705"][0].reason
    assert "目标路径过长" in [r for r in result_rows(run) if r.number == "FC2-1000705"][0].reason


@windows_only
def test_c2_rerun_never_reorganizes_or_overwrites(tmp_path):
    film = success_film("rr", "FC2-PPV-1000706.mp4", "FC2-1000706")
    lab = Lab(tmp_path, [film])
    _round, first = _organize(lab)
    assert first.result.outcome is BatchOutcome.SUCCESS
    target = Path(first.result.items[0].final_media_path)
    original = target.read_bytes()
    # 同一批再次执行：源目录已空
    async def scan_only():
        async with lab.session() as session:
            return session.scan(str(lab.src))
    assert lab.run(scan_only()).items == ()
    # 用户又放入同号文件（内容不同）：预览阻塞，绝不覆盖
    (lab.src / film.filename).write_bytes(b"another copy")

    async def again():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            return await session.preview(discovery.items)

    round_ = lab.run(again())
    assert round_.preview.items[0].state is not PreviewState.READY
    assert target.read_bytes() == original
    assert (lab.src / film.filename).read_bytes() == b"another copy"


@windows_only
def test_c2_hard_kill_during_cross_volume_copy_leaves_verifiable_state(tmp_path, share_dir):
    library = share_dir / "library"
    library.mkdir()
    size = 192 * 1024 * 1024
    child = subprocess.Popen([sys.executable, str(Path(__file__).with_name("_crash_child.py")), str(tmp_path),
                              str(library), str(size)], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "PREVIEW-READY"
        deadline = time.time() + 60
        killed_during_copy = False
        while time.time() < deadline and child.poll() is None:
            if list(library.glob("*/.fc2tmp-*.part")):
                child.kill()  # Windows: TerminateProcess（不运行任何清理代码）
                killed_during_copy = True
                break
            time.sleep(0.005)
        child.wait(timeout=30)
    finally:
        if child.poll() is None:
            child.kill()
    if not killed_during_copy:
        pytest.skip("copy finished before the kill could land (Phase 7 report: NOT_RUN on this machine)")
    home = tmp_path / "home"
    pending = pending_runs(home)
    assert len(pending) == 1
    states = verify_run(pending[0])
    _evidence("hard_kill_cross_volume", None, verified_state=states[0].state.value, leftovers=len(states[0].leftover_temporaries), source_bytes=(tmp_path / "src" / "FC2-PPV-1000901.mp4").stat().st_size)
    assert len(states) == 1
    source = tmp_path / "src" / "FC2-PPV-1000901.mp4"
    assert source.exists() and source.stat().st_size == size        # 源未丢失
    assert states[0].state in (EntryState.DIRECTORY_ONLY, EntryState.NOT_STARTED)
    assert states[0].leftover_temporaries                           # 残留临时文件被报告，未被误判为成功
