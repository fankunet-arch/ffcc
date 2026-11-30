"""应用层安全需求：D-CRED-1..3（R6.1 §5、R6.2 §5）与 V-DEPS 运行时守卫（R6.2 §2）。"""

from __future__ import annotations

import ast
from pathlib import Path

from fc2_organizer_app import runtime_check

APP = Path(__file__).resolve().parents[2] / "src" / "fc2_organizer_app"


def _trees():
    return {path.name: ast.parse(path.read_text(encoding="utf-8")) for path in APP.glob("*.py")}


def test_d_cred_1_the_credential_is_constructed_in_exactly_one_place():
    sites = [(name, node.lineno) for name, tree in _trees().items() for node in ast.walk(tree)
             if isinstance(node, ast.Call) and ast.unparse(node.func).endswith("AmaneHostCredential")]
    assert [name for name, _ in sites] == ["engines.py"]


def test_d_cred_2_no_traceback_locals_faulthandler_or_custom_unraisablehook():
    forbidden = {"faulthandler", "capture_locals", "unraisablehook", "excepthook", "print_exc", "format_exc",
                 "logging"}
    hits = [(name, node.lineno) for name, tree in _trees().items() for node in ast.walk(tree)
            if (isinstance(node, ast.Attribute) and node.attr in forbidden)
            or (isinstance(node, ast.Name) and node.id in forbidden)
            or (isinstance(node, (ast.Import, ast.ImportFrom)) and any(a.name in forbidden for a in node.names))
            or (isinstance(node, ast.keyword) and node.arg in forbidden)]
    assert hits == []


def test_d_cred_3_the_token_local_is_rebound_right_after_constructing_the_credential():
    tree = _trees()["engines.py"]
    function = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_amane")
    statements = [ast.unparse(s) for s in ast.walk(function) if isinstance(s, ast.Assign)]
    index = next(i for i, s in enumerate(statements) if "AmaneHostCredential(token)" in s)
    assert statements[index + 1] == "token = None"


def test_v_deps_the_verified_matrix_is_what_this_environment_runs():
    assert runtime_check.runtime_problems() == []


def test_v_deps_a_mismatch_is_reported(monkeypatch):
    monkeypatch.setitem(runtime_check.VERIFIED_MATRIX, "httpx", "9.9.9")
    problems = runtime_check.runtime_problems()
    assert any("httpx" in p and "9.9.9" in p for p in problems)
