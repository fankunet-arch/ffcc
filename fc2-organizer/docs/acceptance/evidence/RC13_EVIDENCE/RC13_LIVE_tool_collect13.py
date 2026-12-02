# -*- coding: utf-8 -*-
"""Copy rc13 evidence into docs/acceptance/evidence/RC13_EVIDENCE (summaries for the large logs + their SHA-256)."""
import glob, hashlib, os, re, shutil

REPO = r'C:\Claude\Projects\UserProjects\ffcc\.claude\worktrees\v1-final\fc2-organizer'
DST = os.path.join(REPO, r'docs\acceptance\evidence\RC13_EVIDENCE')
EV = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc13-20261202\evidence'
REP = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc13-20261202\home\reports'
R13 = r'C:\Users\ctgVD\.claude\jobs\2d173a59\tmp\rc13'
TMP = r'C:\Users\ctgVD\.claude\jobs\2d173a59\tmp'
GATE = r'C:\Claude\Projects\UserProjects\ffcc-release\1.0.0rc13\gate-work'
os.makedirs(DST, exist_ok=True)


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def cp(src, name):
    shutil.copyfile(src, os.path.join(DST, name))


# regression + gate
cp(os.path.join(R13, 'RC13_REGRESSION_utf8_be5ca8e.txt'), 'RC13_REGRESSION_utf8_be5ca8e.txt')
cp(os.path.join(R13, 'gate13.txt'), 'RC13_RELEASE_GATE_console.txt')
cp(os.path.join(GATE, 'gate_result.json'), 'RC13_RELEASE_GATE_RESULT.json')
cp(os.path.join(R13, 'build13.txt'), 'RC13_BUILD_console.txt')
cp(os.path.join(R13, 'libscan_rc12_baseline.txt'), 'RC13_LIVE_00_libscan_rc12_baseline.txt')

# live run files copied as is
for f in sorted(os.listdir(EV)):
    if f in ('11_organize.log', '30_undo_archive_0.log', '30_undo_archive_1.log'):
        continue
    cp(os.path.join(EV, f), 'RC13_LIVE_' + f)

# large logs: summary lines + tail + SHA-256 of the full file
summ = []
for f in ('11_organize.log', '30_undo_archive_0.log', '30_undo_archive_1.log'):
    p = os.path.join(EV, f)
    lines = open(p, encoding='utf-8').read().splitlines()
    keep = [l for l in lines if re.match(r'^(预览汇总|预览已导出|结果：|结果已导出|已移进 _FFCC|exit=|共 )', l)]
    summ.append('### %s  (%d lines, %d bytes, sha256 %s)' % (f, len(lines), os.path.getsize(p), sha(p)))
    summ += keep
    summ.append('--- last 6 lines')
    summ += lines[-6:]
    summ.append('')
open(os.path.join(DST, 'RC13_LIVE_11_30_large_logs_summary.txt'), 'w', encoding='utf-8').write('\n'.join(summ) + '\n')

# report files
rows = ['%s  %s  %d bytes' % (sha(p), os.path.basename(p), os.path.getsize(p)) for p in sorted(glob.glob(os.path.join(REP, '*')))]
open(os.path.join(DST, 'RC13_LIVE_60_report_files_sha256.txt'), 'w', encoding='utf-8').write('\n'.join(rows) + '\n')

# tools
for f in ('analyze13.py', 'post13.py', 'runcli13.py', 'install13.py', 'archcmp.py', 'showrows.py', 'tc6.py',
          'realcheck.py', 'predict_real.py', 'collect13.py'):
    cp(os.path.join(R13, f), 'RC13_LIVE_tool_' + f)
for f in ('restore_mirror.py', 'verify_restore.py', 'conserve.py', 'undo_check.py'):
    cp(os.path.join(TMP, f), 'RC13_LIVE_tool_' + f)
cp(r'C:\Users\ctgVD\.claude\jobs\74671264\tmp\snapshot.py', 'RC13_LIVE_tool_snapshot.py')
cp(r'C:\Claude\Projects\UserProjects\ffcc-acceptance-tools\libscan.py', 'RC13_LIVE_tool_libscan_as_given.py')
print('\n'.join(sorted(os.listdir(DST))))
print('libscan sha256', sha(r'C:\Claude\Projects\UserProjects\ffcc-acceptance-tools\libscan.py'))
