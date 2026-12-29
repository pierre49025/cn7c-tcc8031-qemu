import struct
from capstone import *

init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = bytearray(init[0x170000:])

START, LEN = 0x370040 - 0x370000, 0x694
SEED = 0xf8761dc1
C1 = 0xb3596479
C2 = 0x84b54c1d

state = SEED
i = START
end = START + LEN
buf = bytearray(seg[i:end])
while i + 4 <= end:
    off = i - START
    wv = struct.unpack_from('<I', buf, off)[0]
    r3 = ((wv | 1) + 0x95) & 0xffffffff
    r4 = (state + C1) & 0xffffffff
    r3 = (r4 * r3) & 0xffffffff
    r5 = (state + C2) & 0xffffffff
    out = r5 ^ wv
    struct.pack_into('<I', buf, off, out)
    state = (r3 ^ (r3 >> 17)) & 0xffffffff
    i += 4

print('解出前 32 字节:', buf[:32].hex())
seg[START:end] = buf
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_layer2.bin', 'wb').write(seg)

MD = Cs(CS_ARCH_ARM, CS_MODE_ARM)
MD.skipdata = True
lines = []
for ins in MD.disasm(bytes(buf), 0x370040):
    lines.append('%08x  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\dis_layer2.txt', 'w', encoding='utf-8').write('\n'.join(lines))
print('\n'.join(lines[:120]))
print('... 共 %d 行' % len(lines))
