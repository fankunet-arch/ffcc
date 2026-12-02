"""rc6（Owner 2026-12-02）：目录名 / 影片名 / NFO 名带标题（``<番号> <标题>``，过长省略）；已有目录时不重复建目录；
重刮识别带标题布局；封面文件 poster.jpg 由缩略图复制；``-1`` / ``-2`` 无后缀同号文件与带标题名称配合。标题全部是中性的合成文字。"""

from __future__ import annotations

import asyncio
import hashlib
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from fc2_organizer.execution.errors import PlanGraphError, PlanGraphRejectionReason
from fc2_organizer.execution.validation import _check_layout
from fc2_organizer.planning.paths import display_base
from fc2_organizer_app import covers
from fc2_organizer_app.engines import ProgressEngine
from fc2_organizer_app.journal import EntryState, verify_run
from fc2_organizer_app.report import preview_rows, result_rows
from fc2_organizer_app.rescrape import rescrape, scan_library
from fc2_organizer_app.settings import AppSettings, SettingsError
from fc2_organizer_app.workflow import (
    WorkflowError,
    executable_count,
    library_work_directories,
    output_policy_for,
    settings_key,
    title_budget,
)
from fc2_organizer.images.transport import HttpxImageClient

from app_v1._support import Lab, success_film
from phase4_acceptance._corpus import image_url

NUMBER = "FC2-1800001"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _lab(tmp_path, films) -> Lab:
    lab = Lab(tmp_path, films)
    lab.name_with_title = True
    return lab


def _organize(lab: Lab, *, abandon=False):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)
            if abandon:
                session.abandon()
            return round_, run
    return lab.run(scenario())


def _preview(lab: Lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            return await session.preview(discovery.items, discovery=discovery)
    return lab.run(scenario())


# ---------------------------------------------------------------- 名称生成（纯函数）

def test_display_base_cleans_illegal_characters_and_trailing_dots():
    assert display_base(NUMBER, 'A/B:C?*"<>|D', 40) == f"{NUMBER} A B C D"
    assert display_base(NUMBER, "Title. . ", 40) == f"{NUMBER} Title"
    assert display_base(NUMBER, "  many   spaces　here\n", 40) == f"{NUMBER} many spaces here"
    for empty in (None, "", "   ", "///", "..."):
        assert display_base(NUMBER, empty, 40) == NUMBER


def test_display_base_cuts_by_utf16_units_and_never_splits_a_character():
    cut = display_base(NUMBER, "あ" * 100, 20)
    assert cut.endswith("…") and len(cut[len(NUMBER) + 1:].encode("utf-16-le")) // 2 <= 20
    emoji = display_base(NUMBER, "😀" * 30, 11)                 # 非 BMP 字符占 2 个码元
    title = emoji[len(NUMBER) + 1:]
    assert len(title.encode("utf-16-le", "strict")) // 2 <= 11 and title.endswith("…")
    assert display_base(NUMBER, "short", 40) == f"{NUMBER} short"


def test_display_base_result_is_always_a_safe_component():
    from fc2_organizer.planning.paths import validate_path_component
    for title in ("a" * 500, "CON", "x ." * 30, "名前" * 40, 'q"<>:|?*/\\'):
        validate_path_component(display_base(NUMBER, title, 40), label="t")


# ---------------------------------------------------------------- 执行层布局校验只放宽这一条规则

def _fake_plan(root, directory, media, nfo, extension=".mp4"):
    path = lambda p: SimpleNamespace(absolute_path=p)
    folder = os.path.join(root, directory)
    return SimpleNamespace(
        canonical_number=NUMBER, library_root=root, source_extension=extension,
        target_directory=path(folder), target_media_path=path(os.path.join(folder, media)),
        nfo_path=path(os.path.join(folder, nfo)), poster_path=path(os.path.join(folder, "poster.jpg")),
        fanart_path=path(os.path.join(folder, "fanart.jpg")), thumb_path=path(os.path.join(folder, "thumb.jpg")),
        extrafanart_directory=path(os.path.join(folder, "extrafanart")))


@pytest.mark.parametrize("directory,media,nfo,ok", [
    (NUMBER, f"{NUMBER}.mp4", f"{NUMBER}.nfo", True),                                   # 冻结的旧布局
    (f"{NUMBER} 标题", f"{NUMBER} 标题.mp4", f"{NUMBER} 标题.nfo", True),                  # rc6 带标题布局
    (f"{NUMBER}x", f"{NUMBER}x.mp4", f"{NUMBER}x.nfo", False),                          # 没有空格：不是 <番号> <标题>
    (f"{NUMBER} ", f"{NUMBER} .mp4", f"{NUMBER} .nfo", False),                          # 标题为空
    (f"{NUMBER} 标题", f"{NUMBER}.mp4", f"{NUMBER} 标题.nfo", False),                     # 影片名与目录名不一致
    (f"{NUMBER} 标题", f"{NUMBER} 标题.mp4", f"{NUMBER}.nfo", False),                     # NFO 名与目录名不一致
    (f"OTHER 标题", f"OTHER 标题.mp4", f"OTHER 标题.nfo", False),                          # 目录不以本番号开头
])
def test_execution_layout_check_accepts_only_the_number_or_number_space_title(directory, media, nfo, ok, tmp_path):
    plan = _fake_plan(str(tmp_path), directory, media, nfo)
    if ok:
        _check_layout(plan)
    else:
        with pytest.raises(PlanGraphError) as caught:
            _check_layout(plan)
        assert caught.value.reason in (PlanGraphRejectionReason.TARGET_DIRECTORY_LAYOUT,
                                       PlanGraphRejectionReason.MEDIA_NAME_MISMATCH,
                                       PlanGraphRejectionReason.NFO_NAME_INVALID)


def test_a_nested_directory_is_never_accepted_as_a_titled_name(tmp_path):
    plan = _fake_plan(str(tmp_path), os.path.join(f"{NUMBER} a", "b"), f"{NUMBER} a.mp4", f"{NUMBER} a.nfo")
    with pytest.raises(PlanGraphError):
        _check_layout(plan)


# ---------------------------------------------------------------- 整理：目录 / 影片 / NFO / 字幕 / 封面

def test_organize_names_directory_media_nfo_and_subtitle_with_the_title(tmp_path):
    film = success_film("a", "dl/FC2-PPV-1800001.mp4", NUMBER,
                        images=dict(poster=(), fanart=(), thumb=(image_url("a", "thumb", 0),), extra=()))
    lab = _lab(tmp_path, [film])
    lab.write("dl/FC2-PPV-1800001.zh.srt")
    round_, run = _organize(lab, abandon=True)
    (row,) = result_rows(run)
    assert row.status_code == "SUCCESS", row.gaps
    (folder,) = [p for p in lab.library.iterdir()]
    assert folder.name == f"{NUMBER} Title A a"
    assert sorted(os.listdir(folder))[:4] == ["FC2-1800001 Title A a.mp4", "FC2-1800001 Title A a.nfo",
                                              "FC2-1800001 Title A a.zh.srt", "extrafanart"]
    assert (folder / "thumb.jpg").is_file() and (folder / "poster.jpg").is_file()
    assert _sha(folder / "poster.jpg") == _sha(folder / "thumb.jpg")           # 封面由缩略图复制
    assert "poster 由缩略图复制" in row.gaps and "来源未提供 poster" not in row.gaps    # R6-07：封面已有，不再说缺失
    assert Path(row.target_media_path).name == "FC2-1800001 Title A a.mp4"
    (entry,) = verify_run(Path(run.journal_path))
    assert entry.state is EntryState.COMPLETED


def test_long_and_awkward_titles_give_safe_short_names(tmp_path):
    films = [success_film("a", "FC2-PPV-1800011.mp4", "FC2-1800011", title="长" * 150),
             success_film("b", "FC2-PPV-1800012.mp4", "FC2-1800012", title='Re: A/B*C? "D" <E>|F.')]
    lab = _lab(tmp_path, films)
    _round, run = _organize(lab)
    assert {r.status_code for r in result_rows(run)} == {"SUCCESS"}
    names = sorted(p.name for p in lab.library.iterdir())
    budget = title_budget(str(lab.library))
    assert 8 <= budget <= 60
    for name in names:
        assert not set('<>:"/\\|?*') & set(name) and not name.endswith((" ", "."))
        assert len(name.encode("utf-16-le")) // 2 <= len(NUMBER) + 1 + budget
    assert any(n.endswith("…") for n in names) and any(n == "FC2-1800012 Re A B C D E F" for n in names)
    for path in lab.library.rglob("*"):
        assert len(str(path)) < 260


def test_a_very_long_library_path_falls_back_to_number_only_names(tmp_path):
    deep = str(tmp_path / ("d" * 90) / ("e" * 90))          # 只算路径长度，不需要真的创建（超过 260 字符无法创建）
    assert title_budget(deep) == 0
    assert output_policy_for(AppSettings(), deep).title_in_names is False
    assert output_policy_for(AppSettings(name_with_title=False), str(tmp_path)).title_in_names is False
    assert output_policy_for(AppSettings(), str(tmp_path)).title_in_names is True


# ---------------------------------------------------------------- 媒体库里已有这部作品的目录

@pytest.mark.parametrize("existing", ["FC2-1800021", "FC2-1800021 Another Title"])
def test_an_existing_work_directory_with_a_different_name_blocks_instead_of_creating_a_second_one(tmp_path, existing):
    lab = _lab(tmp_path, [success_film("a", "FC2-PPV-1800021.mp4", "FC2-1800021")])
    (lab.library / existing).mkdir()
    source = lab.src / "FC2-PPV-1800021.mp4"
    before = _sha(source)
    round_ = _preview(lab)
    assert executable_count(round_) == 0
    (row,) = preview_rows(round_)
    assert row.status_code == "BLOCKED" and existing in row.reason and "为避免同一作品出现两个目录" in row.reason

    async def execute():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            await session.execute(await session.preview(discovery.items, discovery=discovery))
    with pytest.raises(WorkflowError):                        # 没有任何可以执行的条目
        lab.run(execute())
    assert source.exists() and _sha(source) == before
    assert sorted(p.name for p in lab.library.iterdir()) == [existing]


def test_library_directory_index_only_lists_work_directories(tmp_path):
    for name in ("FC2-1800031", "FC2-1800031 Title", "fc2-1800032 lower", "FC2-18000330", "notes", "FC2-1800034x"):
        (tmp_path / name).mkdir()
    (tmp_path / "FC2-1800035").write_text("a file, not a directory")
    index = library_work_directories(str(tmp_path))
    assert sorted(index["FC2-1800031"]) == ["FC2-1800031", "FC2-1800031 Title"]
    assert index["FC2-1800032"] == ["fc2-1800032 lower"] and "FC2-1800035" not in index and "FC2-1800034" not in index


# ---------------------------------------------------------------- 多分段 + 带标题名称

def test_multipart_and_numbered_sets_use_the_titled_directory_name(tmp_path):
    films = [success_film(k, f"x@FC2PPV-1800041-{k}.mp4", "FC2-1800041") for k in ("1", "2", "3")]
    films += [success_film("a", "dl/b-FC2-PPV-1800042.mp4", "FC2-1800042"),
              success_film("b", "dl/a-FC2-PPV-1800042.mp4", "FC2-1800042")]
    lab = _lab(tmp_path, films)
    before = {p.name: _sha(p) for p in (lab.src / "dl").iterdir()}
    _round, run = _organize(lab)
    assert {r.status_code for r in result_rows(run)} == {"SUCCESS"}
    def work_directory(number):                    # 同号文件共用一份元数据（测试来源按番号取最后一部影片的脚本）
        (found,) = [p for p in lab.library.iterdir() if p.name.startswith(number + " ")]
        return found
    parts = work_directory("FC2-1800041")
    base = parts.name
    assert sorted(p.name for p in parts.glob("*.mp4")) == [f"{base}-cd{k}.mp4" for k in (1, 2, 3)]
    assert (parts / f"{base}.nfo").is_file() and not (parts / f"{base}.mp4").exists()
    numbered = work_directory("FC2-1800042")
    base = numbered.name
    assert sorted(p.name for p in numbered.glob("*.mp4")) == [f"{base}-1.mp4", f"{base}-2.mp4"]
    assert _sha(numbered / f"{base}-1.mp4") == before["a-FC2-PPV-1800042.mp4"]       # 文件名顺序
    assert _sha(numbered / f"{base}-2.mp4") == before["b-FC2-PPV-1800042.mp4"]


# ---------------------------------------------------------------- 重刮识别带标题布局

def _rescrape(lab: Lab, scan, mode="missing"):
    engine = ProgressEngine(lab.sources.engine())
    client = HttpxImageClient(transport=httpx.MockTransport(lab.routes.handler))

    async def go():
        try:
            return await rescrape(scan.entries, engine=engine, image_client=client, mode=mode)
        finally:
            await client.aclose()
    return asyncio.run(go())


def test_rescrape_treats_titled_single_and_part_directories_as_organised(tmp_path):
    films = [success_film("a", "FC2-PPV-1800051.mp4", "FC2-1800051"),
             success_film("p", "FC2-PPV-1800052-1.mp4", "FC2-1800052"),
             success_film("q", "FC2-PPV-1800052-2.mp4", "FC2-1800052"),
             success_film("n", "dl/a-FC2-PPV-1800053.mp4", "FC2-1800053"),
             success_film("m", "dl/b-FC2-PPV-1800053.mp4", "FC2-1800053")]
    lab = _lab(tmp_path, films)
    _organize(lab)
    scan = scan_library(str(lab.library))
    by_number = {e.number: e for e in scan.entries}
    assert sorted(by_number) == ["FC2-1800051", "FC2-1800052", "FC2-1800053"]            # 分段只算一部作品
    assert {e.state for e in scan.entries} == {"organized"} and all(not e.missing for e in scan.entries)


def test_rescrape_writes_the_nfo_beside_the_titled_media_with_the_directory_name(tmp_path):
    lab = _lab(tmp_path, [success_film("a", "FC2-PPV-1800061.mp4", "FC2-1800061")])
    _organize(lab)
    folder = lab.library / "FC2-1800061 Title A a"
    nfo = folder / "FC2-1800061 Title A a.nfo"
    nfo.unlink()
    scan = scan_library(str(lab.library))
    (entry,) = scan.entries
    assert entry.state == "organized" and entry.missing == ("nfo",)
    (outcome,) = _rescrape(lab, scan)
    assert outcome.status_code in ("SUCCESS", "PARTIAL"), (outcome.status_code, outcome.reason)
    assert nfo.is_file() and sorted(p.name for p in folder.glob("*.nfo")) == [nfo.name]
    assert [p.name for p in lab.library.iterdir()] == [folder.name]                     # 没有新建别的目录


def test_rescrape_fills_a_missing_poster_from_the_thumbnail_when_the_source_offers_no_poster(tmp_path):
    film = success_film("a", "FC2-PPV-1800071.mp4", "FC2-1800071",
                        images=dict(poster=(), fanart=(), thumb=(image_url("a", "thumb", 0),), extra=()))
    lab = _lab(tmp_path, [film])
    _organize(lab)
    folder = lab.library / "FC2-1800071 Title A a"
    (folder / "poster.jpg").unlink()
    scan = scan_library(str(lab.library))
    outcomes = _rescrape(lab, scan, mode="images")
    assert (folder / "poster.jpg").is_file() and _sha(folder / "poster.jpg") == _sha(folder / "thumb.jpg")
    assert outcomes[0].written == [str(folder / "poster.jpg")]     # 只写缺的封面，缩略图不动


# ---------------------------------------------------------------- 封面复制

def test_poster_from_thumb_copies_only_a_jpeg_and_never_overwrites(tmp_path):
    jpeg = b"\xff\xd8\xff\xe0" + b"x" * 64 + b"\xff\xd9"
    assert covers.poster_from_thumb(str(tmp_path)) is None                                # 没有缩略图
    (tmp_path / "thumb.jpg").write_bytes(b"not a jpeg at all")
    assert covers.poster_from_thumb(str(tmp_path)) is None and not (tmp_path / "poster.jpg").exists()
    (tmp_path / "thumb.jpg").write_bytes(jpeg)
    assert covers.poster_from_thumb(str(tmp_path)) == str(tmp_path / "poster.jpg")
    assert (tmp_path / "poster.jpg").read_bytes() == jpeg
    (tmp_path / "poster.jpg").write_bytes(b"user-edited poster")
    assert covers.poster_from_thumb(str(tmp_path)) is None                                # 已有封面：不覆盖
    assert (tmp_path / "poster.jpg").read_bytes() == b"user-edited poster"


def test_an_existing_source_poster_is_kept_not_replaced_by_the_thumbnail(tmp_path):
    lab = _lab(tmp_path, [success_film("a", "FC2-PPV-1800081.mp4", "FC2-1800081")])        # 来源提供 poster
    _round, run = _organize(lab)
    folder = lab.library / "FC2-1800081 Title A a"
    assert _sha(folder / "poster.jpg") != _sha(folder / "thumb.jpg")
    assert result_rows(run)[0].status_code == "SUCCESS"


# ---------------------------------------------------------------- 设置

def test_name_with_title_setting_defaults_on_validates_and_invalidates_previews():
    assert AppSettings().name_with_title is True
    assert AppSettings.from_json({"sources": [{"source_id": "fc2db_net", "enabled": True}]}).name_with_title is True
    assert AppSettings.from_json({"name_with_title": False}).name_with_title is False
    with pytest.raises(SettingsError):
        replace(AppSettings(), name_with_title="yes").validated()
    assert settings_key(AppSettings()) != settings_key(AppSettings(name_with_title=False))
