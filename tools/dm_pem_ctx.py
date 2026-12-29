import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_custom.img'
e = Ext4(IMG, 0)
tree = [l.rstrip('\n').split('\t') for l in open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_tree.tsv', encoding='utf-8')]
files = [(p, int(s), int(i)) for p, s, k, i in tree if k == 'f']
blkmap = {}
for p, s, ino in files:
    try:
        n, exts = e.blocks(ino)
    except Exception:
        continue
    for eb, ln, start in exts:
        for b in range(start, start + ln):
            blkmap[b] = p

f = open(IMG, 'rb')
for target in (0x1aff904, 0x952d904, 0xabcc0b6, 0x967b92, 0xeb280e):
    f.seek(target - 160)
    data = f.read(640)
    blk = target // e.blk
    print('=== vendor 0x%x  文件=%s' % (target, blkmap.get(blk, '?')))
    txt = data.decode('latin-1')
    print('   ' + txt.replace('\x00', '.').replace('\n', '\\n')[:600])
