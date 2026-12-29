import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
BASE = 1048576
e = Ext4(IMG, BASE)
ino = e.lookup('/init.rc')
n, exts = e.blocks(ino)
print('/init.rc inode', ino, 'size', n['size'], 'extents', exts)
data = e.read_file(ino)
for k in (b'user shell', b'user root', b'root shell'):
    p = data.find(k)
    print('  含 %-12r -> %s' % (k, hex(p) if p >= 0 else '无'))
# 逻辑 0x71af 的真实物理位置
pos = 0x71af
for eb, ln, start in exts:
    span = ln * e.blk
    if eb * e.blk <= pos < eb * e.blk + span:
        rel = pos - eb * e.blk
        print('  正确物理: blk=%d off=%d fileoff=0x%x' % (start + rel // e.blk, rel % e.blk, BASE + (start + rel // e.blk) * e.blk + rel % e.blk))
        break
# 当前 0x83081af 内容
with open(IMG, 'rb') as f:
    f.seek(0x83081af - 8)
    print('  写点附近 32B:', f.read(32))
# 谁拥有 block 33288
tree = [l.rstrip('\n').split('\t') for l in open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm_tree.tsv', encoding='utf-8')]
files = [(p, int(s), int(i)) for p, s, k, i in tree if k == 'f']
own = []
for p, s, i2 in files:
    try:
        nn, ex = e.blocks(i2)
    except Exception:
        continue
    for eb, ln, st in ex:
        if st <= 33288 < st + ln:
            own.append((p, st, ln))
            break
print('  block 33288 归属:', own[:3])
