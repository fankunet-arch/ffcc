# -*- coding: utf-8 -*-
"""rc13 full-run analysis (run with the dev venv: reads durations with the repo's mediainfo; read-only).

usage: analyze13.py counts|prevres|ffcc|diff|table OUT.txt
"""
import collections, csv, glob, os, re, sys
sys.path.insert(0, r'C:\Claude\Projects\UserProjects\ffcc\.claude\worktrees\v1-final\fc2-organizer\src')
from fc2_organizer_app.mediainfo import read_media_info

REP13 = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc13-20261202\home\reports'
REP12 = r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12-20261203\home\reports'
SRC = r'C:\yyy\FC2PPV'
LIB = r'C:\yyy\FC2LIB'
VIDEO = ('.mp4', '.mkv', '.avi', '.wmv', '.mov', '.ts', '.m2ts', '.webm', '.flv', '.m4v', '.mpg', '.mpeg', '.rmvb')
L50 = ('4577447 4577473 4577475 4582089 4583232 4583233 4583752 4584590 4584819 4586523 4586531 4586532 4587045 4587928 4587943 4588317 '
       '4588423 4588428 4588448 4588567 4588898 4588967 4589162 4590323 4590423 4593886 4594364 4594645 4596856 4596895 4597378 4597399 4600657 '
       '4586357 4586837 4588324 4588403 4589294 4590692 4590972 4592316 4593313 4593518 4594742 4595444 4595480 4595758 4597160 4597479 4598677').split()
TC = {
    'TC-02': '4594742 4586357 4588403 4592316',
    'TC-03': '4569514',
    'TC-04': '4588898 4582089 4593886 4596895',
    'TC-05': '4569231 4588964 4591784 4592756 4597473',
    'TC-06': '4569407 4570572 4535193 4568698 4569422 4543006',
    'TC-07': '4534438 4591021',
    'TC-10': '4586523',
}
out = open(sys.argv[2], 'w', encoding='utf-8')


def say(*a):
    print(*a)
    print(*a, file=out)


def pairs(rep):
    p = sorted(glob.glob(os.path.join(rep, 'preview-*.csv')))
    s = sorted(glob.glob(os.path.join(rep, 'result-*.csv')))
    assert len(p) == len(s) and p, (rep, p, s)
    return list(zip(p, s))


def load(path):
    return list(csv.DictReader(open(path, encoding='utf-8-sig')))


def results(rep):
    rows = []
    for _p, s in pairs(rep):
        rows += load(s)
    return rows


MAIN = lambda r: r['状态码'] not in ('DUPLICATE', 'HOLD')
step = sys.argv[1]

if step == 'counts':
    for label, rep in (('rc12', REP12), ('rc13', REP13)):
        rows = results(rep)
        main = [r for r in rows if MAIN(r)]
        c = collections.Counter(r['状态码'] for r in main)
        side = collections.Counter(r['状态码'] for r in rows if not MAIN(r))
        say(label, 'main rows', len(main), dict(sorted(c.items())), '| side rows', dict(side))
        ok = {r['番号'] for r in main if r['状态码'] in ('SUCCESS', 'PARTIAL')}
        held = {r['番号'] for r in main if r['状态码'] == 'HELD'} | {r['番号'] for r in rows if r['状态码'] == 'HOLD' and r['番号'] not in ok}
        say('   works organised (SUCCESS/PARTIAL numbers)', len(ok), '| works only in 待确认', len(held - ok),
            '| organised + 待确认', len(ok | held), '| BLOCKED rows', c.get('BLOCKED', 0))

elif step == 'prevres':
    def norm(s):
        s = s.replace('（整理后归档）', '').replace('（已归档）', '')
        s = re.sub(r'本条不整理 → (\S+?)（执行时移入，可拖回原处重新预览）', r'\1', s)
        s = re.sub(r'已移入 (\S+)', r'\1', s)
        s = re.sub(r'(已|将)?归档到 ', '', s)
        return s
    n = eq = 0
    for pv, rs in pairs(REP13):
        P, R = load(pv), load(rs)
        say(os.path.basename(pv), len(P), os.path.basename(rs), len(R))
        for a, b in zip(P, R):
            n += 1
            if a['源文件'] != b['源文件']:
                say('ROW ORDER DIFF', a['源文件'], b['源文件'])
            if norm(a['去向']) == norm(b['去向']):
                eq += 1
            else:
                say('DIFF', a['状态码'], '->', b['状态码'], b['番号'], '\n  P:', a['去向'][-160:], '\n  R:', b['去向'][-160:])
    say('rows', n, '去向 equal after wording normalisation', eq)

elif step == 'ffcc':
    base = os.path.join(SRC, '_FFCC')
    for cat in sorted(os.listdir(base)):
        d = os.path.join(base, cat)
        if not os.path.isdir(d):
            continue
        subs = sorted(os.listdir(d))
        no_reason = [s for s in subs if os.path.isdir(os.path.join(d, s)) and not os.path.isfile(os.path.join(d, s, '原因.txt'))]
        files = sum(len(fs) for _r, _d, fs in os.walk(d))
        say(cat, 'folders', len(subs), 'files', files, 'folders without 原因.txt', len(no_reason), no_reason[:10])
    nested = [r for r, ds, _f in os.walk(SRC) if r != SRC and any(x.casefold() == '_ffcc' for x in ds)]
    say('nested _FFCC dirs below the source root (outside the top _FFCC):', [r for r in nested if not r.startswith(base)])

elif step in ('diff', 'table'):
    r12 = collections.defaultdict(list)
    r13 = collections.defaultdict(list)
    for r in results(REP12):
        r12[r['番号']].append(r)
    for r in results(REP13):
        r13[r['番号']].append(r)

    def summary(rows):
        main = [r['状态码'] for r in rows if MAIN(r)]
        side = collections.Counter(r['状态码'] for r in rows if not MAIN(r))
        return '/'.join(main) + (' ' + ' '.join(f'{k}×{v}' for k, v in sorted(side.items())) if side else '')

    if step == 'diff':
        changed = 0
        for n in sorted(set(r12) | set(r13)):
            a, b = summary(r12.get(n, [])), summary(r13.get(n, []))
            if a != b:
                changed += 1
                say(f'{n:<14} rc12 {a:<34} -> rc13 {b}')
        say('numbers whose status / side rows changed:', changed)
    else:
        def lib_dir(n):
            return [d for d in os.listdir(LIB) if d.split(' ')[0] == n] if os.path.isdir(LIB) else []

        def vid(path):
            info = read_media_info(path)
            d = f'{info.duration_seconds:,.0f}s' if info and info.duration_seconds else '?s'
            res = f'{info.width}x{info.height}' if info and info.pixels else '?'
            return f'{os.path.basename(path)} [{d} {res} {os.path.getsize(path) / 1e6:,.0f}MB]'

        def rule_of(rows, in_lib):
            texts = ' '.join(r['原因'] for r in rows)
            m = sorted(set(re.findall(r'(R\d+|原则 1)', texts)))
            if m:
                return '+'.join(m)
            return ('R12' if in_lib > 1 else 'R1') if in_lib else '-'
        nums = [(n, 'R12-01 list') for n in L50] + [(n, tc) for tc, ns in TC.items() for n in ns.split()]
        if step == 'table':
            for n in sorted(set(r12) | set(r13)):
                if summary(r12.get(n, [])) != summary(r13.get(n, [])) and 'FAILED' not in summary(r12.get(n, [])) + summary(r13.get(n, [])):
                    nums.append((n[4:], 'other change vs rc12'))
        seen = set()
        for n, why in nums:
            if n in seen:
                continue
            seen.add(n)
            key = 'FC2-' + n
            lib = []
            for d in lib_dir(key):
                for f in sorted(os.listdir(os.path.join(LIB, d))):
                    if f.lower().endswith(VIDEO):
                        lib.append(vid(os.path.join(LIB, d, f)))
            dup = [vid(os.path.join(SRC, '_FFCC', '重复', key, f)) for f in sorted(os.listdir(os.path.join(SRC, '_FFCC', '重复', key)))
                   if f.lower().endswith(VIDEO)] if os.path.isdir(os.path.join(SRC, '_FFCC', '重复', key)) else []
            hold = [vid(os.path.join(SRC, '_FFCC', '待确认', key, f)) for f in sorted(os.listdir(os.path.join(SRC, '_FFCC', '待确认', key)))
                    if f.lower().endswith(VIDEO)] if os.path.isdir(os.path.join(SRC, '_FFCC', '待确认', key)) else []
            rows = r13.get(key, [])
            say(f'== {n} ({why}) rule {rule_of(rows, len(lib))} | rc12 {summary(r12.get(key, []))} -> rc13 {summary(rows)}')
            for label, items in (('library', lib), ('重复', dup), ('待确认', hold)):
                for x in items:
                    say(f'     {label:<8} {x}')
            if not (lib or dup or hold):
                say('     (nothing in library / _FFCC)')
