import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
BASE = 1048576
e = Ext4(IMG, BASE)
ino = e.lookup('/init.rc')
n, exts = e.blocks(ino)
data = e.read_file(ino)
pos = data.find(b'root shell')
print('当前 "root shell" 逻辑偏移 0x%x' % pos)
blkidx = pos // e.blk
rel = pos % e.blk
# 定位该逻辑块所属 extent
for eb, ln, start in exts:
    if eb <= blkidx < eb + ln:
        blk = start + (blkidx - eb)
        foff = BASE + blk * e.blk + rel
        print('物理 blk=%d off=%d fileoff=0x%x' % (blk, rel, foff))
        with open(IMG, 'r+b') as f:
            f.seek(foff)
            f.write(b'user root ')
        break
e2 = Ext4(IMG, BASE)
d2 = e2.read_file(e2.lookup('/init.rc'))
p = d2.find(b'user root')
print('复核:', d2[p - 6:p + 16])
