import sys, math, collections, struct
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

def ent(b):
    if not b:
        return 0
    c = collections.Counter(b)
    n = len(b)
    return -sum((v / n) * math.log2(v / n) for v in c.values())

custom = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)
stock = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img', 1048576)

di = custom.read_file(custom.lookup('/init'))
si = stock.read_file(stock.lookup('/init'))
print('custom init', len(di), 'stock init', len(si))
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stock', 'wb').write(si)
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_custom2', 'wb').write(di)

segs = [(0, 0x1570f0, 'text+rodata'), (0x1570f0, 0x170000, 'data'), (0x170000, 0x1ab4000, 'big-rw'), (0x1ab4000, len(di), 'tail')]
for a, b, name in segs:
    seg = di[a:b]
    print('%-12s 0x%08x-0x%08x  %8d B  H=%.3f' % (name, a, b, len(seg), ent(seg)))
    print('   head:', seg[:48].hex(' '))

# 与 stock init 对比：stock 的相应区域
print('--- stock init 结构')
phoff = struct.unpack_from('<I', si, 28)[0]
phnum = struct.unpack_from('<H', si, 44)[0]
phentsize = struct.unpack_from('<H', si, 42)[0]
for k in range(phnum):
    o = phoff + k * phentsize
    t, po, pv, pa, pfs, pms, pf, pal = struct.unpack_from('<IIIIIIII', si, o)
    print('  PH%d type=%d off=0x%x filesz=0x%x memsz=0x%x' % (k, t, po, pfs, pms))
