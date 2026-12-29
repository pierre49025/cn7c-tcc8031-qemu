"""Linear Thumb-2 sweep of the layer-3 blob; find mul/eor decrypt loops."""
from capstone import *

PATH = r'dm\snap_exit.bin'
BASE = 0x370000
LO = 0x370864
HI = 0x413970

d = open(PATH, 'rb').read()
seg = d[LO - BASE:HI - BASE]

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
md.detail = False

insns = []
off = 0
while off < len(seg):
    got = False
    for ins in md.disasm(seg[off:off + 16], LO + off):
        insns.append((ins.address, ins.mnemonic, ins.op_str))
        off += ins.size
        got = True
        break
    if not got:
        off += 2

print('total insns', len(insns))
idx = {a: i for i, (a, m, o) in enumerate(insns)}

# find code regions with mul
cands = [i for i, (a, m, o) in enumerate(insns) if m.startswith('mul')]
print('mul count', len(cands))
shown = 0
for i in cands:
    a = insns[i][0]
    win = insns[max(0, i - 14):i + 10]
    txt = ' | '.join('%s %s' % (m, o) for _, m, o in win)
    if 'eor' in txt:
        print('--- around 0x%x' % a)
        for aa, m, o in win:
            print('  0x%x: %-8s %s' % (aa, m, o))
        shown += 1
        if shown >= 6:
            break
print('shown', shown)
open(r'dm\dis_layer3_thumb.txt', 'w', encoding='utf-8').write(
    '\n'.join('0x%x: %-8s %s' % t for t in insns))
print('wrote dm\\dis_layer3_thumb.txt')
