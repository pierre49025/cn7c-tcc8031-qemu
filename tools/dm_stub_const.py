import struct

init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = init[0x170000:]


def w(va):
    return struct.unpack_from('<I', seg, va - 0x370000)[0]


for va in (0x370844, 0x370848, 0x37084c, 0x370850, 0x370854, 0x370858, 0x37085c):
    print('  [%#x] = %#010x' % (va, w(va)))

c844 = w(0x370844)
c848 = w(0x370848)
c84c = w(0x37084c)
c850 = w(0x370850)
r2 = 0x3707ac + c844
r2 = (r2 + 0x10) & 0xffffffff
r1 = (0x3707b4 + c848) & 0xffffffff
r1_end = (r2 - r1) & 0xffffffff
ip = (0x3707c4 + c84c) & 0xffffffff
print('decrypt 区起点 r2 = %#x' % r2)
print('终点? r1 = %#x, 长度 r1(r2-r1) = %#x' % (r1, r1_end))
print('ip = %#x' % ip)
print('seed r0 = %#x' % c850)
print('C1 = [0x3707d0] = %#x  C2 = [0x3707d4] = %#x' % (w(0x3707d0), w(0x3707d4)))
