import math, collections
b = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = b[0x170000:0x1ab4000]
def H(x):
    c = collections.Counter(x)
    n = len(x)
    return -sum((v / n) * math.log2(v / n) for v in c.values())
print('--- 每 1KB 熵 (0..64KB)')
line = []
for o in range(0, 64 * 1024, 1024):
    line.append('%03x:%.3f' % (o >> 10, H(seg[o:o + 1024])))
for i in range(0, len(line), 8):
    print('  ' + '  '.join(line[i:i + 8]))
# svc 指令计数  (0x?? 0x?? 0x?? 0xef)
print('--- 每 4KB 中 svc(0xef...) 出现次数')
for o in range(0, 64 * 1024, 4096):
    blk = seg[o:o + 4096]
    cnt = sum(1 for k in range(len(blk) - 3) if blk[k + 3] == 0xef)
    print('  0x%05x svc=%d' % (o, cnt))
