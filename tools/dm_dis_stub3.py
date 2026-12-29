import struct
import sys
from capstone import *

MD = Cs(CS_ARCH_ARM, CS_MODE_ARM)
MD.detail = False

init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
buf = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\emu_mmap_10100000_a3990.bin', 'rb').read()


def dis(tag, data, va, n=0x600, out=None):
    print('==== %s (va=%#x, %d 字节)' % (tag, va, n))
    lines = []
    for ins in MD.disasm(data[:n], va):
        lines.append('  %08x  %-8s %s' % (ins.address, ins.mnemonic, ins.op_str))
    txt = '\n'.join(lines)
    print(txt)
    if out:
        open(out, 'w', encoding='utf-8').write(txt)


dis('init 段首 stub', init[0x170000:0x170000 + 0x800], 0x370000, 0x800,
    r'D:\study\2026-12-25-14-53-34\qemu_work\dm\dis_stub.txt')
dis('670KB 缓冲头部', buf, 0x10100000, 0x600,
    r'D:\study\2026-12-25-14-53-34\qemu_work\dm\dis_buf.txt')
