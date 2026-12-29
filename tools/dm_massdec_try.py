import math
import struct

init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = bytearray(init[0x170000:0x170000 + 0x1944000])


def ent(d):
    cnt = [0] * 256
    for c in d:
        cnt[c] += 1
    n = len(d)
    return -sum((c / n) * math.log2(c / n) for c in cnt if c)


def decrypt(buf, state, c1, c2, start=0, end=None):
    end = len(buf) if end is None else end
    i = start
    while i + 4 <= end:
        wv = struct.unpack_from('<I', buf, i)[0]
        r3 = ((wv | 1) + 0x95) & 0xffffffff
        r4 = (state + c1) & 0xffffffff
        r3 = (r4 * r3) & 0xffffffff
        r5 = (state + c2) & 0xffffffff
        struct.pack_into('<I', buf, i, r5 ^ wv)
        state = (r3 ^ (r3 >> 17)) & 0xffffffff
        i += 4
    return state


variants = [
    ('C1=0xb3596479 C2=0x84b54c1d seed=0xf8761dc1', 0xf8761dc1, 0xb3596479, 0x84b54c1d),
    ('C1=0xb3596479 C2=0x84b54c1d seed=0x0', 0x0, 0xb3596479, 0x84b54c1d),
]
for name, seed, c1, c2 in variants:
    b = bytearray(seg)
    decrypt(b, seed, c1, c2, 0x6d4, len(b))
    print('== %s' % name)
    print('   整体熵 %.3f' % ent(b))
    print('   首 4K 熵 %.2f  0x700 起 64K 熵 %.2f' % (ent(b[:4096]), ent(b[0x700:0x700 + 65536])))
    print('   魔数: dex=%d elf=%d zip=%d' % (b.count(b'dex\n035'), b.count(b'\x7fELF'), b.count(b'PK\x03\x04')))
