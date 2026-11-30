"""rc3 工作包 C：已入库作品批量重刮 / 资料补全（真实 P4 链路 + 脚本化来源 + 合成文件）。"""

from __future__ import annotations

import asyncio
import os
import threading
from pathlib import Path

import httpx
import pytest

from fc2_organizer.images.transport import HttpxImageClient
from fc2_organizer_app.engines import ProgressEngine
from fc2_organizer_app.rescrape import CANDIDATE_SUFFIX, RescrapeError, rescrape, scan_library

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes


def _organize(lab: Lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return await session.execute(round_)
    return lab.run(scenario())


def _snapshot(directory: Path) -> dict[str, tuple[bytes, int]]:
    out = {}
    for dirpath, _dirs, files in os.walk(directory):
        for name in files:
            path = Path(dirpath) / name
            out[str(path.relative_to(directory))] = (path.read_bytes(), path.stat().st_mtime_ns)
    return out


def _run(lab: Lab, scan, mode="missing", **kw):
    engine = ProgressEngine(lab.sources.engine())
    client = HttpxImageClient(transport=httpx.MockTransport(lab.routes.handler))

    async def go():
        try:
            return await rescrape(scan.entries, engine=engine, image_client=client, mode=mode, **kw)
        finally:
            await client.aclose()
    return asyncio.run(go()), engine


def _films():
    return [success_film(f"r{i}", f"FC2-PPV-{1200000 + i}.mp4", f"FC2-{1200000 + i}") for i in range(3)]


def test_c01_scan_is_read_only_and_classifies_entries(tmp_path):
    lab = Lab(tmp_path, _films())
    _organize(lab)
    lib = lab.library
    (lib / "FC2-1200000" / "poster.jpg").unlink()
    (lib / "loose").mkdir()
    (lib / "loose" / "FC2-PPV-1299999.mp4").write_bytes(b"v")          # 不在整理布局中
    (lib / "misc").mkdir()
    (lib / "misc" / "holiday.mp4").write_bytes(b"v")                   # 无法识别番号
    before = _snapshot(lib)
    scan = scan_library(str(lib))
    assert _snapshot(lib) == before                                   # 只读
    states = {Path(e.media_path).name: e.state for e in scan.entries}
    assert states["FC2-1200000.mp4"] == "organized"
    assert states["FC2-PPV-1299999.mp4"] == "not_organized"
    assert states["holiday.mp4"] == "unrecognized"
    first = next(e for e in scan.entries if Path(e.media_path).name == "FC2-1200000.mp4")
    assert first.missing == ("poster",)
    assert sum(e.complete for e in scan.entries) == 2


def test_c02_missing_mode_only_creates_absent_files_and_never_touches_existing_ones(tmp_path):
    lab = Lab(tmp_path, _films())
    _organize(lab)
    lib = lab.library
    d0 = lib / "FC2-1200000"
    (d0 / "poster.jpg").unlink()
    (d0 / "FC2-1200000.nfo").unlink()
    (d0 / "fanart.jpg").write_bytes(b"USER-EDITED-FANART")             # 用户改过的图片：不得覆盖
    before = _snapshot(lib)
    scan = scan_library(str(lib))
    outcomes, engine = _run(lab, scan)
    by_dir = {Path(o.entry.directory).name: o for o in outcomes}
    assert by_dir["FC2-1200000"].status_code == "SUCCESS"
    assert sorted(Path(p).name for p in by_dir["FC2-1200000"].written) == ["FC2-1200000.nfo", "poster.jpg"]
    assert (d0 / "fanart.jpg").read_bytes() == b"USER-EDITED-FANART"
    after = _snapshot(lib)
    for name, value in before.items():
        assert after[name] == value, f"已有文件被改动：{name}"                # 字节与修改时间都不变
    assert set(after) - set(before) == {os.path.join("FC2-1200000", "FC2-1200000.nfo"),
                                       os.path.join("FC2-1200000", "poster.jpg")}
    assert engine.started == 1                                       # 已完整的两个条目不联网
    assert {o.status_code for o in outcomes if o is not by_dir["FC2-1200000"]} == {"NOT_STARTED"}
    assert (d0 / "FC2-1200000.mp4").exists()                         # 视频未移动 / 未改名


def test_c02_nfo_only_and_images_only_modes(tmp_path):
    lab = Lab(tmp_path, _films())
    _organize(lab)
    d0 = lab.library / "FC2-1200000"
    (d0 / "poster.jpg").unlink()
    (d0 / "FC2-1200000.nfo").unlink()
    outcomes, _ = _run(lab, scan_library(str(lab.library)), mode="nfo")
    assert (d0 / "FC2-1200000.nfo").exists() and not (d0 / "poster.jpg").exists()
    outcomes, _ = _run(lab, scan_library(str(lab.library)), mode="images")
    assert (d0 / "poster.jpg").exists()


def test_c02_selected_entries_only(tmp_path):
    lab = Lab(tmp_path, _films())
    _organize(lab)
    for i in range(3):
        (lab.library / f"FC2-{1200000 + i}" / "poster.jpg").unlink()
    scan = scan_library(str(lab.library))
    chosen = {e.index for e in scan.entries if Path(e.media_path).name == "FC2-1200001.mp4"}
    outcomes, engine = _run(lab, scan, selected=chosen)
    assert [Path(o.entry.media_path).name for o in outcomes] == ["FC2-1200001.mp4"]
    assert engine.started == 1
    assert (lab.library / "FC2-1200001" / "poster.jpg").exists()
    assert not (lab.library / "FC2-1200000" / "poster.jpg").exists()


def test_c03_refresh_never_overwrites_the_nfo_and_writes_a_candidate(tmp_path):
    lab = Lab(tmp_path, _films())
    _organize(lab)
    nfo = lab.library / "FC2-1200000" / "FC2-1200000.nfo"
    nfo.write_text("<movie><title>用户手工修改的标题</title></movie>", encoding="utf-8")
    original = nfo.read_bytes()
    scan = scan_library(str(lab.library))
    chosen = {e.index for e in scan.entries if Path(e.media_path).name == "FC2-1200000.mp4"}
    outcomes, _ = _run(lab, scan, mode="refresh", selected=chosen)
    [outcome] = outcomes
    assert nfo.read_bytes() == original
    assert outcome.candidate == str(nfo) + CANDIDATE_SUFFIX
    assert Path(outcome.candidate).read_bytes() != original
    assert any(change.startswith("title") for change in outcome.changes)
    # 再次刷新：候选稿也不覆盖，改用 -2
    outcomes, _ = _run(lab, scan_library(str(lab.library)), mode="refresh", selected=chosen)
    assert outcomes[0].candidate == str(nfo) + CANDIDATE_SUFFIX + "-2"


def test_c03_source_without_poster_is_not_a_transfer_failure(tmp_path):
    film = success_film("np", "FC2-PPV-1210000.mp4", "FC2-1210000", images={})
    lab = Lab(tmp_path, [film])
    _organize(lab)
    d = lab.library / "FC2-1210000"
    assert not (d / "poster.jpg").exists()
    outcomes, _ = _run(lab, scan_library(str(lab.library)), mode="images")
    assert outcomes[0].status_code == "NOT_STARTED"
    assert any("来源未提供" in gap for gap in outcomes[0].gaps)


def test_c_metadata_failure_is_reported_and_writes_nothing(tmp_path):
    films = _films()
    lab = Lab(tmp_path, films)
    _organize(lab)
    (lab.library / "FC2-1200000" / "poster.jpg").unlink()
    lab.sources = type(lab.sources)([with_outcomes(f, {s: (fail_outcome("NOT_FOUND"),) for s in
                                                       ("fc2db_net", "javdb", "av123")}) for f in films])
    before = _snapshot(lab.library)
    outcomes, _ = _run(lab, scan_library(str(lab.library)))
    assert [o.status_code for o in outcomes if o.entry.missing] == ["FAILED"]
    assert _snapshot(lab.library) == before


def test_c_duplicate_numbers_are_blocked(tmp_path):
    lab = Lab(tmp_path, _films())
    _organize(lab)
    copy = lab.library / "sub" / "FC2-1200000"
    copy.mkdir(parents=True)
    (copy / "FC2-1200000.mkv").write_bytes(b"v")
    scan = scan_library(str(lab.library))
    dup = [e for e in scan.entries if e.number == "FC2-1200000"]
    assert {e.state for e in dup} == {"duplicate"}
    outcomes, engine = _run(lab, scan)
    assert {o.status_code for o in outcomes if o.entry.number == "FC2-1200000"} == {"BLOCKED"}


def test_c_stop_before_a_chunk_cancels_the_rest(tmp_path):
    lab = Lab(tmp_path, _films())
    _organize(lab)
    for i in range(3):
        (lab.library / f"FC2-{1200000 + i}" / "poster.jpg").unlink()
    stop = threading.Event()
    stop.set()
    outcomes, engine = _run(lab, scan_library(str(lab.library)), stop=stop)
    assert {o.status_code for o in outcomes} == {"CANCELLED"} and engine.started == 0


def test_c_rescrape_is_mutually_exclusive_with_another_writer(tmp_path):
    from fc2_organizer_app.locks import directory_lock
    lab = Lab(tmp_path, _films())
    _organize(lab)
    (lab.library / "FC2-1200000" / "poster.jpg").unlink()
    scan = scan_library(str(lab.library))
    with directory_lock(str(lab.library)):
        with pytest.raises(RescrapeError, match="另一个"):
            _run(lab, scan, library_root=str(lab.library))


def test_c03_a_file_created_after_the_scan_is_never_overwritten(tmp_path):
    # 红孪生 M09 揭示：只补“扫描时缺失”的文件时，覆盖与否只在“扫描之后、写入之前出现同名文件”时可区分。
    lab = Lab(tmp_path, _films())
    _organize(lab)
    poster = lab.library / "FC2-1200000" / "poster.jpg"
    poster.unlink()
    scan = scan_library(str(lab.library))
    poster.write_bytes(b"USER-PUT-THIS-HERE")            # 用户 / 其它刮削器在扫描之后放入
    outcomes, _ = _run(lab, scan)
    [outcome] = [o for o in outcomes if o.entry.missing]
    assert poster.read_bytes() == b"USER-PUT-THIS-HERE"
    assert str(poster) in outcome.kept and outcome.status_code == "NOT_STARTED"
