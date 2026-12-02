import rc12paths
import csv, glob, os
R = rc12paths.REP
X = r'C:\yyy\_restore_extras\20261202-201416'
MARK = os.sep + '_FFCC' + os.sep
src = 0
for p in glob.glob(os.path.join(R, '*.csv')):
    src += sum(1 for r in csv.DictReader(open(p, encoding='utf-8-sig')) if MARK in r['源文件'])
logrows = inside = 0
for p in rc12paths.archive_logs():
    for r in list(csv.reader(open(p, encoding='utf-8-sig')))[1:]:
        logrows += 1
        if MARK in r[2]:
            inside += 1
nested = [d for d, dn, _ in os.walk('\\\\?\\' + os.path.dirname(os.path.dirname(os.path.dirname(rc12paths.archive_logs()[0])))) if os.path.basename(d) == '_FFCC' and '_FFCC' in os.path.dirname(d)]
print('report rows (preview+result) whose source is inside _FFCC:', src)
print('archive log rows', logrows, '| rows moving something out of _FFCC:', inside)
print('nested _FFCC folders inside _FFCC:', len(nested))
