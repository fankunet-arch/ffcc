import csv, glob, sys
for label, REP in (('rc12', r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12-20261203\home\reports'), ('rc13', r'C:\Claude\Projects\UserProjects\ffcc-audit-rc13-20261202\home\reports')):
    for f in sorted(glob.glob(REP + r'\result-*.csv')):
        for r in csv.DictReader(open(f, encoding='utf-8-sig')):
            n = r['番号'][4:]
            if n in sys.argv[1:]:
                tm = r['目标媒体']
                print(label, n, r['状态码'], 'target media count', tm.count('.mp4') + tm.count('.mkv') + tm.count('.wmv') + tm.count('.avi'), '| 警告:', r['警告'][:300])
