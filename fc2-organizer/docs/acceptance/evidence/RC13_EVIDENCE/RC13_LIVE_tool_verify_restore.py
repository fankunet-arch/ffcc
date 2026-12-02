import json, os, sys
AUD = r'C:\Users\ctgVD\.claude\jobs\74671264\tmp'
A = json.load(open(os.path.join(AUD, 'snap_before.json'), encoding='utf-8'))
B = json.load(open(sys.argv[1], encoding='utf-8'))
a = {os.path.normcase(p): (s, h) for p, s, h in A}
b = {os.path.normcase(p): (s, h) for p, s, h in B}
print('files equal (path+size+digest):', a == b, len(a), len(b))
inv = [l.rstrip('\n').split('\t') for l in open(os.path.join(AUD, 'inventory.tsv'), encoding='utf-8')]
want = {os.path.normcase('C:\\yyy\\FC2PPV\\' + r[3]) for r in inv if r[0] == 'D'}
have = set()
for dp, dn, fn in os.walk('\\\\?\\C:\\yyy\\FC2PPV'):
    for d in dn:
        have.add(os.path.normcase(os.path.join(dp, d)[4:]))
print('dirs equal:', want == have, len(want), len(have), 'lib entries', len(os.listdir(r'C:\yyy\FC2LIB')))
