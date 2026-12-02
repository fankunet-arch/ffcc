# -*- coding: utf-8 -*-
"""Conservation + undo checks for the rc12 full run.

usage: conserve.py BEFORE.json AFTER.json [UNDO.json ARCHIVE_LOG.csv]
* conservation: every (size, digest) of BEFORE is still present in AFTER (multiset) — nothing lost, nothing overwritten.
* undo (optional): every 'moved' row of the archive log is back at its original path with its original content,
  and nothing is left at the archived path.
"""
import collections, csv, json, os, sys

before = json.load(open(sys.argv[1], encoding='utf-8'))
after = json.load(open(sys.argv[2], encoding='utf-8'))
errors = [r for r in after if r[1] < 0]
need = collections.Counter((s, h) for _p, s, h in before)
have = collections.Counter((s, h) for _p, s, h in after)
lost = need - have
print('before files', len(before), '| after files', len(after), '| read errors after', len(errors))
print('conservation: lost', sum(lost.values()), '| extra (new files: nfo / downloaded images / logs)', sum((have - need).values()))
for (s, h), n in list(lost.items())[:20]:
    print('  LOST', s, h, n, [p for p, s2, h2 in before if (s2, h2) == (s, h)][:2])
if len(sys.argv) > 4:
    undo = {os.path.normcase(p): (s, h) for p, s, h in json.load(open(sys.argv[3], encoding='utf-8'))}
    orig = {os.path.normcase(p): (s, h) for p, s, h in before}
    rows = list(csv.reader(open(sys.argv[4], encoding='utf-8-sig')))[1:]
    moved = [r for r in rows if len(r) > 5 and r[5] == 'moved']
    back = bad = still = 0
    for r in moved:
        o, a = os.path.normcase(r[2]), os.path.normcase(r[3])
        if o in undo:
            back += 1
            if o in orig and undo[o] != orig[o]:
                bad += 1
        if a in undo:
            still += 1
    print('undo: moved rows', len(moved), '| back at original path', back, '| content differs from before', bad,
          '| still at archived path', still)
    restored = 100.0 * back / len(moved) if moved else 100.0
    print('undo restored %.1f%%' % restored)
