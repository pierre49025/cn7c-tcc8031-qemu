from capstone import *
b = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg_off = 0x170000
seg_va = 0x370000
start = 0x370008
off = seg_off + (start - seg_va)
code = b[off:off + 0x1400]
md = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN)
n = 0
for ins in md.disasm(code, start):
    print('%08x  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
    n += 1
    if n > 200:
        break
