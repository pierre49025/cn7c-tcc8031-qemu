from capstone import *

MD = Cs(CS_ARCH_ARM, CS_MODE_ARM)
MD.skipdata = True
init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = init[0x170000:]
lines = []
for ins in MD.disasm(seg[0x8:0x900], 0x370008):
    lines.append('%08x  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\dis_stub2.txt', 'w', encoding='utf-8').write('\n'.join(lines))
print('\n'.join(lines[:150]))
print('... 共 %d 行' % len(lines))
