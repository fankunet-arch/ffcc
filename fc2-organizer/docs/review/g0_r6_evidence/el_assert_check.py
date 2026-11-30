"""G0 delta: for the five EL-003..005 test files, compare ast.Assert counts and test function names
between 88fbe1e and 21a088a (git show)."""
import ast, subprocess, sys
REPO = sys.argv[1]
FILES = ["tests/unit/discovery/test_discovery_models.py", "tests/unit/execution/test_execution_seal.py",
         "tests/unit/execution/test_execution_manifest.py", "tests/unit/discovery/test_discovery_basic.py",
         "tests/unit/http/test_httpx_transport_decode_c3.py"]
def load(rev, path):
    src = subprocess.run(["git", "-C", REPO, "show", f"{rev}:fc2-organizer/{path}"], capture_output=True, check=True).stdout.decode("utf-8")
    t = ast.parse(src)
    asserts = sum(isinstance(n, ast.Assert) for n in ast.walk(t))
    fns = {n.name for n in ast.walk(t) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")}
    return asserts, fns
for f in FILES:
    a0, f0 = load("88fbe1e", f); a1, f1 = load("21a088a", f)
    print(f, "asserts", a0, "->", a1, "| test fns equal:", f0 == f1, "| removed:", sorted(f0 - f1), "| added:", sorted(f1 - f0))
