import math
import struct

from unicorn import *
from unicorn.arm_const import *

BIN = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin'
OUT = r'D:\study\2026-12-25-14-53-34\qemu_work\dm'
b = open(BIN, 'rb').read()
(e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize,
 e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx) = struct.unpack('<HHIIIIIHHHHHH', b[16:52])
segs = []
for k in range(e_phnum):
    t, off, va, pa, fsz, msz, fl, al = struct.unpack('<8I', b[e_phoff + k * 32:e_phoff + k * 32 + 32])
    if t == 1 and fsz:
        segs.append((off, va, fsz))
mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
lo = min(s[1] for s in segs) & ~0xFFF
hi = (max(s[1] + s[2] for s in segs) + 0xFFF) & ~0xFFF
mu.mem_map(lo, hi - lo, UC_PROT_ALL)
for off, va, fsz in segs:
    mu.mem_write(va, b[off:off + fsz])
mu.mem_map(0x05000000, 0x400000, UC_PROT_ALL)
mu.mem_map(0x10000000, 0x10000000, UC_PROT_ALL)
mu.reg_write(UC_ARM_REG_SP, 0x05300000)
mu.reg_write(UC_ARM_REG_LR, 0xFFFFFFF0)
mu.reg_write(UC_ARM_REG_CPSR, 0x13)

heap = [0x10100000]
peak = {'pc': 0, 'n': 0}
inside = {'last': 0}


def hook_svc(mu_, intno, user):
    r7 = mu_.reg_read(UC_ARM_REG_R7)
    npc = mu_.reg_read(UC_ARM_REG_PC) - 4
    if r7 == 0xC0:
        a = heap[0]
        heap[0] = a + (mu_.reg_read(UC_ARM_REG_R1) or 0x1000)
        mu_.reg_write(UC_ARM_REG_R0, a)
    else:
        mu_.reg_write(UC_ARM_REG_R0, 0)
    mu_.reg_write(UC_ARM_REG_PC, npc + 4)


def hook_block(mu_, addr, size, user):
    if addr < 0x370000 or addr >= 0x420000:
        inside['last'] = addr
        print('离开载荷区，进入 %#x' % addr)
        mu_.emu_stop()


mu.hook_add(UC_HOOK_INTR, hook_svc)
mu.hook_add(UC_HOOK_BLOCK, hook_block)
err = None
try:
    mu.emu_start(e_entry, 0xFFFFFFF0, count=40000000)
    err = 'done'
except UcError as ex:
    err = ex
print('停止:', err, 'pc=%#x' % mu.reg_read(UC_ARM_REG_PC))
seg = bytes(mu.mem_read(lo, hi - lo))
open(OUT + r'\snap_exit.bin', 'wb').write(seg)


def ent(x):
    if not x:
        return 0.0
    c = [0] * 256
    for q in x:
        c[q] += 1
    n = len(x)
    return -sum((v / n) * math.log2(v / n) for v in c if v)


for va in (0x370040, 0x370860, 0x371000, 0x380000, 0x400000, 0x40cb18, 0x410000, 0x413000, 0x420000):
    o = va - lo
    print('va %#09x 熵 %.2f 首32=%s' % (va, ent(seg[o:o + 4096]), seg[o:o + 32].hex()))
lows = 0
base = 0x370040 - lo
for i in range(0, 0x1944000, 4096):
    if ent(seg[base + i:base + i + 4096]) < 7.3:
        lows += 1
print('低熵页（<7.3）数量:', lows, '/', 0x1944000 // 4096)
