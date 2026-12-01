"""R3 字幕归属（B02）探针：只读 scan_companions 的边界情况。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider
"""

from __future__ import annotations

from fc2_organizer_app.companions import UNATTRIBUTED_OUTSIDE, UNATTRIBUTED_TAG, scan_companions


def _mk(d, *names):
    d.mkdir(parents=True, exist_ok=True)
    for n in names:
        (d / n).write_bytes(b"x")


def _names(paths):
    return sorted(p.split("\\")[-1] for p in paths)


def test_edges(tmp_path):
    d = tmp_path / "d"
    _mk(d, "a.mp4", "a.mkv", "a.srt",                    # 两个同主名视频 → 歧义
        "b.mp4", "b.zh.mkv", "b.zh.srt", "b.en.srt",      # b.zh.srt 属于不在本批的 b.zh.mkv
        "C.MP4", "c.chs.srt", "c.en.forced.srt", "c.sample.srt", "c.cut.srt", "c.1.srt",
        "dd.mp4", "dd-extra.srt", "dd..srt")
    batch = [str(d / "a.mp4"), str(d / "b.mp4"), str(d / "C.MP4"), str(d / "dd.mp4")]
    scan = scan_companions(batch)
    found = {k.split("\\")[-1]: _names(p for p, _s in v) for k, v in scan.found.items()}
    print("found:", found)
    print("ambiguous:", _names(scan.ambiguous))
    print("unattributed:", sorted((p.split("\\")[-1], why) for p, why in scan.unattributed))
    assert found["a.mp4"] == [] and _names(scan.ambiguous) == ["a.srt"]
    assert found["b.mp4"] == ["b.en.srt"]
    assert ("b.zh.srt", UNATTRIBUTED_OUTSIDE) in [(p.split("\\")[-1], w) for p, w in scan.unattributed]
    assert found["C.MP4"] == ["c.1.srt", "c.chs.srt", "c.cut.srt", "c.en.forced.srt"]   # 注意：c.cut.srt 被当作语言标记
    assert ("c.sample.srt", UNATTRIBUTED_TAG) in [(p.split("\\")[-1], w) for p, w in scan.unattributed]
    assert found["dd.mp4"] == []


def test_retry_subset_after_the_sibling_was_organized(tmp_path):
    """第一轮把 a.mkv 整理走（字幕 a.srt 当时是歧义、未移动），重试轮只剩 a.mp4：此时 a.srt 被唯一归属给 a.mp4。"""
    d = tmp_path / "d"
    _mk(d, "a.mp4", "a.srt")                               # a.mkv 已不在目录中
    scan = scan_companions([str(d / "a.mp4")])
    print("found:", {k.split("\\")[-1]: _names(p for p, _s in v) for k, v in scan.found.items()})
