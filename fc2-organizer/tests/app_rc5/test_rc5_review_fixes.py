"""rc5 独立审核（RC5_INDEPENDENT_REVIEW.md）发现 R5-01..R5-08 的回归测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fc2_metadata_core.models.source_result import SourceResult, SourceStatus
from fc2_metadata_core.sources.adapters._common import with_field_sources
from fc2_organizer_app import engines, workflow
from fc2_organizer_app.companions import CompanionOutcome, CompanionStatus
from fc2_organizer_app.journal import EntryState, finish_companions, verify_run
from fc2_organizer_app.multipart import analyse
from fc2_organizer_app.report import preview_rows, result_rows
from fc2_organizer_app.settings import load_settings

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes


class _Item:
    def __init__(self, path):
        self.source_path = path


def _run(lab: Lab, *, before_execute=None, abandon=False):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            if before_execute is not None:
                before_execute()
            run = await session.execute(round_)
            if abandon:
                session.abandon()
            return round_, run
    return lab.run(scenario())


def test_r5_01_finish_puts_each_part_subtitle_beside_its_own_part(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film(k, f"FC2-1700601-{k}.mp4", "FC2-1700601") for k in ("1", "2", "3")])
    lab.write("FC2-1700601-3.zh.srt")
    lab.write("FC2-1700601-1.srt")
    monkeypatch.setattr(workflow, "rename_part_one", lambda published, target: "模拟：改名前中断")
    _round, run = _run(lab, abandon=True)
    monkeypatch.undo()
    finish_companions(Path(run.journal_path))
    folder = lab.library / "FC2-1700601"
    assert (folder / "FC2-1700601-cd3.zh.srt").is_file()
    assert (folder / "FC2-1700601-cd1.srt").is_file()
    assert not (folder / "FC2-1700601-cd1.zh.srt").exists()
    (entry,) = verify_run(Path(run.journal_path))
    assert entry.state is EntryState.COMPLETED


def test_r5_02_an_explicit_full_source_list_keeps_new_sources_disabled(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"sources": [
        {"source_id": s, "enabled": s == "fc2db_net", "base_url": None}
        for s in ("fc2db_net", "javdb", "av123", "ppvdatabank", "javarchive")]}), encoding="utf-8")
    assert [s.source_id for s in load_settings(tmp_path).sources if s.enabled] == ["fc2db_net"]


def test_r5_03_a_part_whose_name_holds_a_second_number_breaks_the_set(tmp_path):
    items = [_Item(str(tmp_path / "FC2-PPV-1700401-1.mp4")), _Item(str(tmp_path / "FC2-PPV-1700401-2 FC2-PPV-2800402.mp4"))]
    analysis = analyse(items)
    assert not analysis.sets and all("多个不同的 FC2 番号" in n for n in analysis.notes.values())


def test_r5_06_bracketed_copy_numbers_are_not_cd_parts(tmp_path):
    """rc8（Owner：只有大小与内容都相同才算重复，文件名不参与）：内容不同的括号序号文件按 ``-1 / -2`` 编号整理，不当作 ``-cd`` 分段；
    内容相同才阻塞（见 tests/app_rc8）。"""
    items = []
    for name in ("FC2-1700701 (1).mp4", "FC2-1700701 (2).mp4"):
        (tmp_path / name).write_bytes(name.encode())
        items.append(_Item(str(tmp_path / name)))
    analysis = analyse(items)
    (part_set,) = analysis.sets.values()
    assert part_set.plain and not analysis.notes


def test_r5_04_a_failed_first_part_is_not_reported_as_in_the_library(tmp_path):
    lab = Lab(tmp_path, [success_film(k, f"FC2-1700801-{k}.mp4", "FC2-1700801") for k in ("1", "2")])
    _round, run = _run(lab, before_execute=lambda: os.remove(lab.src / "FC2-1700801-1.mp4"))
    row = result_rows(run)[0]
    assert "1 / 2 段已入库" not in row.gaps and "2 / 2 段已入库" not in row.gaps
    assert not row.target_media_path or os.path.exists(row.target_media_path)
    assert (lab.src / "FC2-1700801-2.mp4").exists()


def test_r5_05_a_not_ready_first_part_still_names_the_whole_set(tmp_path):
    failing = {sid: (fail_outcome("NOT_FOUND"),) for sid in ("fc2db_net", "javdb", "av123")}
    films = [with_outcomes(success_film(k, f"FC2-1700901-{k}.mp4", "FC2-1700901"), failing) for k in ("1", "2")]
    lab = Lab(tmp_path, films)
    round_, run = _run(lab)
    (row,) = preview_rows(round_)
    assert "共 2 段" in row.gaps and "FC2-1700901-2.mp4" in row.gaps
    (row,) = result_rows(run)
    assert "共 2 段" in row.gaps


def test_r5_07_a_failed_middle_part_stops_later_parts(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film(k, f"FC2-1701001-{k}.mp4", "FC2-1701001") for k in ("1", "2", "3")])
    real = workflow.move_companion

    def flaky(plan):
        if plan.target_path.endswith("FC2-1701001-cd2.mp4"):
            return CompanionOutcome(plan, CompanionStatus.FAILED, "模拟：第 2 段移动失败")
        return real(plan)
    monkeypatch.setattr(workflow, "move_companion", flaky)
    _round, run = _run(lab)
    folder = lab.library / "FC2-1701001"
    assert (folder / "FC2-1701001-cd1.mp4").is_file()
    assert not (folder / "FC2-1701001-cd3.mp4").exists()             # 不留下 cd1 + cd3 这种有缺口的序列
    assert (lab.src / "FC2-1701001-2.mp4").exists() and (lab.src / "FC2-1701001-3.mp4").exists()
    row = result_rows(run)[0]
    assert row.status_code == "PARTIAL" and "1 / 3 段已入库" in row.gaps
    monkeypatch.undo()

    async def retry():
        async with lab.session() as session:
            return session.retry_companions(run)
    lab.run(retry())
    assert (folder / "FC2-1701001-cd2.mp4").is_file() and (folder / "FC2-1701001-cd3.mp4").is_file()


def test_r5_08_javarchive_title_only_result_is_a_normal_source_test():
    metadata = with_field_sources("javarchive", number="FC2-1700501", title="タイトル", source_urls=("u",))
    result = SourceResult(source_id="javarchive", status=SourceStatus.SUCCESS, metadata=metadata, elapsed_ms=1.0)
    assert engines.classify_source_result(result)[0] == "ok"
