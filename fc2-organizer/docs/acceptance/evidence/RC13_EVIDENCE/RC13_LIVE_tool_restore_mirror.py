# -*- coding: utf-8 -*-
"""Restore C:\\yyy\\FC2PPV to the pre-run state recorded by the rc11 audit (inventory.tsv + snap_before.json),
using only files already on C: (C:\\yyy\\FC2PPV and C:\\yyy\\FC2LIB). Never touches D:.

usage: restore_mirror.py dry|run
Files are matched by (size, blake2b(head 1 MiB + middle 64 KiB + tail 1 MiB)) — the audit's own snapshot digest —
and moved back with os.rename (same volume: sparse stand-ins stay sparse). Files that match nothing in the
snapshot (NFO / images the organizer downloaded, _FFCC logs) are moved to C:\\yyy\\_restore_extras\\<stamp>\\..., never deleted.
"""
import collections, hashlib, json, os, sys, time

AUDIT = r'C:\Users\ctgVD\.claude\jobs\74671264\tmp'
SRC = r'C:\yyy\FC2PPV'
LIB = r'C:\yyy\FC2LIB'
EXTRAS = r'C:\yyy\_restore_extras\%s' % time.strftime('%Y%m%d-%H%M%S')
EDGE = 1 << 20
L = lambda p: '\\\\?\\' + p
mode = sys.argv[1]
assert mode in ('dry', 'run')


def digest(path, size):
    h = hashlib.blake2b(digest_size=16)
    with open(L(path), 'rb') as fh:
        h.update(fh.read(EDGE))
        if size > 2 * EDGE:
            fh.seek(size // 2 - 32768)
            h.update(fh.read(65536))
            fh.seek(size - EDGE)
            h.update(fh.read(EDGE))
        elif size > EDGE:
            h.update(fh.read())
    return h.hexdigest()


before = json.load(open(os.path.join(AUDIT, 'snap_before.json'), encoding='utf-8'))
assert all(s >= 0 for _p, s, _h in before), 'snapshot has errors'
sizes = {s for _p, s, _h in before}
inventory = [l.rstrip('\n').split('\t') for l in open(os.path.join(AUDIT, 'inventory.tsv'), encoding='utf-8')]
dirs = [SRC + '\\' + r[3] for r in inventory if r[0] == 'D']
assert len(before) == sum(1 for r in inventory if r[0] == 'F')

current = []
for root in (SRC, LIB):
    for dp, dn, fn in os.walk(L(root)):
        for f in fn:
            current.append(os.path.join(dp, f)[4:])
print('current files', len(current), 'snapshot files', len(before))

key_of = {}
pool = collections.defaultdict(list)
for p in current:
    size = os.path.getsize(L(p))
    if size in sizes:
        k = (size, digest(p, size))
        key_of[os.path.normcase(p)] = k
        pool[k].append(p)

claimed = set()
plan, missing = [], []
pending = []
for path, size, h in before:
    n = os.path.normcase(path)
    if key_of.get(n) == (size, h) and n not in claimed:
        claimed.add(n)
    else:
        pending.append((path, size, h))
for path, size, h in pending:
    for cand in pool.get((size, h), ()):
        if os.path.normcase(cand) not in claimed:
            claimed.add(os.path.normcase(cand))
            plan.append((cand, path))
            break
    else:
        missing.append(path)
extras = [p for p in current if os.path.normcase(p) not in claimed]
print('in place', len(before) - len(pending), '| to move back', len(plan), '| missing', len(missing), '| extras', len(extras))
for m in missing[:20]:
    print('  MISSING', m)
print('extras by top folder', collections.Counter(p.split('\\')[2] + '\\' + (p.split('\\')[3] if len(p.split('\\')) > 4 else '') for p in extras).most_common(8))
if mode == 'dry' or missing:
    if missing:
        print('STOP: missing files — not restoring')
    sys.exit(0)

# Move extras out first (they may sit where an original file has to go back).
for p in extras:
    rel = os.path.splitdrive(p)[1].lstrip('\\')
    target = os.path.join(EXTRAS, rel)
    os.makedirs(L(os.path.dirname(target)), exist_ok=True)
    os.rename(L(p), L(target))
# Two-step moves avoid collisions when files swap places.
staged = []
for k, (cand, path) in enumerate(plan):
    tmp = os.path.join(os.path.dirname(cand), '~restore%06d.tmp' % k)
    os.rename(L(cand), L(tmp))
    staged.append((tmp, path))
for tmp, path in staged:
    os.makedirs(L(os.path.dirname(path)), exist_ok=True)
    os.rename(L(tmp), L(path))
for d in dirs:
    os.makedirs(L(d), exist_ok=True)
keep = {os.path.normcase(d) for d in dirs} | {os.path.normcase(SRC)}
removed = 0
for root in (SRC, LIB):
    for dp, dn, fn in os.walk(L(root), topdown=False):
        d = dp[4:]
        if os.path.normcase(d) in keep or os.path.normcase(d) == os.path.normcase(LIB):
            continue
        try:
            os.rmdir(dp)
            removed += 1
        except OSError:
            pass
print('restored; extras moved to', EXTRAS, '| empty dirs removed', removed)
