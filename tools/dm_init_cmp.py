import sys, math, collections
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

s1 = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_stage1.img', 0)
c3 = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)
i1 = s1.read_file(s1.lookup('/init'))
i3 = c3.read_file(c3.lookup('/init'))
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage1.bin', 'wb').write(i1)
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'wb').write(i3)
print('stage1 init', len(i1), ' stage3 init', len(i3))
n = min(len(i1), len(i3))
same = i1[:n] == i3[:n]
print('prefix identical:', same)
if not same:
    for k in range(n):
        if i1[k] != i3[k]:
            print('first diff at', hex(k))
            break
else:
    print('stage1 is a prefix of stage3:', i3[:len(i1)] == i1)


def ent(b):
    c = collections.Counter(b)
    n2 = len(b)
    return -sum((v / n2) * math.log2(v / n2) for v in c.values())

print('--- stage3 init 1MB 窗口熵')
W = 1 << 20
for o in range(0, len(i3), W):
    seg = i3[o:o + W]
    printable = sum(1 for x in seg if 32 <= x < 127) / len(seg)
    print('  0x%08x  H=%.3f  printable=%.2f' % (o, ent(seg), printable))
