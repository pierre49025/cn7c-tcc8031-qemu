import struct, sys, os
from unicorn import *
from unicorn.arm_const import *

BIN = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin'
b = open(BIN, 'rb').read()
BASE_VA = 0x8000           # PH0 vaddr
MAP_END = 0x420000         # 覆盖到 PH3 (0x3ab4000+0x1000)
STACK = 0x05000000
STACK_SZ = 0x200000
HEAP = 0x10000000
PAGE = 0x1000

mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
mu.mem_map(0x8000, 0x3B00000, UC_PROT_ALL)
mu.mem_write(BASE_VA, b[:0x1ab5000])     # 直接按 ELF 文件偏移=虚拟地址-0x8000 灌入（PH0/PH1 段）
mu.mem_map(STACK, STACK_SZ, UC_PROT_ALL)
mu.mem_map(HEAP, 0x4000000, UC_PROT_ALL)
mu.reg_write(UC_ARM_REG_SP, STACK + STACK_SZ - 0x1000)
mu.reg_write(UC_ARM_REG_LR, 0xFFFFFFF0)
mu.reg_write(UC_ARM_REG_CPSR, 0x13)

log = []
vm = {}
next_fd = [10]
heap_ptr = [HEAP + 0x100000]

seed = bytes.fromhex('557eac772b4c70ba6f8a2c9b21422d6d')
VFS = {b'/.cryseed': seed, b'/.region': b'CHN\n'}
WRITES = []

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

def hook_svc(mu, intno, user):
    r7 = mu.reg_read(UC_ARM_REG_R7)
    r0 = mu.reg_read(UC_ARM_REG_R0)
    r1 = mu.reg_read(UC_ARM_REG_R1)
    r2 = mu.reg_read(UC_ARM_REG_R2)
    r3 = mu.reg_read(UC_ARM_REG_R3)
    npc = mu.reg_read(UC_ARM_REG_PC) - 4
    if r7 == 0xC0:      # mmap2
        addr = heap_ptr[0]
        heap_ptr[0] = (heap_ptr[0] + r1 + 0xFFFF) & ~0xFFF
        log.append('mmap2(addr=%#x,len=%#x,prot=%d,flags=%#x,fd=%d,off=%#x)->%#x @%#x' % (r0, r1, r2, r3, mu.reg_read(UC_ARM_REG_R4), mu.reg_read(UC_ARM_REG_R5), addr, npc))
        mu.reg_write(UC_ARM_REG_R0, addr)
    elif r7 == 5 or r7 == 0x26A:   # open / openat
        if r7 == 5:
            path = rd_str(r0)
            flags = r1
        else:
            path = rd_str(r1)
            flags = r2
        log.append('open(%s, %#x) @%#x' % (path, flags, npc))
        if path in VFS:
            fd = next_fd[0]
            next_fd[0] += 1
            vm[fd] = [path, 0]
            mu.reg_write(UC_ARM_REG_R0, fd)
        else:
            mu.reg_write(UC_ARM_REG_R0, 0xFFFFFFFE)  # -2 ENOENT
    elif r7 == 3:       # read
        fd = r0
        if fd in vm:
            name, pos = vm[fd]
            data = VFS[name][pos:pos + r2]
            mu.mem_write(r1, data)
            vm[fd][1] += len(data)
            mu.reg_write(UC_ARM_REG_R0, len(data))
        else:
            mu.reg_write(UC_ARM_REG_R0, 0xFFFFFFFE)
    elif r7 == 4:       # write
        data = bytes(mu.mem_read(r1, min(r2, 4096)))
        WRITES.append((npc, r0, data[:120]))
        mu.reg_write(UC_ARM_REG_R0, r2)
    elif r7 == 0x7D:    # mprotect
        mu.reg_write(UC_ARM_REG_R0, 0)
    elif r7 == 0x5B:    # munmap
        mu.reg_write(UC_ARM_REG_R0, 0)
    elif r7 == 0x14:    # getpid
        mu.reg_write(UC_ARM_REG_R0, 1)
    elif r7 == 0xF8:    # exit_group
        log.append('exit_group(%d)' % r0)
        mu.emu_stop()
    else:
        log.append('SC %#x r0=%#x r1=%#x r2=%#x @%#x' % (r7, r0, r1, r2, npc))
        mu.reg_write(UC_ARM_REG_R0, 0)
    # 跳过 svc 指令
    mu.reg_write(UC_ARM_REG_PC, npc + 4)

mu.hook_add(UC_HOOK_INTR, hook_svc)
try:
    mu.emu_start(0x370000, 0xFFFFFFF0, count=3000000)
except UcError as ex:
    log.append('EMU ERROR %s pc=%#x lr=%#x' % (ex, mu.reg_read(UC_ARM_REG_PC), mu.reg_read(UC_ARM_REG_LR)))
print('--- 日志 前 60 条')
for l in log[:60]:
    print(' ', l)
print('--- 文件写 前 20 条')
for w in WRITES[:20]:
    print('  @%#x fd=%d %r' % (w[0], w[1], w[2]))
print('总日志', len(log), '写', len(WRITES), '最终 pc=%#x' % mu.reg_read(UC_ARM_REG_PC))
