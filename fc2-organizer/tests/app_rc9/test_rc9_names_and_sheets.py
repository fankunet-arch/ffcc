"""rc9（Owner 2026-12-02）：
① 目录名里重复出现番号（``FC2-2213597 Fc2-Ppv 2213597 Weekend …``）——标题开头重复的本作品番号不再写进目录 / 影片 / NFO 名；
② 播放器的“快速缩略图”（``320 - 10x10\\0.jpg``、``1.jpg`` …）不是封面 / 截图，不能当普通图片改名搬运。
标题全部是中性的合成文字。"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from fc2_organizer.planning.paths import display_base, strip_leading_number
from fc2_organizer_app.report import result_rows
from fc2_organizer_app.sidecar_images import find_images, is_thumbnail_sheet_name

from app_v1._support import Lab, success_film

JPEG = b"\xff\xd8\xff\xe0" + b"user-image-"
NUMBER = "FC2-2213597"

CASES = [
    ("Fc2-Ppv 2213597 Weekend Limited 3980", "Weekend Limited 3980"),
    ("FC2-PPV-2213597 标题", "标题"),
    ("FC2PPV 2213597 标题", "标题"),
    ("【FC2-PPV-2213597】标题", "标题"),
    ("(FC2-PPV-2213597) title", "title"),
    ("fc2 ppv 2213597: title", "title"),
    ("FC2-2213597 title", "title"),
    ("Fc2-Ppv 2213597", ""),
    ("Fc2-Ppv 2213598 标题", "Fc2-Ppv 2213598 标题"),            # 别的番号：不动
    ("Fc2-Ppv 22135970 标题", "Fc2-Ppv 22135970 标题"),          # 更长的数字：不动
    ("Fc2-Ppv 2213597A 标题", "Fc2-Ppv 2213597A 标题"),
    ("标题 Fc2-Ppv 2213597", "标题 Fc2-Ppv 2213597"),             # 不在开头：不动
    ("2213597 标题", "2213597 标题"),
    ("普通的标题", "普通的标题"),
    ("", ""),
]


@pytest.mark.parametrize("title,expected", CASES)
def test_strip_leading_number(title, expected):
    assert strip_leading_number(title, NUMBER) == expected


def test_display_base_drops_the_repeated_number_and_keeps_everything_else():
    assert display_base(NUMBER, "Fc2-Ppv 2213597 Weekend Limited 3980⇒2980★First Shot", 200) == \
        "FC2-2213597 Weekend Limited 3980⇒2980★First Shot"
    assert display_base(NUMBER, "Fc2-Ppv 2213597", 200) == NUMBER                        # 去掉后没有标题 → 只用番号
    assert display_base(NUMBER, "Fc2-Ppv 2213598 x", 200) == f"{NUMBER} Fc2-Ppv 2213598 x"
    assert display_base(NUMBER, "标题 Fc2-Ppv 2213597", 200) == f"{NUMBER} 标题 Fc2-Ppv 2213597"
    # 省略号按去掉重复番号之后的标题计算
    assert display_base(NUMBER, "Fc2-Ppv 2213597 " + "あ" * 50, 20) == f"{NUMBER} " + "あ" * 19 + "…"


def test_the_standalone_tools_use_the_same_rule():
    """tools/image_pairing/ffcc_sheet_detect.py（独立小工具，不能 import 应用）里有同一条规则的拷贝，这里核对二者一致。"""
    path = Path(__file__).resolve().parents[2] / "tools" / "image_pairing" / "ffcc_sheet_detect.py"
    spec = importlib.util.spec_from_file_location("ffcc_sheet_detect_for_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module                   # dataclass 要从 sys.modules 找到定义它的模块
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    for title, _expected in CASES:
        assert module.strip_leading_number(title, NUMBER) == strip_leading_number(title, NUMBER), title
    for name in ("0.jpg", "12.JPG", "123.png", "1234.jpg", "cover.jpg", "a1.jpg", "０.jpg", ".jpg"):
        assert module.is_sheet_file_name(name) == is_thumbnail_sheet_name(name), name


def test_numbered_thumbnail_names():
    assert all(is_thumbnail_sheet_name(n) for n in ("0.jpg", "1.jpg", "12.PNG", "999.webp"))
    assert not any(is_thumbnail_sheet_name(n) for n in ("1234.jpg", "cover.jpg", "shot1.jpg", "IMG_0001.jpg", "FC2-1234567.jpg"))


def test_find_images_leaves_numbered_sheets_and_does_not_descend(tmp_path):
    folder = tmp_path / "FC2-PPV-2213597 title"
    (folder / "320 - 10x10").mkdir(parents=True)
    (folder / "FC2PPV 2213597.mp4").write_bytes(b"v")
    for name in ("cover.jpg", "0.jpg", "1.jpg", "12.png", "shot1.jpg"):
        (folder / name).write_bytes(JPEG)
    (folder / "320 - 10x10" / "0.jpg").write_bytes(JPEG)
    found = find_images(str(folder / "FC2PPV 2213597.mp4"), NUMBER, str(tmp_path))
    assert sorted(os.path.basename(p) for p in found) == ["cover.jpg", "shot1.jpg"]


def _run(lab: Lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)
            session.abandon()
            return run
    return lab.run(scenario())


def test_organize_leaves_the_thumbnail_sheets_where_they_are(tmp_path):
    film = success_film("a", "FC2-PPV-2213597 title/FC2PPV 2213597.mp4", NUMBER)
    lab = Lab(tmp_path, [film])
    folder = "FC2-PPV-2213597 title"
    lab.write(f"{folder}/cover.jpg", JPEG + b"c")
    for name in ("0.jpg", "1.jpg", "320 - 10x10/0.jpg", "320 - 10x10/1.jpg"):
        lab.write(f"{folder}/{name}", JPEG + name.encode())
    run = _run(lab)
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", (row.gaps, row.reason)
    work = lab.library / NUMBER
    assert (work / f"{NUMBER}-poster.jpg").read_bytes() == JPEG + b"c"
    assert not any("-image" in p.name for p in work.iterdir())              # 没有任何拼图被改名成 -image<K>
    src = lab.src / folder
    assert sorted(p.name for p in src.iterdir() if p.is_file()) == ["0.jpg", "1.jpg"]
    assert sorted(p.name for p in (src / "320 - 10x10").iterdir()) == ["0.jpg", "1.jpg"]


def test_organize_names_the_work_without_the_repeated_number(tmp_path):
    film = success_film("a", "FC2-PPV-2213597.mp4", NUMBER, title="Fc2-Ppv 2213597 Weekend Limited")
    lab = Lab(tmp_path, [film])
    lab.name_with_title = True
    run = _run(lab)
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", (row.gaps, row.reason)
    assert sorted(p.name for p in lab.library.iterdir()) == [f"{NUMBER} Weekend Limited"]
    assert (lab.library / f"{NUMBER} Weekend Limited" / f"{NUMBER} Weekend Limited.mp4").is_file()
