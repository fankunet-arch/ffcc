"""rc3 G02：大目录分轮处理（P4 单批上限 2000）。每轮先预览再确认；已预览的源文件不进入后续轮次。"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from fc2_organizer_app import cli
from fc2_organizer_app.settings import AppSettings, SettingsError, load_settings, save_settings
from fc2_organizer_app.workflow import next_window

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes
from app_rc3._gui_support import close, enabled, install_lab_session, make_app, pump
from app_rc3.test_rc3_cli import _answers, _wire


def test_g02_more_than_2000_files_are_processed_in_windows_by_the_cli(tmp_path, monkeypatch, capsys):
    films = [success_film(f"w{i}", f"FC2-PPV-{1800000 + i}.mp4", f"FC2-{1800000 + i}", size=8, images={})
             for i in range(2050)]
    lab = Lab(tmp_path, films)
    save_settings(replace(AppSettings(), preview_batch_size=1000), lab.home)
    _wire(monkeypatch, lab)
    code = cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library), "--yes"])
    out = capsys.readouterr().out
    assert code == 0
    assert "第 3 批：本批 50 个" in out
    assert sum(1 for f in lab.tree(lab.library) if f.endswith(".mp4")) == 2050
    assert not any(f.endswith(".mp4") for f in lab.tree(lab.src))


def test_g02_a_failing_head_does_not_stall_later_windows(tmp_path, monkeypatch, capsys):
    bad = [with_outcomes(success_film(f"b{i}", f"FC2-PPV-{1810000 + i}.mp4", f"FC2-{1810000 + i}", size=8, images={}),
                         {sid: (fail_outcome("NOT_FOUND"),) for sid in ("fc2db_net", "javdb", "av123")})
           for i in range(3)]
    good = [success_film(f"g{i}", f"FC2-PPV-{1820000 + i}.mp4", f"FC2-{1820000 + i}", size=8, images={})
            for i in range(3)]
    lab = Lab(tmp_path, bad + good)
    save_settings(replace(AppSettings(), preview_batch_size=3), lab.home)
    _wire(monkeypatch, lab)
    code = cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library), "--yes"])
    assert sum(1 for f in lab.tree(lab.library) if f.endswith(".mp4")) == 3     # 失败的前 3 个不阻塞后面一批
    assert code == 0 or code == 1


def test_g02_next_window_skips_previewed_sources():
    class Item:
        def __init__(self, path):
            self.source_path = path
    items = [Item(f"C:\\s\\{i}.mp4") for i in range(5)]
    window, remaining = next_window(items, set(), 2)
    assert [i.source_path for i in window] == ["C:\\s\\0.mp4", "C:\\s\\1.mp4"] and remaining == 3
    seen = {__import__("os").path.normcase(i.source_path) for i in window}
    window, remaining = next_window(items, seen, 2)
    assert [i.source_path for i in window] == ["C:\\s\\2.mp4", "C:\\s\\3.mp4"] and remaining == 1


def test_g02_batch_size_setting_is_validated(tmp_path):
    with pytest.raises(SettingsError):
        replace(AppSettings(), preview_batch_size=2001).validated()
    with pytest.raises(SettingsError):
        replace(AppSettings(), preview_batch_size=0).validated()
    assert load_settings(tmp_path).preview_batch_size == 1000           # 旧配置文件没有该字段：用默认值


def test_g02_gui_offers_the_next_window(tmp_path, monkeypatch):
    films = [success_film(f"v{i}", f"FC2-PPV-{1830000 + i}.mp4", f"FC2-{1830000 + i}", size=8, images={})
             for i in range(5)]
    lab = Lab(tmp_path, films)
    save_settings(replace(AppSettings(), preview_batch_size=2), lab.home)
    gui, root, app, dialogs = make_app(monkeypatch, lab)
    install_lab_session(monkeypatch, gui, lab)
    try:
        app.source_var.set(str(lab.src))
        app.library_var.set(str(lab.library))
        for expected in (2, 2, 1):
            app.on_preview()
            pump(root, app)
            assert len(app.rows) == expected
            app.on_organize()
            pump(root, app)
        assert sum(1 for f in lab.tree(lab.library) if f.endswith(".mp4")) == 5
        assert any("预览下一批" in text for kind, text in dialogs.log if kind == "askyesno")
    finally:
        close(root, app)
