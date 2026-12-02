import json, os, sys, time, collections
sys.path.insert(0, r'C:\Claude\Projects\UserProjects\ffcc\.claude\worktrees\v1-final\fc2-organizer\src')
from fc2_organizer_app import multipart
G = json.load(open(r'C:\Users\ctgVD\.claude\jobs\2d173a59\tmp\rc13\groups.json', encoding='utf-8'))
P = json.load(open(r'C:\Users\ctgVD\.claude\jobs\2d173a59\tmp\rc13\proto_out.json', encoding='utf-8'))
class It:
    def __init__(s, p): s.source_path = p
t = time.time()
out = {}
diff = 0
want = set(sys.argv[1:])
for n, g in sorted(G.items()):
    if want and n[4:] not in want:
        continue
    a = multipart.analyse(tuple(It(f['path']) for f in g['files']))
    nc = os.path.normcase
    dest = {}
    for k, ps in a.sets.items():
        for p in ps.members:
            dest[nc(p)] = 'part'
    for k, h in a.held.items():
        dest[k] = 'hold'
    for k, ss in a.sides.items():
        for sd in ss:
            dest[nc(sd.path)] = {'duplicate': 'dup', 'hold': 'hold'}[sd.category]
    for it in a.items:
        b = nc(it.source_path)
        if b not in dest:
            dest[b] = 'lib' if b not in a.notes else 'NOTE'
    names = {nc(f['path']): f['name'] for f in g['files']}
    dest = {names.get(k, k): v for k, v in dest.items()}
    rule = a.rules.get(n, 'R1')
    exp = {k: v[0] for k, v in P[n][1].items()}
    pr = P[n][0]
    ok = all(dest.get(k) == v or (v == 'lib' and dest.get(k) == 'lib') for k, v in exp.items())
    out[n] = [rule, dest]
    if not ok:
        diff += 1
        print('DIFF', n, 'proto', pr, 'real', rule, '|', ' '.join(f"{k[-16:]}:{exp.get(k)}/{dest.get(k)}" for k in exp))
print('rules', collections.Counter(v[0] for v in out.values()).most_common())
print('diff', diff, 'time %.0fs' % (time.time() - t))
json.dump(out, open(r'C:\Users\ctgVD\.claude\jobs\2d173a59\tmp\rc13\real_out.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
