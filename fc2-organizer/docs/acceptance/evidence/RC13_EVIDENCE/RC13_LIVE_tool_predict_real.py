import json, sys
sys.path.insert(0, '.')
import proto
R = json.load(open('real_out.json', encoding='utf-8'))
A = []; B = []
for n, (rule, dest) in R.items():
    out = {k: (v, rule) for k, v in dest.items()}
    a, b = proto.lib_check(n, proto.G[n], out)
    if a: A.append(n)
    if b: B.append(n)
print('A', len(A), A, 'B', len(B), B)
