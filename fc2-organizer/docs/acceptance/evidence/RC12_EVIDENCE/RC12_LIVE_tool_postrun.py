import rc12paths
# -*- coding: utf-8 -*-
"""rc12 TC-15 post-run: snapshot after, conservation, undo-archive, snapshot after undo, undo check.
usage: postrun.py after|undo
"""
import glob, os, subprocess, sys
TMP = r'C:\Users\ctgVD\.claude\jobs\2d173a59\tmp'
EV = rc12paths.EV
SNAP = r'C:\Users\ctgVD\.claude\jobs\74671264\tmp\snapshot.py'
PY = sys.executable


def run(args, out):
    p = subprocess.run([PY] + args, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       env=dict(os.environ, PYTHONUTF8='1'))
    s = p.stdout + p.stderr
    open(out, 'w', encoding='utf-8').write(s + '\nexit=%d\n' % p.returncode)
    print(s[-3000:])
    print('exit', p.returncode)


step = sys.argv[1]
logs = sorted(glob.glob(r'C:\yyy\FC2PPV\_FFCC\记录-*.csv'))
print('archive logs', logs)
if step == 'after':
    run([SNAP, os.path.join(TMP, 'snap12_after.json'), r'C:\yyy\FC2PPV', r'C:\yyy\FC2LIB'], os.path.join(EV, '20_snapshot_after.txt'))
    run([os.path.join(TMP, 'conserve.py'), os.path.join(TMP, 'snap12_before.json'), os.path.join(TMP, 'snap12_after.json')],
        os.path.join(EV, '21_conservation.txt'))
elif step == 'undo':
    for i, log in enumerate(logs):
        run([os.path.join(TMP, 'runcli12b.py'), os.path.join(EV, '30_undo_archive_%d.log' % i), '--utf8-output', 'undo-archive', log],
            os.path.join(EV, '30_undo_archive_%d_runner.txt' % i))
    run([SNAP, os.path.join(TMP, 'snap12_undo.json'), r'C:\yyy\FC2PPV', r'C:\yyy\FC2LIB'], os.path.join(EV, '31_snapshot_undo.txt'))
    for i, log in enumerate(logs):
        run([os.path.join(TMP, 'conserve.py'), os.path.join(TMP, 'snap12_before.json'), os.path.join(TMP, 'snap12_undo.json'),
             os.path.join(TMP, 'snap12_undo.json'), log], os.path.join(EV, '32_undo_check_%d.txt' % i))
