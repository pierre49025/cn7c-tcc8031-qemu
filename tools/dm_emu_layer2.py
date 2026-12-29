import struct
from unicorn import *
from unicorn.arm_const import *

BIN = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_layer2.bin'  # 已解第一层
seg = open(BIN, 'rb').read()
LO = 0x370000
HI = 0x3ab4000
mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
mu.mem_map(LO, HI - LO + 0x1000, UC_PROT_ALL)
mu.mem_write(LO, seg[0:HI - LO])
STACK = 0x05000000
mu.mem_map(STACK, 0x200000, UC_PROT_ALL)
mu.reg_write(UC_ARM_REG_SP, STACK + 0x1F0000)
mu.reg_write(UC_ARM_REG_LR, 0xFFFFFFF0)
mu.reg_write(UC_ARM_REG_CPSR, 0x13)
mu.reg_write(UC_ARM_REG_R0, 0)
mu.reg_write(UC_ARM_REG_R1, 0)

writes = {}


def hook_w(mu_, access, addr, size, value, user):
    key = addr >> 12
    writes.setdefault(key, 0)
    writes[key] += size


def hook_svc(mu_, intno, user):
    r7 = mu_.reg_read(UC_ARM_REG_R7)
    npc = mu_.reg_read(UC_ARM_REG_PC) - 4
    print('  svc r7=%#x @%#x' % (r7, npc))
    mu_.reg_write(UC_ARM_REG_R0, 0)
    mu_.reg_write(UC_ARM_REG_PC, npc + 4)


mu.hook_add(UC_HOOK_MEM_WRITE, hook_w, begin=0x370000, end=0x3ac4000)
mu.hook_add(UC_HOOK_INTR, hook_svc)
err = None
try:
    mu.emu_start(0x370050, 0xFFFFFFF0, count=6000000)
except UcError as ex:
    err = ex
print('结果:', err, 'pc=%#x' % mu.reg_read(UC_ARM_REG_PC))
print('被写过的 4K 页数:', len(writes))
pages = sorted(writes)
print('页范围: %#x .. %#x' % (pages[0] << 12, pages[-1] << 12) if pages else '无')
out = bytes(mu.mem_read(LO, HI - LO))
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\layer2_after.bin', 'wb').write(out)
import math


def ent(d):
    cnt = [0] * 256
    for c in d:
        cnt[c] += 1
    n = len(d)
    return -sum((c / n) * math.log2(c / n) for c in cnt if c)


lo_pg = min(pages) << 12 if pages else 0
hi_pg = (max(pages) + 1) << 12 if pages else 0
if pages:
    sl = out[lo_pg - LO:hi_pg - LO]
    print('被写区域 %#x-%#x 长度 %d 熵 %.3f' % (lo_pg, hi_pg, len(sl), ent(sl)))
