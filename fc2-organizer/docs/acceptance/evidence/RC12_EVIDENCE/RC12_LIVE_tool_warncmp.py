import rc12paths
import csv, os
R = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12-20261202\home\reports'
for pv, rs in rc12paths.pairs():
    P = list(csv.DictReader(open(os.path.join(R, pv), encoding='utf-8-sig')))
    S = list(csv.DictReader(open(os.path.join(R, rs), encoding='utf-8-sig')))
    for a, b in zip(P, S):
        cols = [k for k, v in a.items() if '假分段' in (v or '') or '疑似' in (v or '')]
        if cols:
            print(a['番号'], a['状态码'], '->', b['状态码'], '| preview cols', cols)
            for k in cols:
                i = a[k].find('疑似')
                print('   P[%s]: %s' % (k, a[k][max(0, i - 20):i + 120]))
                print('   R[%s]: %s' % (k, b[k][:160]))
