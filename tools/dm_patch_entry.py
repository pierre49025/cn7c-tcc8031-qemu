import struct
import sys

sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
BASE = 1048576
target = sys.argv[1] if len(sys.argv) > 1 else 'bypass'   # bypass | restore

e = Ext4(IMG, BASE)
ino = e.lookup('/init')
n, exts = e.blocks(ino)
print('/init inode=%d size=%d extents=%s' % (ino, n['size'], exts))
d = e.read_file(ino)
cur, = struct.unpack_from('<I', d, 0x18)
print('当前 e_entry = %#x' % cur)

new = 0x9e6c if target == 'bypass' else 0x370000


# 逻辑偏移 0x18 -> 物理
def patch(logical, data):
    for eb, ln, st in exts:
        if eb * 4096 <= logical < (eb + ln) * 4096:
            rel = logical - eb * 4096
            blk = st + (logical // 4096 - eb)
            off = BASE + blk * 4096 + rel
            with open(IMG, 'r+b') as f:
                f.seek(off)
                f.write(data)
            print('  写入逻辑 0x%x -> 文件 0x%x : %s' % (logical, off, data.hex()))
            return True
    return False


patch(0x18, struct.pack('<I', new))
e2 = Ext4(IMG, BASE)
d2 = e2.read_file(e2.lookup('/init'))
print('新 e_entry = %#x (期望 %#x)' % (struct.unpack_from('<I', d2, 0x18)[0], new))
