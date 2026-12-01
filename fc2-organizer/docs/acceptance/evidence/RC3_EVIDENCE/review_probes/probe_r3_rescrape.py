"""R3 批量重刮探针（rescrape.py）。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider

S1 文件安全（确认有效）：扫描后出现的 NFO / 图片 / extrafanart 文件、extrafanart 为文件 / 空目录 / junction、
   既有候选稿 —— 一律不覆盖、不删除；视频不动。
S2（R3-06）来源本来就不提供 extrafanart 的影片：整理后永远被判为“缺附属文件”，每次“仅补缺失”都联网，结果 NOT_STARTED。
S3（R3-06）媒体库里已有空的 extrafanart 目录：每次都联网，且原因写成“需要补的文件在扫描之后已经出现”（与事实不符）。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path

import httpx

from fc2_organizer.images.transport import HttpxImageClient
from fc2_organizer_app.engines import ProgressEngine
from fc2_organizer_app.rescrape import rescrape, scan_library

from app_v1._support import Lab, success_film
from phase4_acceptance._corpus import image_url


def _organize(lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return await session.execute(round_)
    return lab.run(scenario())


def _run(lab, scan, mode="missing", **kw):
    engine = ProgressEngine(lab.sources.engine())
    client = HttpxImageClient(transport=httpx.MockTransport(lab.routes.handler))

    async def go():
        try:
            return await rescrape(scan.entries, engine=engine, image_client=client, mode=mode, **kw)
        finally:
            await client.aclose()
    return asyncio.run(go()), engine


def _snapshot(directory: Path):
    out = {}
    for dirpath, dirs, files in os.walk(directory):
        for name in files:
            p = Path(dirpath) / name
            out[str(p.relative_to(directory))] = (p.read_bytes(), p.stat().st_mtime_ns)
    return out


def test_s1_nothing_existing_is_ever_overwritten(tmp_path):
    films = [success_film(f"s{i}", f"FC2-PPV-{1400000 + i}.mp4", f"FC2-{1400000 + i}") for i in range(4)]
    lab = Lab(tmp_path, films)
    _organize(lab)
    lib = lab.library
    d = [lib / f"FC2-{1400000 + i}" for i in range(4)]
    import shutil
    # d0：删除全部附属文件；扫描后再放入用户文件
    for name in ("FC2-1400000.nfo", "poster.jpg", "fanart.jpg", "thumb.jpg"):
        (d[0] / name).unlink()
    shutil.rmtree(d[0] / "extrafanart")
    # d1：extrafanart 是一个文件
    shutil.rmtree(d[1] / "extrafanart")
    (d[1] / "extrafanart").write_bytes(b"USER-FILE")
    # d2：extrafanart 是指向别处空目录的 junction
    shutil.rmtree(d[2] / "extrafanart")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(d[2] / "extrafanart"), str(elsewhere)], check=True,
                   capture_output=True)
    # d3：refresh 的候选稿已存在
    (d[3] / "FC2-1400003.nfo.ffcc-candidate").write_bytes(b"OLD-CANDIDATE")
    scan = scan_library(str(lib))
    (d[0] / "poster.jpg").write_bytes(b"USER-POSTER")
    (d[0] / "extrafanart").mkdir()
    (d[0] / "extrafanart" / "fanart1.jpg").write_bytes(b"USER-EXTRA")
    before = _snapshot(lib)
    outcomes, _ = _run(lab, scan)
    outcomes += _run(lab, scan_library(str(lib)), mode="refresh")[0]
    after = _snapshot(lib)
    changed = [k for k, v in before.items() if after.get(k) != v]
    print("changed existing files:", changed)
    print("new files:", sorted(set(after) - set(before)))
    print("elsewhere:", os.listdir(elsewhere))
    for o in outcomes:
        print(Path(o.entry.directory).name, o.status_code, o.reason, [Path(p).name for p in o.written], o.kept, o.gaps)
    assert changed == []
    assert os.listdir(elsewhere) == []
    assert all((x / f"{x.name}.mp4").exists() for x in d)


def test_s2_film_without_extrafanart_is_never_complete_and_refetched_every_time(tmp_path):
    key = "nx"
    images = dict(poster=(image_url(key, "poster", 0),), fanart=(image_url(key, "fanart", 0),),
                  thumb=(image_url(key, "thumb", 0),), extra=())
    lab = Lab(tmp_path, [success_film(key, "FC2-PPV-1410000.mp4", "FC2-1410000", images=images)])
    run = _organize(lab)
    print("organize status:", run.result.items[0].execution_status)
    for attempt in range(2):
        scan = scan_library(str(lab.library))
        [entry] = scan.entries
        outcomes, engine = _run(lab, scan)
        print(f"run {attempt}: missing={entry.missing} complete={entry.complete} network_items={engine.started}",
              outcomes[0].status_code, outcomes[0].reason, outcomes[0].gaps)
        assert entry.missing == ("extrafanart",) and not entry.complete
        assert engine.started == 1 and outcomes[0].status_code == "NOT_STARTED"


def test_s3_existing_empty_extrafanart_dir_misleading_reason(tmp_path):
    lab = Lab(tmp_path, [success_film("ee", "FC2-PPV-1420000.mp4", "FC2-1420000")])
    _organize(lab)
    import shutil
    d = lab.library / "FC2-1420000"
    shutil.rmtree(d / "extrafanart")
    (d / "extrafanart").mkdir()                      # 例如其它刮削器留下的空目录
    for attempt in range(2):
        outcomes, engine = _run(lab, scan_library(str(lab.library)))
        print(f"run {attempt}:", outcomes[0].status_code, outcomes[0].reason, "network_items =", engine.started)
        assert engine.started == 1
        assert "扫描之后已经出现" in outcomes[0].reason
