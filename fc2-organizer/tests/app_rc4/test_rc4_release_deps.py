"""rc4（EL-057 / EL-058）：构建器的依赖闭包计算与安装版自检。

EL-057 红孪生：rc2 / rc3 的手写依赖清单（传输矩阵 + certifi + idna）漏掉了 anyio 在 Python < 3.15 上需要的 typing_extensions；
闭包计算必须自动包含它，自检必须能发现缺失的文件、被改动的文件和非可选依赖缺失。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from fc2_organizer_app import cli, selfcheck
from fc2_organizer_app.runtime_check import RUNTIME_ROOTS, VERIFIED_MATRIX

ROOT = Path(__file__).resolve().parents[2]


def _build_tool():
    spec = importlib.util.spec_from_file_location("ffcc_build_v1_release", ROOT / "tools" / "build_v1_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_closure_contains_typing_extensions_and_excludes_extras():
    graph = _build_tool().dependency_closure(RUNTIME_ROOTS)
    names = set(graph)
    assert "typing-extensions" in names                       # anyio：python_version < "3.15"（随附运行时 3.14.10）
    assert {"httpx", "httpcore", "anyio", "h11", "sniffio", "certifi", "idna", "pillow"} <= names
    assert not names & {"click", "h2", "trio", "socksio", "brotli", "rich", "exceptiongroup", "olefile"}
    tool = _build_tool()
    reviewed = {tool._normalize(k) for k in {**VERIFIED_MATRIX, **tool.REVIEWED_VERSIONS}}
    assert set(graph) == reviewed                              # R4-10：闭包 = 审核清单，没有未审核成员
    for key, entry in graph.items():
        assert {tool._normalize(k): v for k, v in {**VERIFIED_MATRIX, **tool.REVIEWED_VERSIONS}.items()}[key] == \
            entry["version"], key
    old_hand_written = {*VERIFIED_MATRIX, "certifi", "idna"}
    assert "typing_extensions" not in old_hand_written         # 这正是 rc2 / rc3 漏掉的那一个


def _fake_vendor(tmp_path: Path, monkeypatch, *, missing_import: str | None = None, optional=()):
    vendor = tmp_path / "vendor"
    package = vendor / "ffccfakepkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    body = f"import {missing_import}\n" if missing_import else "X = 2\n"
    (package / "lazy.py").write_text(body, encoding="utf-8")
    files = {p.relative_to(vendor).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in package.rglob("*.py")}
    manifest = {"roots": ["pytest"], "distributions": {
        "pytest": {"version": __import__("pytest").__version__, "requires": [], "optional": list(optional),
                   "top_level": ["ffccfakepkg"], "files": files}}}
    (vendor / selfcheck.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.syspath_prepend(str(vendor))
    for name in [m for m in sys.modules if m.startswith("ffccfakepkg")]:
        monkeypatch.delitem(sys.modules, name)
    return vendor


def test_dependencies_check_is_skipped_outside_a_package(monkeypatch):
    monkeypatch.setattr(selfcheck, "find_manifest", lambda: None)
    assert selfcheck.check_dependencies().ok is None and selfcheck.check_imports().ok is None


def test_dependencies_check_detects_missing_and_altered_files(tmp_path, monkeypatch):
    vendor = _fake_vendor(tmp_path, monkeypatch)
    assert selfcheck.check_dependencies().ok is True
    (vendor / "ffccfakepkg" / "lazy.py").write_text("X = 3\n", encoding="utf-8")
    result = selfcheck.check_dependencies()
    assert result.ok is False and any("不一致" in d for d in result.details)
    (vendor / "ffccfakepkg" / "lazy.py").unlink()
    result = selfcheck.check_dependencies()
    assert result.ok is False and any("缺失" in d for d in result.details)


def test_dependencies_check_detects_a_requirement_outside_the_manifest(tmp_path, monkeypatch):
    vendor = _fake_vendor(tmp_path, monkeypatch)
    data = json.loads((vendor / selfcheck.MANIFEST_NAME).read_text(encoding="utf-8"))
    data["distributions"]["pytest"]["requires"] = ["typing_extensions_not_packaged"]
    (vendor / selfcheck.MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    result = selfcheck.check_dependencies()
    assert result.ok is False and any("不在依赖清单中" in d for d in result.details)


def test_import_sweep_fails_on_a_lazily_imported_missing_dependency(tmp_path, monkeypatch):
    """EL-057 的形态：入口模块能导入，子模块在使用时才导入一个没有随附的必需依赖。"""
    _fake_vendor(tmp_path, monkeypatch, missing_import="ffcc_absent_required_dep")
    result = selfcheck.check_imports()
    assert result.ok is False and any("ffcc_absent_required_dep" in d for d in result.details)


def test_import_sweep_tolerates_only_declared_optional_dependencies(tmp_path, monkeypatch):
    _fake_vendor(tmp_path, monkeypatch, missing_import="ffcc_absent_optional_dep", optional=["ffcc-absent-optional-dep"])
    result = selfcheck.check_imports()
    assert result.ok is True and any("可选依赖" in d for d in result.details)


def test_r4_04_a_dependency_required_elsewhere_is_never_tolerated_as_optional(tmp_path, monkeypatch):
    vendor = _fake_vendor(tmp_path, monkeypatch, missing_import="ffcc_absent_optional_dep",
                          optional=["ffcc-absent-optional-dep"])
    data = json.loads((vendor / selfcheck.MANIFEST_NAME).read_text(encoding="utf-8"))
    data["distributions"]["other"] = {"version": "0", "requires": ["ffcc_absent_optional_dep"], "optional": [],
                                      "top_level": [], "files": {}}
    (vendor / selfcheck.MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    result = selfcheck.check_imports()
    assert result.ok is False and any("ffcc_absent_optional_dep" in d for d in result.details)


def test_r4_05_a_package_without_its_manifest_fails_instead_of_skipping(tmp_path, monkeypatch):
    (tmp_path / "app" / "runtime").mkdir(parents=True)
    (tmp_path / "app" / "vendor").mkdir()
    monkeypatch.setattr(selfcheck.sys, "executable", str(tmp_path / "app" / "runtime" / "python.exe"))
    monkeypatch.setattr(selfcheck, "find_manifest", lambda: None)
    assert selfcheck.check_dependencies().ok is False
    assert selfcheck.check_imports().ok is False


def test_r4_02_local_http_ignores_proxy_settings(monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")        # 不可达的代理：本机往返不得经过它
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    assert selfcheck.check_local_http().ok is True


def test_local_http_roundtrip_uses_real_sockets_and_converts_images():
    result = selfcheck.check_local_http()
    assert result.ok is True, result.details
    assert any("cover.webp → JPEG" in d for d in result.details)
    assert any("cover.png → JPEG" in d for d in result.details)


def test_cli_selfcheck_writes_a_report_and_skips_package_only_checks_in_development(tmp_path, capsys):
    report = tmp_path / "selfcheck.json"
    assert cli.main(["--home", str(tmp_path / "home"), "selfcheck", "--json", str(report)]) == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    verdicts = {c["name"]: c["verdict"] for c in data["checks"]}
    assert verdicts == {"runtime": "PASS", "dependencies": "SKIP", "imports": "SKIP", "local_http": "PASS"}
    assert data["ok"] is True and "自检结论：通过" in capsys.readouterr().out
    assert not (tmp_path / "home").exists()                    # 不联网的自检不写配置目录


@pytest.mark.parametrize("name", ["FFCC_DEPENDENCIES.json"])
def test_manifest_name_is_shared_by_builder_and_selfcheck(name):
    assert _build_tool().DEPENDENCY_MANIFEST == selfcheck.MANIFEST_NAME == name
