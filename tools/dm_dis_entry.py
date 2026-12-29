from capstone import *
b = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg_off = 0x170000
seg_va = 0x370000
code = b[seg_off:seg_off + 0x600]
md = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN)
md.detail = True
for ins in md.disasm(code, seg_va):
    print('%08x  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
    if ins.address > seg_va + 0x300:
        break
