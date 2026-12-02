# usage: runcli12.py OUT.log <cli args...>   — runs the installed rc12 ffcc-cli.cmd with a clean environment
import ctypes, os, subprocess, sys
env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PYTHON')}
env['FFCC_HOME'] = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12b-20261202\home'
cli = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12b-20261202\install\current\ffcc-cli.cmd'
out = sys.argv[1]
p = subprocess.run([cli] + sys.argv[2:], capture_output=True, env=env, stdin=subprocess.DEVNULL)
b = p.stdout + p.stderr
try:
    s = b.decode('utf-8')
    enc = 'utf-8'
except UnicodeDecodeError:
    s = b.decode('cp%d' % ctypes.windll.kernel32.GetOEMCP(), 'replace')
    enc = 'oem'
open(out, 'w', encoding='utf-8').write(s + '\nexit=%d enc=%s\n' % (p.returncode, enc))
print('exit', p.returncode, enc, len(s))
