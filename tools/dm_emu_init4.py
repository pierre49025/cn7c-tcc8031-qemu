import math
import struct
import sys

from unicorn import *
from unicorn.arm_const import *

BIN = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin'
OUT = r'D:\study\2026-12-25-14-53-34\qemu_work\dm'
BUDGET = int(sys.argv[1]) if len(sys.argv) > 1 else 30000000
STEP = 1000000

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
STACK = 0x05000000
mu.mem_map(STACK, 0x400000, UC_PROT_ALL)
HEAP = 0x10000000
mu.mem_map(HEAP, 0x10000000, UC_PROT_ALL)
mu.reg_write(UC_ARM_REG_SP, STACK + 0x300000)
mu.reg_write(UC_ARM_REG_LR, 0xFFFFFFF0)
mu.reg_write(UC_ARM_REG_CPSR, 0x13)

log = []
heap_ptr = [HEAP + 0x100000]
vm = {}
FILES = {b'/.cryseed': bytes.fromhex('557eac772b4c70ba6f8a2c9b21422d6d'),
         b'/.region': b'CHN\n'}


def rd_str(addr, n=200):
    out = b''
    for i in range(n):
        try:
            c = mu.mem_read(addr + i, 1)[0]
        except UcError:
            break
        if c == 0:
            break
        out += bytes([c])
    return out


def hook_svc(mu_, intno, user):
    r7 = mu_.reg_read(UC_ARM_REG_R7)
    r0 = mu_.reg_read(UC_ARM_REG_R0)
    r1 = mu_.reg_read(UC_ARM_REG_R1)
    r2 = mu_.reg_read(UC_ARM_REG_R2)
    npc = mu_.reg_read(UC_ARM_REG_PC) - 4
    if r7 == 0xC0:  # mmap2
        addr = (heap_ptr[0] + 0xFFF) & ~0xFFF
        heap_ptr[0] = addr + (r1 or 0x1000)
        log.append('mmap2(%#x,prot=%d)->%#x' % (r1, r2, addr))
        mu_.reg_write(UC_ARM_REG_R0, addr)
    elif r7 in (5, 0x26A):
        p = rd_str(r0 if r7 == 5 else r1)
        if p in FILES:
            fd = 200 + len(vm)
            vm[fd] = [p, 0]
            log.append('open(%r)->fd%d' % (p, fd))
            mu_.reg_write(UC_ARM_REG_R0, fd)
        else:
            mu_.reg_write(UC_ARM_REG_R0, 0xFFFFFFFE)
    elif r7 == 3:  # read
        if r0 in vm:
            p, pos = vm[r0]
            d = FILES[p][pos:pos + r2]
            if d:
                mu_.mem_write(r1, d)
            vm[r0][1] += len(d)
            mu_.reg_write(UC_ARM_REG_R0, len(d))
        else:
            mu_.reg_write(UC_ARM_REG_R0, 0xFFFFFFFE)
    elif r7 == 0xF8:
        log.append('exit_group(%d)' % r0)
        mu_.emu_stop()
    else:
        log.append('SC %#x r0=%#x r1=%#x @%#x' % (r7, r0, r1, npc))
        mu_.reg_write(UC_ARM_REG_R0, 0)
    mu_.reg_write(UC_ARM_REG_PC, npc + 4)


mu.hook_add(UC_HOOK_INTR, hook_svc)


def ent(d):
    if not d:
        return 0.0
    cnt = [0] * 256
    for c in d:
        cnt[c] += 1
    n = len(d)
    return -sum((c / n) * math.log2(c / n) for c in cnt if c)


def sample_ent():
    vals = []
    for va in range(0x370040, 0x3ab4000, 0x100000):
        try:
            d = bytes(mu.mem_read(va, 4096))
        except UcError:
            continue
        vals.append((va, ent(d)))
    return vals


done = 0
snaps = 0
err = None
try:
    mu.emu_start(e_entry, 0xFFFFFFF0, count=BUDGET)
    err = '返回/执行完预算'
except UcError as ex:
    err = ex
print('停止原因:', err, 'pc=%#x' % mu.reg_read(UC_ARM_REG_PC))
print('syscall 日志 %d 条，前 25 条:' % len(log))
for l in log[:25]:
    print('  ', l)
s = sample_ent()
low = [(va, e) for va, e in s if e < 7.2]
print('采样页熵低值数量:', len(low), low[:10])
seg = bytes(mu.mem_read(lo, hi - lo))
open(OUT + r'\snap_final.bin', 'wb').write(seg)
print('已导出 snap_final.bin %d 字节' % len(seg))
# 全量统计 0x370040 起的 4K 熵分布
p = seg[0x370040 - lo:]
lowcnt = 0
for i in range(0, min(len(p), 0x1944000), 4096):
    if ent(p[i:i + 4096]) < 7.2:
        lowcnt += 1
print('载荷区低熵 4K 页数: %d / %d' % (lowcnt, 0x1944000 // 4096))
