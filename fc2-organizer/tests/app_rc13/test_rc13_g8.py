"""rc13 G8：扫描 / 整理的起点在 ``_FFCC`` 归档目录之内时，明确说明为什么什么都不会整理（rc12 只是静默得到空结果）。"""

from __future__ import annotations

import pytest

from fc2_organizer_app import cli
from fc2_organizer_app.workflow import WorkflowError, archive_source_text, check_paths


def test_check_paths_refuses_a_source_inside_the_archive(tmp_path):
    held = tmp_path / "src" / "_FFCC" / "待确认" / "FC2-4700030"
    held.mkdir(parents=True)
    library = tmp_path / "library"
    library.mkdir()
    with pytest.raises(WorkflowError, match="_FFCC 归档目录之内") as excinfo:
        check_paths(str(held), str(library))
    assert "undo-archive" in str(excinfo.value)
    assert check_paths(str(tmp_path / "src"), str(library))          # 源目录本身照常
    assert archive_source_text(str(tmp_path / "src")) == ""


def test_cli_scan_and_organize_explain_an_archive_source(tmp_path, capsys):
    held = tmp_path / "src" / "_ffcc" / "重复"                        # 不分大小写
    held.mkdir(parents=True)
    library = tmp_path / "library"
    library.mkdir()
    home = tmp_path / "home"
    assert cli.main(["--home", str(home), "scan", str(held)]) == 2
    assert "_FFCC 归档目录之内" in capsys.readouterr().err
    assert cli.main(["--home", str(home), "organize", str(held), "--library", str(library), "--yes"]) == 1
    assert "_FFCC 归档目录之内" in capsys.readouterr().err
