import struct
import sys
from unicorn import *
from unicorn.arm_const import *

BIN = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin'
OUTDIR = r'D:\study\2026-12-25-14-53-34\qemu_work\dm'
MAX_INS = int(sys.argv[1]) if len(sys.argv) > 1 else 20000000

b = open(BIN, 'rb').read()
(e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize,
 e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx) = struct.unpack('<HHIIIIIHHHHHH', b[16:52])
print('entry=%#x phnum=%d' % (e_entry, e_phnum))
segs = []
for k in range(e_phnum):
    t, off, va, pa, fsz, msz, fl, al = struct.unpack('<8I', b[e_phoff + k * 32:e_phoff + k * 32 + 32])
    if t == 1 and fsz:
        segs.append((off, va, fsz))
        print('  LOAD off=%#x va=%#x fsz=%#x flags=%d' % (off, va, fsz, fl))

mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
lo = min(s[1] for s in segs) & ~0xFFF
hi = max(s[1] + s[2] for s in segs)
hi = (hi + 0xFFF) & ~0xFFF
mu.mem_map(lo, hi - lo, UC_PROT_ALL)
for off, va, fsz in segs:
    mu.mem_write(va, b[off:off + fsz])
STACK, STACK_SZ = 0x05000000, 0x400000
HEAP = 0x10000000
mu.mem_map(STACK, STACK_SZ, UC_PROT_ALL)
mu.mem_map(HEAP, 0x8000000, UC_PROT_ALL)
mu.reg_write(UC_ARM_REG_SP, STACK + STACK_SZ - 0x1000)
mu.reg_write(UC_ARM_REG_LR, 0xFFFFFFF0)
mu.reg_write(UC_ARM_REG_CPSR, 0x13)

log = []
seed = bytes.fromhex('557eac772b4c70ba6f8a2c9b21422d6d')
VFS = {b'/.cryseed': seed, b'/.region': b'CHN\n', b'/data/.custom/.config': b'\x00' * 4096}
vm, next_fd, heap_ptr = {}, [10], [HEAP + 0x100000]
mmaps = []


def rd_str(addr, n=256):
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
    r0 = mu_.reg_read(UC_ARM_REG_R0); r1 = mu_.reg_read(UC_ARM_REG_R1)
    r2 = mu_.reg_read(UC_ARM_REG_R2); r3 = mu_.reg_read(UC_ARM_REG_R3)
    npc = mu_.reg_read(UC_ARM_REG_PC) - 4
    if r7 == 0xC0:
        addr = (heap_ptr[0] + 0xFFF) & ~0xFFF
        need = (r1 or 0x1000)
        heap_ptr[0] = addr + need
        mmaps.append((addr, need, r2, r3))
        log.append('mmap2(len=%#x,prot=%d,flags=%#x)->%#x' % (need, r2, r3, addr))
        mu_.reg_write(UC_ARM_REG_R0, addr)
    elif r7 in (5, 0x26A):
        path = rd_str(r0 if r7 == 5 else r1)
        log.append('open(%r)' % path)
        if path in VFS:
            fd = next_fd[0]; next_fd[0] += 1; vm[fd] = [path, 0]
            mu_.reg_write(UC_ARM_REG_R0, fd)
        else:
            mu_.reg_write(UC_ARM_REG_R0, 0xFFFFFFFE)
    elif r7 == 3:
        fd = r0
        if fd in vm:
            name, pos = vm[fd]; data = VFS[name][pos:pos + r2]
            mu_.mem_write(r1, data); vm[fd][1] += len(data)
            mu_.reg_write(UC_ARM_REG_R0, len(data))
        else:
            mu_.reg_write(UC_ARM_REG_R0, 0xFFFFFFFE)
    elif r7 == 4:
        mu_.reg_write(UC_ARM_REG_R0, r2)
    elif r7 == 0xF8:
        log.append('exit_group(%d)' % r0); mu_.emu_stop()
    elif r7 == 0x14:
        mu_.reg_write(UC_ARM_REG_R0, 1)
    else:
        log.append('SC r7=%#x r0=%#x r1=%#x r2=%#x @%#x' % (r7, r0, r1, r2, npc))
        mu_.reg_write(UC_ARM_REG_R0, 0)
    mu_.reg_write(UC_ARM_REG_PC, npc + 4)


blocks = []


def hook_block(mu_, addr, size, user):
    if addr < 0x390000:
        if not blocks or blocks[-1] != addr:
            blocks.append(addr)


mu.hook_add(UC_HOOK_BLOCK, hook_block)
mu.hook_add(UC_HOOK_INTR, hook_svc)
err = None
try:
    mu.emu_start(e_entry, 0xFFFFFFF0, count=MAX_INS)
except UcError as ex:
    err = ex
print('--- 日志(前40)')
for l in log[:40]:
    print(' ', l)
print('--- 返回/异常:', err, 'pc=%#x' % mu.reg_read(UC_ARM_REG_PC))
print('--- 段内 block 轨迹(前40):', [hex(x) for x in blocks[:40]])
print('--- 段内 block 轨迹(后20):', [hex(x) for x in blocks[-20:]])
print('--- mmap 列表:', [('0x%x' % a, n) for a, n, p, f in mmaps][:10])

# 导出：整个段 + 匿名缓冲
segbytes = bytes(mu.mem_read(lo, min(hi - lo, 0x2000000)))
open(OUTDIR + r'\emu_seg_after.bin', 'wb').write(segbytes)
print('段导出 %d 字节' % len(segbytes))
for addr, need, prot, fl in mmaps:
    try:
        d = bytes(mu.mem_read(addr, need))
    except UcError:
        continue
    fn = OUTDIR + r'\emu_mmap_%08x_%x.bin' % (addr, need)
    open(fn, 'wb').write(d)
    nz = sum(1 for c in d[:65536] if c)
    print('  缓冲导出 %s (%d 字节, 首64K非零 %d)' % (fn, len(d), nz))
