"""R3 执行日志身份（B03）探针：真实整理一次 → 日志中的 target_identity 能识别同大小替换（不依赖 source_identity 回退）；
target_real 能识别“路径经过的 junction 被改指向”。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from fc2_organizer_app.journal import EntryState, clean_incomplete, verify_run

from app_v1._support import Lab, success_film


def test_target_identity_recorded_by_a_real_run_detects_same_size_replacement(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1600001.mp4", "FC2-1600001")])

    async def scenario():
        async with lab.session() as session:
            d = session.scan(str(lab.src))
            r = await session.preview(d.items, discovery=d)
            return await session.execute(r)
    run = lab.run(scenario())
    path = Path(run.journal_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    entry = data["entries"][0]
    print("journal keys:", sorted(entry))
    assert "target_identity" in entry and "source_identity" in entry and "target_real" in entry
    entry["source_identity"] = None          # 只留 target_identity（模拟跨卷：源身份不可用于比对）
    path.write_text(json.dumps(data), encoding="utf-8")
    [v] = verify_run(path)
    assert v.state is EntryState.COMPLETED and v.identity_checked
    target = Path(entry["target_media_path"])
    size = target.stat().st_size
    target.unlink()
    target.write_bytes(b"Z" * size)
    [v] = verify_run(path)
    print("after same-size replacement:", v.state)
    assert v.state is EntryState.TARGET_REPLACED


def test_target_real_detects_a_retargeted_junction_in_the_path(tmp_path):
    real_a = tmp_path / "volA"
    real_b = tmp_path / "volB"
    for r in (real_a, real_b):
        (r / "FC2-9").mkdir(parents=True)
    (real_b / "FC2-9" / (".fc2tmp-" + "b" * 32 + ".part")).write_bytes(b"other")
    lib = tmp_path / "lib"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(lib), str(real_a)], check=True, capture_output=True)
    src = tmp_path / "s.mp4"
    src.write_bytes(b"12345")
    target_dir = lib / "FC2-9"
    entry = {"index": 0, "source_path": str(src), "source_size": 5, "target_directory": str(target_dir),
             "target_real": os.path.realpath(str(target_dir)),
             "target_media_path": str(target_dir / "FC2-9.mp4"), "artifacts": [], "companions": []}
    home = tmp_path / "home"
    (home / "journal").mkdir(parents=True)
    path = home / "journal" / "run-20260101-000000-0000000a.json"
    path.write_text(json.dumps({"state": "started", "owner_pid": 0, "entries": [entry]}), encoding="utf-8")
    os.rmdir(lib)                                         # 删除 junction 本身
    subprocess.run(["cmd", "/c", "mklink", "/J", str(lib), str(real_b)], check=True, capture_output=True)
    result = clean_incomplete(path)
    print(result)
    assert (real_b / "FC2-9").exists() and "实际位置" in result[0][1]
