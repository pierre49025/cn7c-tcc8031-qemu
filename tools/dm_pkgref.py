import sys, collections
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img'
e = Ext4(IMG, 0)
tree = [l.rstrip('\n').split('\t') for l in open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm_tree.tsv', encoding='utf-8')]
blk = {}
for p, s, k, i in tree:
    if k != 'f':
        continue
    try:
        n, exts = e.blocks(int(i))
    except Exception:
        continue
    for a, l, st in exts:
        for b in range(st, st + l):
            blk[b] = p

pats = [b'com.humaxdigital.carplay', b'com.humaxdigital.androidauto', b'com.humaxdigital.projected']
B = e.blk
f = open(IMG, 'rb')
off = 0
hits = collections.defaultdict(int)
ctxs = collections.defaultdict(list)
while True:
    c = f.read(1 << 24)
    if not c:
        break
    for pat in pats:
        st2 = 0
        while True:
            i2 = c.find(pat, st2)
            if i2 < 0:
                break
            p = blk.get((off + i2) // B, '?')
            hits[(pat.decode(), p)] += 1
            if len(ctxs[(pat.decode(), p)]) < 3:
                chunk = c[max(0, i2 - 60):i2 + 100]
                txt = ' '.join(''.join(ch if 32 <= ord(ch) < 127 else ' ' for ch in chunk.decode('latin-1')).split())
                ctxs[(pat.decode(), p)].append(txt[:180])
            st2 = i2 + 1
    off += len(c)

for (pat, p), n in sorted(hits.items()):
    print('%-32s %-64s %d' % (pat, p, n))
    for t in ctxs[(pat, p)]:
        print('      ', t)
