import math
from capstone import *

MD = Cs(CS_ARCH_ARM, CS_MODE_ARM)
MD.skipdata = True
init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = init[0x170000:0x170000 + 0x1944000]


def ent(d):
    cnt = [0] * 256
    for c in d:
        cnt[c] += 1
    n = len(d)
    return -sum((c / n) * math.log2(c / n) for c in cnt if c)


print('每 4K 熵（前 40 块）:')
for i in range(40):
    print('  %#06x  %.2f' % (i * 4096, ent(seg[i * 4096:(i + 1) * 4096])))
print()
lines = []
for ins in MD.disasm(seg[0x6d4:0x820], 0x3706d4):
    lines.append('%08x  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
print('\n'.join(lines))
