# -*- coding: utf-8 -*-
"""Three-way per-number comparison of result reports (rc10 / rc11 / rc12).

usage: compare3.py OUT.md RC12_RESULT.csv [RC12_RESULT2.csv ...]
Side rows of rc12 (status codes DUPLICATE / HOLD) are not counted, as in the report's own summary.
"""
import collections, csv, os, sys

R10 = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc10-20261202\home\reports'
R11 = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc11-20261203\home\reports'
RC10 = [os.path.join(R10, n) for n in ('result-20261202-172235.csv', 'result-20261202-172411.csv')]
RC11 = [os.path.join(R11, n) for n in ('result-20261202-185215.csv', 'result-20261202-185405.csv')]
SIDE = {'DUPLICATE', 'HOLD'}


def load(paths):
    rows = []
    for p in paths:
        with open(p, encoding='utf-8-sig', newline='') as f:
            rows += [r for r in csv.DictReader(f) if r['状态码'] not in SIDE]
    return rows


def counts(rows):
    return collections.Counter(r['状态码'] for r in rows)


def per_number(rows):
    out = collections.defaultdict(collections.Counter)
    for r in rows:
        out[r['番号'] or '(未识别) ' + os.path.basename(r['源文件'])][r['状态码']] += 1
    return out


def verdict(c):
    if not c:
        return '—'
    return ' + '.join('%s×%d' % (k, v) if v > 1 else k for k, v in sorted(c.items()))


if __name__ == '__main__':
    out_md = sys.argv[1]
    v = {'rc10': load(RC10), 'rc11': load(RC11)}
    if len(sys.argv) > 2:
        v['rc12'] = load(sys.argv[2:])
    lines = ['| 版本 | 条目 | SUCCESS | BLOCKED | FAILED | 其它 |', '|---|---|---|---|---|---|']
    for name, rows in v.items():
        c = counts(rows)
        other = {k: n for k, n in c.items() if k not in ('SUCCESS', 'BLOCKED', 'FAILED')}
        lines.append('| %s | %d | %d | %d | %d | %s |' % (name, len(rows), c['SUCCESS'], c['BLOCKED'], c['FAILED'], other or ''))
    print('\n'.join(lines))
    if 'rc12' in v:
        maps = {k: per_number(rows) for k, rows in v.items()}
        numbers = sorted(set().union(*maps.values()))
        diff = []
        for n in numbers:
            a, b, c = (verdict(maps[k].get(n)) for k in ('rc10', 'rc11', 'rc12'))
            if not (a == b == c):
                diff.append('| %s | %s | %s | %s |' % (n, a, b, c))
        lines += ['', '番号 %d 个；三个版本结果不完全相同的 %d 个：' % (len(numbers), len(diff)), '',
                  '| 番号 | rc10 | rc11 | rc12 |', '|---|---|---|---|'] + diff
    open(out_md, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
