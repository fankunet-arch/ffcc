# Content multiset of all files under the given roots: (size, blake2b(first 1 MiB + middle 64 KiB + last 1 MiB)).
# usage: snapshot.py OUT.json ROOT [ROOT...]
import hashlib, json, os, sys
EDGE = 1 << 20
out, roots = sys.argv[1], sys.argv[2:]
rows = []
for root in roots:
    for dp, dn, fn in os.walk('\\\\?\\' + root):
        for f in fn:
            p = os.path.join(dp, f)
            try:
                size = os.path.getsize(p)
                h = hashlib.blake2b(digest_size=16)
                with open(p, 'rb') as fh:
                    h.update(fh.read(EDGE))
                    if size > 2 * EDGE:
                        fh.seek(size // 2 - 32768)
                        h.update(fh.read(65536))
                        fh.seek(size - EDGE)
                        h.update(fh.read(EDGE))
                    elif size > EDGE:
                        h.update(fh.read())
                rows.append([p[4:], size, h.hexdigest()])
            except OSError as e:
                rows.append([p[4:], -1, 'ERR ' + str(e)])
json.dump(rows, open(out, 'w', encoding='utf-8'), ensure_ascii=False)
print(len(rows), 'files')
