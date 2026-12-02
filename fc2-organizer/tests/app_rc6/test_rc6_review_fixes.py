"""rc6 独立评审（RC6_INDEPENDENT_REVIEW）整改的回归用例：R6-01 路径预算 / R6-02 封面失败隔离 / R6-04 不可见字符 / R6-07 封面文案。"""

from __future__ import annotations

import os

import pytest

from fc2_organizer.planning.paths import display_base
from fc2_organizer_app import covers
from fc2_organizer_app.workflow import _NUMBER_NAME_LEN, title_budget

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.mark.parametrize("root_len", range(3, 230))
def test_r6_01_budget_fits_every_longest_path(tmp_path, root_len):
    """标题预算要同时满足：媒体行（名出现两次）与 extrafanart 临时文件行（名一次 + 59）都不超过 259 字符。"""
    root = "C:\\" + "a" * (root_len - 3)
    budget = title_budget(root)
    if budget == 0:
        return
    name_len = _NUMBER_NAME_LEN + budget
    assert root_len + 1 + name_len + 1 + name_len + len("-cd10") + len(".zh.srt") <= 259
    assert root_len + 1 + name_len + 59 <= 259
    assert 8 <= budget <= 60


def test_r6_01_deep_library_falls_back_to_number_only_before_the_tmp_path_overflows():
    # 评审实测：L=175 时旧公式给出 60 而 extrafanart 临时文件超长（261）；新预算 11 → 该路径恰为 259
    assert title_budget("C:\\" + "a" * 172) == 11
    assert title_budget("C:\\" + "a" * 187) == 0           # 再深就只用番号
    assert title_budget("C:\\" + "a" * 20) == 60


def test_r6_02_cover_copy_never_raises(tmp_path, monkeypatch):
    (tmp_path / "thumb.jpg").write_bytes(JPEG)

    class FakeMaterializationFailure(Exception):        # 不是 OSError，模拟 P4 材料化的 ArtifactPublishError 等
        pass

    def boom(request):
        raise FakeMaterializationFailure("antivirus holds the file")

    monkeypatch.setattr(covers, "materialize_artifact", boom)
    assert covers.poster_from_thumb(str(tmp_path)) is None
    assert not (tmp_path / "poster.jpg").exists()
    assert (tmp_path / "thumb.jpg").read_bytes() == JPEG


def test_r6_02_cover_copy_still_works_and_never_overwrites(tmp_path):
    (tmp_path / "thumb.jpg").write_bytes(JPEG)
    assert covers.poster_from_thumb(str(tmp_path)) == str(tmp_path / "poster.jpg")
    assert (tmp_path / "poster.jpg").read_bytes() == JPEG
    (tmp_path / "poster.jpg").write_bytes(b"mine")
    assert covers.poster_from_thumb(str(tmp_path)) is None
    assert (tmp_path / "poster.jpg").read_bytes() == b"mine"


@pytest.mark.parametrize("title", ["ab\u202egpj.exe", "zero\u200bwidth", "c1\u0085ctl", "sep\u2028x", "lone\ud800half"])
def test_r6_04_invisible_and_bidi_characters_are_not_kept(title):
    name = display_base("FC2-1", title, 40)
    for ch in name:
        assert ch not in "\u202e\u200b\u0085\u2028\ud800"
    assert name.startswith("FC2-1 ")


def test_r6_04_ordinary_titles_are_unchanged():
    assert display_base("FC2-1", "普通的标题 (Part 1)", 40) == "FC2-1 普通的标题 (Part 1)"
    assert display_base("FC2-1", "\u202e\u200b", 40) == "FC2-1"      # 清理后为空 → 只用番号


def test_r6_07_organized_report_does_not_claim_the_cover_is_missing(tmp_path):
    from fc2_organizer_app import report

    folder = tmp_path / "FC2-9 t"
    folder.mkdir()
    (folder / "poster.jpg").write_bytes(JPEG)

    class Item:
        final_media_path = str(folder / "FC2-9 t.mp4")

    assert os.path.isfile(os.path.join(os.path.dirname(Item.final_media_path), "poster.jpg"))
    # 文案替换发生在 _result_code 内；这里只固定新文案的存在，完整链路由 test_rc6_titles 的整理用例覆盖
    assert "poster 由缩略图复制" in open(report.__file__, encoding="utf-8").read()
