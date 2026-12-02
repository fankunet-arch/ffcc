"""rc3 B04：GUI / CLI / CSV / JSON / 执行日志共用的业务状态码与资料缺口（真实 P4 链路 + 合成文件）。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from fc2_organizer_app.report import export_report, preview_rows, result_rows, status_counts

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from phase4_acceptance._corpus import image_url


def _organize(lab: Lab, *, cancel_after_first=False):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return round_, await session.execute(round_)
    return lab.run(scenario())


def _by_name(rows):
    return {Path(r.source_path).name: r for r in rows}


def test_b04_download_failure_of_an_offered_image_is_partial(tmp_path):
    key = "dl"
    images = dict(poster=(image_url(key, "poster", 0, "404"),), fanart=(image_url(key, "fanart", 0),),
                  thumb=(image_url(key, "thumb", 0),), extra=())
    lab = Lab(tmp_path, [success_film(key, "FC2-PPV-1600001.mp4", "FC2-1600001", images=images)])
    _round, run = _organize(lab)
    row = _by_name(result_rows(run))["FC2-PPV-1600001.mp4"]
    # rc4 §5：缺口写明真实原因（这里是来源图床返回 404）
    assert row.status_code == "PARTIAL" and "poster 未取得（服务器返回 HTTP 404）" in row.gaps
    assert row.status.startswith("部分成功")


def test_b04_image_the_source_never_offered_is_not_a_failure(tmp_path):
    lab = Lab(tmp_path, [success_film("np", "FC2-PPV-1600002.mp4", "FC2-1600002", images={})])
    _round, run = _organize(lab)
    row = _by_name(result_rows(run))["FC2-PPV-1600002.mp4"]
    assert row.status_code == "SUCCESS" and "来源未提供 poster" in row.gaps


def test_b04_subtitle_failure_makes_the_item_partial(tmp_path):
    lab = Lab(tmp_path, [success_film("s", "FC2-PPV-1600003.mp4", "FC2-1600003")])
    lab.write("FC2-PPV-1600003.srt", b"sub")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            [plan] = round_.companions[0]
            Path(plan.source_path).write_bytes(b"subtitle edited after the preview")   # 预览后被修改 → 不移动
            return await session.execute(round_), plan

    run, plan = lab.run(scenario())
    row = result_rows(run)[0]
    assert row.status_code == "PARTIAL" and "1 个字幕未完成" in row.gaps
    assert Path(plan.source_path).exists() and not Path(plan.target_path).exists()


def test_b04_statuses_are_consistent_across_rows_csv_json_and_journal(tmp_path):
    films = [success_film("ok", "FC2-PPV-1600011.mp4", "FC2-1600011"),
             with_outcomes(success_film("bad", "FC2-PPV-1600012.mp4", "FC2-1600012"),
                           {sid: (fail_outcome("NOT_FOUND"),) for sid in ("fc2db_net", "javdb", "av123")}),
             success_film("dup1", "FC2-PPV-1600013.mp4", "FC2-1600013", directory="a"),
             success_film("dup2", "FC2-PPV-1600013.mkv", "FC2-1600013", directory="b"),
             success_film("seg", "FC2-PPV-1600014-2.mp4", "FC2-1600014")]          # 单个分段：被排除 → BLOCKED
    lab = Lab(tmp_path, films)
    lab.write("misc/holiday.mp4", b"v")
    # rc6：同号、都没有分段后缀的文件内容不同时会编号整理（-1 / -2）；让它们逐字节相同（重复下载）：rc6–rc10 整组阻塞，
    # rc11（审核报告 B2）起留一份整理、另一份归档到 _FFCC\重复（不再有行）。BLOCKED 的覆盖由 holiday.mp4（未识别番号）保留
    (lab.src / "b" / "FC2-PPV-1600013.mkv").write_bytes((lab.src / "a" / "FC2-PPV-1600013.mp4").read_bytes())
    round_, run = _organize(lab)
    rows = result_rows(run)
    codes = {Path(r.source_path).name: r.status_code for r in rows}
    # rc12（rc11 审计 P3，F9）：归档的重复副本在结果里有自己的一行（状态码 DUPLICATE，不计入统计）
    assert codes == {"FC2-PPV-1600011.mp4": "SUCCESS", "FC2-PPV-1600012.mp4": "FAILED", "FC2-PPV-1600013.mp4": "DUPLICATE",
                     "FC2-PPV-1600013.mkv": "SUCCESS", "FC2-PPV-1600014-2.mp4": "BLOCKED", "holiday.mp4": "BLOCKED"}
    counts = status_counts(rows)
    json_path, csv_path = export_report(rows, tmp_path / "out", label="r")
    assert json.loads(json_path.read_text(encoding="utf-8"))["summary"]["status_counts"] == counts
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        csv_codes = [line[3] for line in list(csv.reader(handle))[1:]]
    assert sorted(csv_codes) == sorted(r.status_code for r in rows)
    journal = json.loads(Path(run.journal_path).read_text(encoding="utf-8"))
    assert journal["summary"]["status_counts"] == counts
    assert {r.status_code for r in preview_rows(round_)} >= {"READY", "FAILED", "BLOCKED"}


def test_b04_cancelled_items_are_cancelled_not_failed(tmp_path):
    import asyncio
    films = [success_film(f"c{i}", f"FC2-PPV-{1600100 + i}.mp4", f"FC2-{1600100 + i}") for i in range(6)]
    lab = Lab(tmp_path, films)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            session.request_cancel()            # 在开始之前请求停止（G2D2-03）
            return await session.execute(round_)

    run = lab.run(scenario())
    assert {r.status_code for r in result_rows(run)} == {"CANCELLED"}
