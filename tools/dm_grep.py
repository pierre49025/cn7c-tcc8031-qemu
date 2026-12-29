import sys, collections
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img'
e = Ext4(IMG, 0)

tree = [l.rstrip('\n').split('\t') for l in open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm_tree.tsv', encoding='utf-8')]
files = [(p, int(s), int(i)) for p, s, k, i in tree if k == 'f']

# block -> path
blkmap = {}
for p, s, ino in files:
    try:
        n, exts = e.blocks(ino)
    except Exception:
        continue
    for ee_block, ee_len, start in exts:
        for b in range(start, start + ee_len):
            blkmap[b] = p

pats = [b'carplay', b'CarPlay', b'CARPLAY', b'phoneprojection', b'PhoneProjection',
        b'IAdmeta', b'cryseed', b'CarUp', b'AndroidAuto', b'projected', b'Projected']

B = e.blk
hits = collections.defaultdict(list)
f = open(IMG, 'rb')
off = 0
nblk = 0
while True:
    chunk = f.read(1 << 24)
    if not chunk:
        break
    base_blk = off // B
    for pat in pats:
        st = 0
        while True:
            i = chunk.find(pat, st)
            if i < 0:
                break
            absoff = off + i
            blk = absoff // B
            p = blkmap.get(blk, '?')
            if len(hits[(pat, p)]) < 3:
                hits[(pat, p)].append(absoff % B)
            st = i + 1
    off += len(chunk)
    nblk = base_blk

for (pat, p), offs in sorted(hits.items(), key=lambda kv: (kv[0][0], kv[0][1])):
    print('%-18s %-64s %s' % (pat.decode(), p, [hex(o) for o in offs]))
