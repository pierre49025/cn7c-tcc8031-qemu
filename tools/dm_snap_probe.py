import math

P = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\snap_final.bin'
LO = 0x8000
d = open(P, 'rb').read()
print('len', len(d))


def ent(x):
    if not x:
        return 0.0
    c = [0] * 256
    for b in x:
        c[b] += 1
    n = len(x)
    return -sum((v / n) * math.log2(v / n) for v in c if v)


for va in (0x370040, 0x370800, 0x370860, 0x371000, 0x380000, 0x400000, 0x40cb18, 0x410000, 0x413000, 0x420000, 0x440000):
    off = va - LO
    chunk = d[off:off + 4096]
    print('va %#09x 熵 %.2f  首32=%s' % (va, ent(chunk), chunk[:32].hex()))
