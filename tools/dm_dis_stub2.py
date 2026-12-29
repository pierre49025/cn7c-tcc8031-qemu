from capstone import *
b = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg_off, seg_va = 0x170000, 0x370000
def dis(va, ln=0x200, label=''):
    off = seg_off + (va - seg_va)
    code = b[off:off + ln]
    print('---- %s 0x%x' % (label, va))
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    n = 0
    for ins in md.disasm(code, va):
        print('%08x  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
        n += 1
        if n > 60:
            break
dis(0x3706d4, 0x300, 'called function')
off = seg_off + 0x40
print('hex 0x370040..0x3700a0:', b[off:off + 0x60].hex(' '))
