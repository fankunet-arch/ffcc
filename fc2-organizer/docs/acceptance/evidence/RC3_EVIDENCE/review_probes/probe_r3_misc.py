"""R3 其它探针（P3 级别为主）。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider

M1（R3-05）图形界面“核验中断的整理”：一个损坏的记录排在前面时，补完字幕 / 清理对其它所有记录都不执行。
M2（R3-07）来源测试：前一次测试尚在进行时再次点击“测试”，会再发一次请求（60 秒最短间隔只在测试结束并记录后才生效）。
M3（R3-08）预览报告 JSON 的 summary.status_counts 不含 READY（可整理条目数缺失）。
M4（R3-09）“未归属 / 歧义”的字幕在整理结果（界面 / CSV / JSON）中完全消失：条目报 SUCCESS，字幕留在源目录无任何提示。
M5（R3-10）结果出来后改了来源配置再点“重试失败项”：重试轮仍用旧配置获取，生成后立即被判失效（“整理”不可用），无任何说明。
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import replace

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump


# ---------------------------------------------------------------- M1

def test_m1_one_corrupt_journal_blocks_recovery_for_all(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [])
    jdir = lab.home / "journal"
    jdir.mkdir(parents=True)
    (jdir / "run-20260101-000000-00000001.json").write_text("{", encoding="utf-8")       # 损坏（排在前面）
    target_dir = lab.library / "FC2-11"
    target_dir.mkdir(parents=True)
    (target_dir / "FC2-11.mp4").write_bytes(b"v" * 10)
    sub = lab.src / "FC2-PPV-11.srt"
    sub.write_bytes(b"subtitle")
    entry = {"index": 0, "source_path": str(lab.src / "FC2-PPV-11.mp4"), "source_size": 10,
             "target_directory": str(target_dir), "target_media_path": str(target_dir / "FC2-11.mp4"),
             "artifacts": [], "companions": [{"source": str(sub), "target": str(target_dir / "FC2-11.srt"),
                                              "size": 8}]}
    good = jdir / "run-20260102-000000-00000002.json"
    good.write_text(json.dumps({"schema_version": 4, "state": "started", "label": "x", "library_root": str(lab.library),
                                "owner_pid": 999999, "owner_created": 1, "entries": [entry]}), encoding="utf-8")
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    try:
        app.on_verify()                         # 所有询问默认“是”
        print("dialogs:", dialogs.log)
        print("subtitle still in source:", sub.exists(), "; moved:", (target_dir / "FC2-11.srt").exists())
        assert sub.exists() and not (target_dir / "FC2-11.srt").exists()
        assert any(k == "showerror" and "恢复动作未完成" in t for k, t in dialogs.log)
        state = json.loads(good.read_text(encoding="utf-8"))["state"]
        print("valid journal state after the final 'mark reviewed' question (answered yes):", state)
        assert state == "reviewed"     # 字幕从未被移动，但该记录已不再出现在核验列表中
    finally:
        close(root, app)


# ---------------------------------------------------------------- M2

def test_m2_second_click_while_a_test_is_in_flight_sends_another_request(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [])
    gui, root, app, _dialogs = make_app(monkeypatch, lab)
    calls = []

    async def slow_test(settings, source_id, **kw):
        from fc2_organizer_app.engines import SourceTestResult
        calls.append(source_id)
        await asyncio.sleep(1.0)               # 真实来源的一次查询可能需要数秒到“单来源超时”
        return SourceTestResult(source_id, "ok", "success", time.time(), 1000.0)

    monkeypatch.setattr(gui, "run_source_test", slow_test)
    try:
        dialog = gui.SettingsDialog(app)
        for _ in range(3):
            dialog.test(["fc2db_net"])          # 连点三次
            root.update()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        print("requests sent for fc2db_net:", len(calls))
        assert len(calls) == 3
        dialog.top.destroy()
    finally:
        close(root, app)


# ---------------------------------------------------------------- M3

def test_m3_preview_report_status_counts_has_no_ready(tmp_path):
    from fc2_organizer_app.report import export_report, preview_rows
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1500001.mp4", "FC2-1500001")])

    async def scenario():
        async with lab.session() as session:
            d = session.scan(str(lab.src))
            return await session.preview(d.items, discovery=d)
    round_ = lab.run(scenario())
    rows = preview_rows(round_)
    json_path, _ = export_report(rows, tmp_path / "r", label="preview", summary={"ready": 1, "total": 1})
    counts = json.loads(json_path.read_text(encoding="utf-8"))["summary"]["status_counts"]
    print("row codes:", [r.status_code for r in rows], "status_counts:", counts)
    assert [r.status_code for r in rows] == ["READY"] and "READY" not in counts and sum(counts.values()) == 0


# ---------------------------------------------------------------- M4

def test_m4_unattributed_subtitle_vanishes_from_the_result(tmp_path):
    from fc2_organizer_app.report import export_report, result_rows
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1500011.mp4", "FC2-1500011")])
    odd = lab.write("FC2-PPV-1500011.chs&eng.srt")         # 标记不在白名单 → 不归属
    amb_video = lab.src / "FC2-PPV-1500011.mkv"             # 不在本批的同名视频（例如被扫描规则排除）

    async def scenario():
        async with lab.session() as session:
            d = session.scan(str(lab.src))
            round_ = await session.preview(d.items, discovery=d)
            print("preview unattributed:", round_.unattributed_companions)
            return round_, await session.execute(round_)
    round_, run = lab.run(scenario())
    rows = result_rows(run)
    json_path, csv_path = export_report(rows, tmp_path / "r", label="result")
    text = json_path.read_text(encoding="utf-8") + csv_path.read_text(encoding="utf-8-sig")
    print("result:", [(r.status_code, r.subtitles, r.gaps) for r in rows])
    assert round_.unattributed_companions
    assert odd.exists() and all(r.status_code == "SUCCESS" for r in rows)
    assert "chs&eng" not in text                            # 结果报告中没有任何关于该字幕的信息
    del amb_video


# ---------------------------------------------------------------- M5

def _fail_then_ok(film):
    table = dict(film.scripts)
    return with_outcomes(film, {sid: (fail_outcome("NOT_FOUND"), *table[sid]) for sid in table})


def test_m5_retry_after_settings_change_is_silently_unusable(tmp_path, monkeypatch):
    films = [success_film("ok", "FC2-PPV-1500021.mp4", "FC2-1500021"),
             _fail_then_ok(success_film("late", "FC2-PPV-1500022.mp4", "FC2-1500022"))]
    lab = Lab(tmp_path, films)
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.on_preview()
        pump(root, app)
        app.on_organize()
        pump(root, app)
        assert app.run is not None and enabled(app, "retry")
        sources = tuple(replace(s, enabled=s.source_id != "javdb") for s in app.settings.sources)
        app.settings = replace(app.settings, sources=sources)    # 等同于在“设置”中保存了不同的来源配置
        app._on_paths_changed()
        print("retry enabled after settings change:", enabled(app, "retry"))
        app.on_retry()
        pump(root, app)
        from fc2_organizer_app.workflow import executable_count
        print("retry preview executable:", executable_count(app.round) if app.round else None,
              "organize enabled:", enabled(app, "organize"), "status:", app.status_var.get())
        assert app.round is not None and executable_count(app.round) == 1 and not enabled(app, "organize")
        assert "失效" not in app.status_var.get()
    finally:
        close(root, app)
