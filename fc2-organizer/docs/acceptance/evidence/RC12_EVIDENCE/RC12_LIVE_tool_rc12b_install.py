# -*- coding: utf-8 -*-
"""Verify SHA256SUMS of the rc12 release dir and install it into an isolated root (no shortcut, own FFCC_HOME)."""
import ctypes, hashlib, json, os, shutil, subprocess, sys, time
from pathlib import Path

REL = Path(r"C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc12\FFCC-V1.0-Release")
ROOT = Path(r"C:\Claude\Projects\UserProjects\ffcc-audit-rc12b-20261202")
INSTALL = ROOT / "install"
HOME = ROOT / "home"
EVID = ROOT / "evidence"
for d in (HOME, EVID):
    d.mkdir(parents=True, exist_ok=True)
sys.stdout.reconfigure(encoding="utf-8")


def decode(b):
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp%d" % ctypes.windll.kernel32.GetOEMCP(), "replace")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


bad = []
lines = [l for l in (REL / "SHA256SUMS").read_text(encoding="utf-8").splitlines() if l.strip()]
for line in lines:
    digest, name = line.split(None, 1)
    p = REL / name.strip().lstrip("*")
    if not p.is_file() or sha(p) != digest.lower():
        bad.append(name)
print("SHA256SUMS", len(lines), "bad", bad)
# Same settings as the rc10 / rc11 audit runs (builtin sources, library C:\yyy\FC2LIB, titled names, batch 1000).
settings = json.loads(Path(r"C:\Claude\Projects\UserProjects\ffcc-audit-rc11-20261203\home\settings.json").read_text(encoding="utf-8"))
(HOME / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "PYTHONUTF8", "PYTHONIOENCODING", "PYTHONPATH", "PYTHONHOME")}
env["FFCC_HOME"] = str(HOME)
cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(REL / "install.ps1"), "-InstallRoot", str(INSTALL), "-NoShortcut"]
t0 = time.time()
p = subprocess.run(cmd, capture_output=True, env=env, cwd=str(ROOT))
out = decode(p.stdout) + decode(p.stderr)
(EVID / "01_install_console.txt").write_text(out, encoding="utf-8")
print(out[-2000:])
print("exit", p.returncode, "seconds %.1f" % (time.time() - t0))
