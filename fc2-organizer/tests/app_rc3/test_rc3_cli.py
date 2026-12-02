"""rc3 命令行：B05 预览阶段重试、rescrape、sources（与图形界面共用实现）。"""

from __future__ import annotations

import builtins
import time

import httpx
import pytest

from fc2_organizer.images.transport import HttpxImageClient
from fc2_organizer_app import cli
from fc2_organizer_app.engines import EngineBundle, ProgressEngine
from fc2_organizer_app.settings import AppSettings, save_settings
from fc2_organizer_app.workflow import OrganizerSession

from app_v1._support import Lab, fail_outcome, success_film, with_outcomes


def _wire(monkeypatch, lab: Lab):
    class LabSession(OrganizerSession):
        def __init__(self, settings, library_root, *, home=None):
            bundle = EngineBundle(engine=ProgressEngine(lab.sources.engine()), mode="builtin", _closers=())
            client = HttpxImageClient(transport=httpx.MockTransport(lab.routes.handler))
            super().__init__(AppSettings(name_with_title=False), library_root, home=home, engine_bundle=bundle, image_client=client)

    monkeypatch.setattr(cli, "OrganizerSession", LabSession)
    import fc2_organizer_app.engines as engines
    monkeypatch.setattr(engines, "build_engine", lambda settings, home=None: EngineBundle(
        engine=ProgressEngine(lab.sources.engine()), mode="builtin", _closers=()))
    import fc2_organizer.images.transport as transport
    real = transport.HttpxImageClient
    monkeypatch.setattr(transport, "HttpxImageClient", lambda: real(transport=httpx.MockTransport(lab.routes.handler)))


def _answers(monkeypatch, *values):
    queue = list(values)
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return queue.pop(0) if queue else "n"

    monkeypatch.setattr(builtins, "input", fake_input)
    return prompts


def _fail_then_ok(film):
    table = dict(film.scripts)
    return with_outcomes(film, {sid: (fail_outcome("NOT_FOUND"), *table[sid]) for sid in table})


def test_b05_cli_retries_when_the_first_round_has_nothing_to_organize(tmp_path, monkeypatch, capsys):
    lab = Lab(tmp_path, [_fail_then_ok(success_film("a", "FC2-PPV-1500001.mp4", "FC2-1500001"))])
    _wire(monkeypatch, lab)
    prompts = _answers(monkeypatch, "y", "y")        # 重试？ → 是；确认整理？ → 是
    code = cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library)])
    out = capsys.readouterr().out
    assert "没有可整理的条目；有 1 个条目可以重新获取" in prompts[0] and "确认把 1 个影片" in prompts[1]
    assert "成功 1" in out and code == 0
    assert any(name.endswith(".mp4") for name in lab.tree(lab.library))


def test_c_cli_rescrape_fills_missing_and_reports(tmp_path, monkeypatch, capsys):
    lab = Lab(tmp_path, [success_film("a", "FC2-PPV-1500011.mp4", "FC2-1500011")])
    _wire(monkeypatch, lab)
    _answers(monkeypatch, "y")
    assert cli.main(["--home", str(lab.home), "organize", str(lab.src), "--library", str(lab.library), "--yes"]) == 0
    (lab.library / "FC2-1500011" / "poster.jpg").unlink()
    capsys.readouterr()
    assert cli.main(["--home", str(lab.home), "rescrape", str(lab.library), "--scan-only"]) == 0
    assert "缺：poster" in capsys.readouterr().out
    assert not (lab.library / "FC2-1500011" / "poster.jpg").exists()     # 只扫描：不写
    assert cli.main(["--home", str(lab.home), "rescrape", str(lab.library), "--yes"]) == 0
    assert "SUCCESS" in capsys.readouterr().out
    assert (lab.library / "FC2-1500011" / "poster.jpg").exists()


def test_d01_cli_sources_lists_defaults_and_respects_the_interval(tmp_path, monkeypatch, capsys):
    from fc2_organizer_app import engines
    from fc2_organizer_app.engines import SourceTestResult
    calls = []

    async def fake(settings, source_id, **kw):
        calls.append(source_id)
        return SourceTestResult(source_id, "restricted", "blocked/blocked", time.time(), 5.0)

    monkeypatch.setattr(engines, "run_source_test", fake)
    home = tmp_path / "home"
    save_settings(AppSettings(), home)
    assert cli.main(["--home", str(home), "sources", "--test", "javdb"]) == 0
    assert cli.main(["--home", str(home), "sources", "--test", "javdb"]) == 0
    out = capsys.readouterr().out
    assert calls == ["javdb"] and "跳过" in out and "访问受限" in out and "默认 https://fc2db.net" in out


def test_b03_cli_verify_does_not_mark_a_resumable_run(tmp_path, capsys):
    from fc2_organizer_app.journal import RunJournal
    home = tmp_path / "home"
    journal = RunJournal(home, [], library_root=str(tmp_path), label="t")
    journal.finish({}, incomplete=True)                       # 本进程仍可续传
    from fc2_organizer_app.journal import pending_runs
    assert pending_runs(home) == []
    assert cli.main(["--home", str(home), "verify", "--mark-reviewed"]) == 0
