"""rc4 §7（EL-065）分段 / 序号后缀安全保护；rc4 §6 来源管理裁决（javdb 默认关闭、av123 标题只作回退）。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from fc2_metadata_core.aggregation import AggregationConfig, SourceConfig
from fc2_organizer_app import engines
from fc2_organizer_app.report import SEGMENT_TEXT, preview_rows, result_rows
from fc2_organizer_app.settings import AppSettings, SourceSetting, load_settings, title_priority
from fc2_organizer_app.workflow import WorkflowError, executable_count, segment_suffix

from app_v1._support import Lab, success_film


# ---------------------------------------------------------------- 分段 / 序号后缀

@pytest.mark.parametrize("name,suffix", [
    ("www.98T.la@FC2PPV-1713543-1.mp4", "-1"),
    ("bbs2048.org@FC2PPV-2733270-2.mp4", "-2"),
    ("[456k.me]@FC2PPV-5009482-3.mkv", "-3"),
    ("FC2PPV-1234567_2.mp4", "_2"),
    ("FC2-1234567-cd1.mp4", "-cd1"),
    ("FC2-1234567-CD2.avi", "-CD2"),
    ("FC2-1234567 part2.mp4", "part2"),
    ("FC2-1234567.pt1.mp4", ".pt1"),
    ("FC2-1234567 (1).mp4", "(1)"),
    ("FC2-1234567 [2].mp4", "[2]"),
    ("FC2-1234567-1 タイトル.mp4", "-1"),
    ("FC2-1234567 - 2.mp4", "- 2"),
])
def test_segment_like_suffixes_are_detected(name, suffix):
    assert segment_suffix(name) == suffix


@pytest.mark.parametrize("name", [
    # rc3 真实联网测试的 20 个有效样本中的命名形式（不得退化）
    "FC2-PPV-1097500.mp4", "fc2-ppv-1713543.mp4", "Fc2-Ppv-1858921.MKV", "FC2_PPV_2086710.avi", "FC2PPV2733270.mp4",
    "FC2-3078940.mov", "FC2-PPV-4134556-1080p.mp4", "[FHD] FC2-PPV-4493606 [1920x1080].mkv",
    "【高画質】FC2-PPV-4699133 作品テスト.mp4", "中文名称 FC2-PPV-5000434 测试.mp4", "Ñandú café FC2-PPV-5004730 español.mp4",
    "한국어 FC2PPV-5006406 🎬.mp4", "FC2-PPV_5007068-HD.wmv", "fc2ppv-5007686.m4v", "FC2-PPV-5008160-C.mp4",
    "FC2-PPV-5009482.ts", "FC2-PPV-5010420 (720p).mp4", "FC2-PPV-5011531.uncensored.mp4",
    # 其它常见附加信息
    "FC2-PPV-1234567 2026.mp4", "FC2-PPV-1234567_60fps.mp4", "FC2-1234567 4K.mp4", "FC2-1234567-2160p.mp4",
    "FC2-1234567-uncensored-leak.mp4", "hhd800.com@video.mp4", "no number here-1.mp4",
    # R4-03：以数字开头的日文 / 中文标题、小数
    "FC2-PPV-1234567 18歳の女の子.mp4", "FC2-PPV-1234567 20歳.mp4", "FC2-PPV-1234567 2人目.mp4", "FC2-PPV-1234567 10代.mp4",
    "FC2-PPV-1234567 1日目.mp4", "FC2-PPV-1234567 2時間.mp4", "FC2-PPV-1234567 2.5次元.mp4", "FC2-PPV-1234567 1.5h.mp4",
    "FC2-PPV-1234567_3P.mp4", "FC2-PPV-1234567 2nd.mp4",
])
def test_common_names_are_not_treated_as_segments(name):
    assert segment_suffix(name) is None


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_lone_segment_is_blocked_kept_and_explained_while_normal_files_organize(tmp_path):
    films = [success_film("s1", "dl/www.98T.la@FC2PPV-1713543-1.mp4", "FC2-1713543"),
             success_film("n1", "FC2-PPV-1700102-1080p.mp4", "FC2-1700102")]
    lab = Lab(tmp_path, films)
    subtitle = lab.write("dl/www.98T.la@FC2PPV-1713543-1.srt")
    segment = lab.src / "dl" / "www.98T.la@FC2PPV-1713543-1.mp4"
    before = {p: _digest(p) for p in (segment, subtitle)}

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return round_, await session.execute(round_)
    round_, run = lab.run(scenario())
    assert executable_count(round_) == 1
    assert round_.segment_suffixes and run.segment_suffixes == round_.segment_suffixes
    preview = {Path(r.source_path).name: r for r in preview_rows(round_)}
    seg_row = preview["www.98T.la@FC2PPV-1713543-1.mp4"]
    assert seg_row.status_code == "BLOCKED" and seg_row.reason == SEGMENT_TEXT.format(suffix="-1")
    result = {Path(r.source_path).name: r for r in result_rows(run)}
    assert result["www.98T.la@FC2PPV-1713543-1.mp4"].status_code == "BLOCKED"
    assert result["FC2-PPV-1700102-1080p.mp4"].status_code == "SUCCESS"
    assert {p: _digest(p) for p in (segment, subtitle)} == before          # 源文件与字幕原样保留
    assert not [n for n in lab.tree(lab.library) if n.startswith("FC2-1713543")]


def test_two_byte_identical_segments_of_one_work_stay_blocked_with_the_copy_hidden(tmp_path):
    # rc4 原用例是 -1 / -3（缺第 2 段，当时全部阻塞）；rc8（Owner 2026-12-02 的真实文件）起缺号的分段按顺序编号整理（tests/app_rc8）。
    # 这里改为逐字节相同的两个文件（重复下载）：rc4–rc10 两个都阻塞；rc11（审核报告 B2）起重复的那份不再单独出现（挂在留下的条目上），
    # 留下的 -1 仍是“单个分段”，照旧阻塞、什么都不移动（主影片没整理成功，重复副本也不归档）。
    films = [success_film("a", "x@FC2PPV-4699133-1.mp4", "FC2-4699133"),
             success_film("b", "x@FC2PPV-4699133-3.mp4", "FC2-4699133")]
    lab = Lab(tmp_path, films)
    (lab.src / "x@FC2PPV-4699133-3.mp4").write_bytes((lab.src / "x@FC2PPV-4699133-1.mp4").read_bytes())
    sources = sorted(lab.src.iterdir())
    before = {p: _digest(p) for p in sources}

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            assert executable_count(round_) == 0          # 留下的 -1 是单个分段：阻塞
            try:
                return round_, await session.execute(round_)
            except WorkflowError:                         # 没有可执行的条目（与其它被排除的单个分段同一行为）
                return round_, None
    round_, run = lab.run(scenario())
    # rc12（F9）：副本自己一行（DUPLICATE），去向写“留在原处”（保留的那条不执行）
    rows = preview_rows(round_)
    assert [r.status_code for r in rows] == ["BLOCKED", "DUPLICATE"] and "留在原处" in rows[1].destination
    assert run is None
    assert {p: _digest(p) for p in sources} == before and lab.tree(lab.library) == []
    assert not (lab.src / "_FFCC").exists()                         # 主影片没整理成功：重复副本留在原处


# ---------------------------------------------------------------- 来源裁决

def test_javdb_is_off_by_default_but_kept_and_enableable():
    settings = AppSettings()
    # rc5：新增 ppvdatabank（默认启用）与 javarchive（最后兜底，默认启用，可停用）
    assert {s.source_id: s.enabled for s in settings.sources} == {"fc2db_net": True, "ppvdatabank": True,
                                                                   "javdb": False, "av123": True, "javarchive": True}
    enabled = AppSettings(sources=tuple(SourceSetting(s.source_id, True) for s in settings.sources)).validated()
    assert all(s.enabled for s in enabled.sources)                         # 人工启用仍可用


def test_an_existing_user_config_is_never_silently_rewritten(tmp_path):
    saved = {"sources": [{"source_id": "fc2db_net", "enabled": True, "base_url": None},
                         {"source_id": "javdb", "enabled": True, "base_url": None},
                         {"source_id": "av123", "enabled": True, "base_url": None}], "schema_version": 1}
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(saved), encoding="utf-8")
    raw = path.read_bytes()
    settings = load_settings(tmp_path)
    assert {s.source_id: s.enabled for s in settings.sources}["javdb"] is True
    assert path.read_bytes() == raw                                        # 读取不改写文件


def test_av123_title_is_only_a_fallback_whatever_the_source_order():
    assert title_priority(("fc2db_net", "javdb", "av123")) == ("fc2db_net", "javdb", "av123")
    assert title_priority(("av123", "fc2db_net", "javdb")) == ("fc2db_net", "javdb", "av123")
    assert title_priority(("av123",)) == ("av123",)


def test_builtin_engine_config_puts_av123_last_for_title_only(monkeypatch):
    captured = {}

    class Engine:
        def __init__(self, config, *args, **kwargs):
            captured["config"] = config

    monkeypatch.setattr(engines, "MultiSourceEngine", Engine)
    order = (SourceSetting("av123"), SourceSetting("fc2db_net"), SourceSetting("javdb", enabled=True))
    engines.build_engine(AppSettings(sources=order))
    policy = captured["config"].policy()
    assert policy.priority_for("title") == ("fc2db_net", "javdb", "av123")
    assert policy.priority_for("release") == ("av123", "fc2db_net", "javdb")     # 其它字段不受影响


def test_title_falls_back_to_av123_only_when_nothing_else_has_one():
    config = AggregationConfig.create([SourceConfig("fc2db_net"), SourceConfig("javdb", enabled=False),
                                       SourceConfig("av123")],
                                      field_priority={"title": title_priority(("fc2db_net", "javdb", "av123"))})
    assert config.policy().priority_for("title") == ("fc2db_net", "av123")
