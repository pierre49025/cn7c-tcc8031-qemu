import sys, math, collections
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img', 2148532224)
ino = e.lookup('/.custom/.config')
d = e.read_file(ino)
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\data_custom_config.bin', 'wb').write(d)
print('size', len(d))
print('head 64:', d[:64].hex(' '))

def H(x):
    c = collections.Counter(x)
    n = len(x)
    return -sum((v / n) * math.log2(v / n) for v in c.values())
print('--- 每 256KB 熵')
for o in range(0, len(d), 256 * 1024):
    seg = d[o:o + 256 * 1024]
    pr = sum(1 for x in seg if 32 <= x < 127) / len(seg)
    print('  0x%07x H=%.3f printable=%.2f %s' % (o, H(seg), pr, seg[:12].hex(' ')))
print('--- 可打印串 >=8')
import re
n = 0
for m in re.finditer(rb'[ -~]{8,}', d):
    print('  0x%07x %s' % (m.start(), m.group()[:100].decode('ascii', 'replace')))
    n += 1
    if n > 60:
        break
print('串数量统计完成', n)
print('--- dalvik-cache/arm')
for nm, i in sorted({k: v for k, v in e.listdir(e.lookup('/dalvik-cache/arm')).items() if k not in ('.', '..')}.items()):
    st = e.inode(i)
    print('  %-80s %10d' % (nm, st['size']))
