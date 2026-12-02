# compare _FFCC archive logs rc12 baseline vs rc13: per category, and residue / ad source sets
import collections, csv, glob, sys
R12 = sorted(glob.glob(r'C:\yyy\_restore_extras\20261202-231933\yyy\FC2PPV\_FFCC\记录-*.csv'))
R13 = sorted(glob.glob(r'C:\yyy\FC2PPV\_FFCC\记录-*.csv'))
out = open(sys.argv[1], 'w', encoding='utf-8')
def say(*a):
    print(*a); print(*a, file=out)
def rows(logs):
    res = []
    for p in logs:
        rr = list(csv.reader(open(p, encoding='utf-8-sig')))
        res += rr[1:]
    return rr[0], res
h, a = rows(R12)
_, b = rows(R13)
say('header', h)
say('rc12 logs', R12); say('rc13 logs', R13)
for label, rs in (('rc12', a), ('rc13', b)):
    say(label, 'rows', len(rs), dict(collections.Counter((r[1], r[5]) for r in rs)))
def srcset(rs, cat, pred=lambda r: True):
    return {r[2] for r in rs if r[1] == cat and r[5] == 'moved' and pred(r)}
for cat in ('已处理残留',):
    x, y = srcset(a, cat), srcset(b, cat)
    say(cat, 'rc12', len(x), 'rc13', len(y), 'only rc12', len(x - y), 'only rc13', len(y - x))
    for s in sorted(x - y)[:30]: say('   only rc12:', s)
    for s in sorted(y - x)[:30]: say('   only rc13:', s)
ad = lambda r: '广告' in r[4]
x, y = srcset(a, '待确认', ad), srcset(b, '待确认', ad)
say('ads (待确认, reason 广告/样片) rc12', len(x), 'rc13', len(y), 'same set', x == y)
for s in sorted(x ^ y): say('   ad diff:', s)
x, y = srcset(a, '重复'), srcset(b, '重复')
say('重复 rc12', len(x), 'rc13', len(y), 'rc12 dups still dup in rc13', len(x & y), 'rc12 dups not dup in rc13', len(x - y))
for s in sorted(x - y): say('   rc12 dup not in rc13 重复:', s)
