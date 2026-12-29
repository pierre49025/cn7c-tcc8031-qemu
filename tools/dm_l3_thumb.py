"""Third-layer (Thumb-2) loader analysis inside dm/snap_exit.bin."""
import sys, struct, collections
from capstone import *

PATH = r'dm\snap_exit.bin'
BASE = 0x370000
LO = 0x370864
HI = 0x413970

d = open(PATH, 'rb').read()
seg = d[LO - BASE: HI - BASE]
print('region 0x%x..0x%x len=%d' % (LO, HI, len(seg)))

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
md.detail = True

print('--- head (thumb) ---')
for i, ins in enumerate(md.disasm(seg[:0x120], LO)):
    print('0x%x: %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
    if i > 50:
        break

# scan for the decryption-shaped code: mul + eor close together
print('--- mul / eor / svc clusters ---')
insns = list(md.disasm(seg, LO))
print('decoded insns', len(insns))
marks = collections.defaultdict(list)
for ins in insns:
    if ins.mnemonic == 'mul' or ins.mnemonic.startswith('mul'):
        marks['mul'].append(ins.address)
    elif ins.mnemonic in ('eor', 'eors'):
        marks['eor'].append(ins.address)
    elif ins.mnemonic == 'svc':
        marks['svc'].append(ins.address)
    elif ins.mnemonic in ('ldr', 'ldrb', 'ldrh') and '#0x95' in ins.op_str:
        marks['imm95'].append(ins.address)
for k, v in marks.items():
    print(k, len(v), [hex(x) for x in v[:12]])
