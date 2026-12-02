"""rc12 测试用的真实样本：``real_prints.json`` 是 rc11 审计镜像（C:\\yyy\\FC2PPV，与 Owner 的 D:\\yyy\\FC2PPV 逐项一致）上
各校准番号每个影片的播放器缩略图指纹（每格的 64 位 dHash、格序号）、时长、分辨率，键是**原始来源文件名**。

只有指纹（每格 8 字节的哈希）和时长 / 分辨率，没有任何图像或影片内容。测试把它们还原成 ``trickfp.Fingerprint``，
并在 ``tmp_path`` 里用同名的最小 MP4 文件头（真实时长 / 分辨率）代替影片。"""

from __future__ import annotations

import base64
import json
import os
import struct
from functools import lru_cache
from pathlib import Path

from fc2_organizer_app import trickfp

from app_rc11._media import mp4_bytes

FIXTURE = Path(__file__).with_name("real_prints.json")


@lru_cache(maxsize=1)
def groups() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def fingerprint(entry: dict) -> trickfp.Fingerprint | None:
    data = entry["print"]
    if data is None:
        return None
    raw = base64.b64decode(data["frames"])
    frames = tuple(struct.unpack_from("<HQ", raw, k) for k in range(0, len(raw), 10))
    return trickfp.Fingerprint(frames, data["total"], data["length"])


def materialize(root: Path, number: str, monkeypatch, module) -> list[Path]:
    """在 ``root/<番号>/`` 下按原始文件名建出最小 MP4（真实时长 / 分辨率；读不出时长的写 0 = 未知），
    并让 ``module.fingerprint_for`` 返回真实指纹。返回文件路径（按文件名排序）。"""
    folder = root / f"FC2-PPV-{number}"
    folder.mkdir(parents=True, exist_ok=True)
    prints: dict[str, trickfp.Fingerprint | None] = {}
    paths = []
    for k, entry in enumerate(groups()[number]["files"]):
        path = folder / entry["name"]
        path.write_bytes(mp4_bytes(entry["duration"] or 0, entry["width"] or 0, entry["height"] or 0, pad=1000 + 37 * k))
        prints[os.path.normcase(str(path))] = fingerprint(entry)
        paths.append(path)
    previous = getattr(module, "fingerprint_for")

    def lookup(video_path: str):
        key = os.path.normcase(str(video_path))
        return prints[key] if key in prints else previous(video_path)
    monkeypatch.setattr(module, "fingerprint_for", lookup)
    return paths
