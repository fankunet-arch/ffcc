import csv, glob, sys
REP = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc13-20261202\home\reports'
for f in sorted(glob.glob(REP + r'\result-*.csv')):
    for r in csv.DictReader(open(f, encoding='utf-8-sig')):
        if r['番号'][4:] in sys.argv[1:]:
            print(r['番号'], r['状态码'], r['源文件'][-60:])
            print('   原因:', r['原因'][:900])
            print('   去向:', r['去向'][-200:])
