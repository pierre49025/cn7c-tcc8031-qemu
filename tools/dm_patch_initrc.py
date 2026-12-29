import sys, os
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
BASE = 1048576
e = Ext4(IMG, BASE)
ino = e.lookup('/init.rc')
n, exts = e.blocks(ino)
data = e.read_file(ino)
needle = b'user shell'
pos = data.find(needle)
print('init.rc 中 "user shell" 逻辑偏移 = 0x%x' % pos)
# 逻辑偏移 -> 物理块
logical = 0
hit = None
for eb, ln, start in exts:
    span = ln * e.blk
    if logical <= pos < logical + span:
        rel = pos - logical
        blk = start + rel // e.blk
        off_in_blk = rel % e.blk
        hit = (blk, off_in_blk)
        break
    logical += span
print('物理块=%d 块内偏移=%d  文件偏移=0x%x' % (hit[0], hit[1], BASE + hit[0] * e.blk + hit[1]))
old = data[pos:pos + 10]
print('原字节 %r' % old)
new = b'root      '[:10]
assert len(new) == 10
if old != b'user shell':
    print('意外内容，放弃')
    sys.exit(1)
with open(IMG, 'r+b') as f:
    f.seek(BASE + hit[0] * e.blk + hit[1])
    f.write(b'root ' + old[5:])   # 10 字节: "user root " (shell->root+空格)
print('已写入: user root ')
# 复核
e2 = Ext4(IMG, BASE)
d2 = e2.read_file(e2.lookup('/init.rc'))
p2 = d2.find(b'user root')
print('复核:', d2[p2:p2 + 12])
