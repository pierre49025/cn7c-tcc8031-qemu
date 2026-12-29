"""Disassemble the third-layer loader (0x370864..0x413970) inside layer2_after.bin."""
import sys, struct
from capstone import *

PATH = r'dm\layer2_after.bin'
BASE = 0x370000
LO = 0x370864
HI = 0x413970

data = open(PATH, 'rb').read()
seg = data[LO - BASE: HI - BASE]
print('region 0x%x..0x%x len=%d' % (LO, HI, len(seg)))

md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
md.detail = True

# 1) straight-line disassembly for the first 200 insns
print('--- head ---')
n = 0
for ins in md.disasm(seg[:0x400], LO):
    print('0x%x: %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
    n += 1
    if n > 90:
        break

# 2) look for scaled-index loads (table lookups) and cacheflush/system calls
print('--- table lookups / svc ---')
hits = []
for ins in md.disasm(seg, LO):
    if ins.mnemonic == 'svc':
        hits.append((ins.address, 'svc ' + ins.op_str))
    elif ins.mnemonic in ('ldr', 'ldrh', 'ldrb') and ', lsl #2]' in ins.op_str:
        hits.append((ins.address, ins.mnemonic + ' ' + ins.op_str))
for a, t in hits[:40]:
    print('0x%x: %s' % (a, t))
print('total hits', len(hits))
