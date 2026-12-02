# -*- coding: utf-8 -*-
"""rc13 post-run: snapshot after, conservation, undo-archive, snapshot after undo, undo check.
usage: post13.py after|undo"""
import glob, os, subprocess, sys
TMP = r'C:\Users\ctgVD\.claude\jobs\2d173a59\tmp'
R13 = os.path.join(TMP, 'rc13')
EV = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc13-20261202\evidence'
SNAP = r'C:\Users\ctgVD\.claude\jobs\74671264\tmp\snapshot.py'
PY = sys.executable
BEFORE = os.path.join(R13, 'snap13_before.json')
AFTER = os.path.join(R13, 'snap13_after.json')
UNDO = os.path.join(R13, 'snap13_undo.json')


def run(args, out):
    p = subprocess.run([PY] + args, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       env=dict(os.environ, PYTHONUTF8='1'))
    s = p.stdout + p.stderr
    open(out, 'w', encoding='utf-8').write(s + '\nexit=%d\n' % p.returncode)
    print(s[-2500:])
    print('exit', p.returncode)


step = sys.argv[1]
logs = sorted(glob.glob(r'C:\yyy\FC2PPV\_FFCC\记录-*.csv'))
print('archive logs', logs)
if step == 'after':
    run([SNAP, AFTER, r'C:\yyy\FC2PPV', r'C:\yyy\FC2LIB'], os.path.join(EV, '20_snapshot_after.txt'))
    run([os.path.join(TMP, 'conserve.py'), BEFORE, AFTER], os.path.join(EV, '21_conservation.txt'))
elif step == 'undo':
    for i, log in enumerate(logs):
        run([os.path.join(R13, 'runcli13.py'), os.path.join(EV, '30_undo_archive_%d.log' % i), '--utf8-output', 'undo-archive', log],
            os.path.join(EV, '30_undo_archive_%d_runner.txt' % i))
    run([SNAP, UNDO, r'C:\yyy\FC2PPV', r'C:\yyy\FC2LIB'], os.path.join(EV, '31_snapshot_undo.txt'))
    run([os.path.join(TMP, 'undo_check.py'), AFTER, UNDO] + logs, os.path.join(EV, '32_undo_check.txt'))
    run([os.path.join(TMP, 'conserve.py'), BEFORE, UNDO], os.path.join(EV, '33_conservation_after_undo.txt'))
