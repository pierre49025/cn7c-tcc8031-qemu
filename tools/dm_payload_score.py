#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修正打分：统计真指令覆盖（排除 .byte 伪指令）"""
import struct
from capstone import *

INIT = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\init_real.bin"
init = open(INIT, "rb").read()
L3P = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\layer3_plain.bin"
l3 = open(L3P, "rb").read()
PAY, PAY_END = 0x213970, 0x1AB4000
SEED, C1, C2 = 0xF8761DC1, 0xB3596479, 0x84B54C1D

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
md.skipdata = True   # 让 .byte 保留，便于统计


def real_code_ratio(buf):
    n_real = 0
    n_all = 0
    for ins in md.disasm(buf, 0x1000):
        n_all += ins.size
        if ins.mnemonic != ".byte":
            n_real += ins.size
    return n_real / max(1, len(buf))


def chain_xor(data, state):
    b = bytearray(data)
    st = state & 0xFFFFFFFF
    for off in range(0, len(b) & ~3, 4):
        w = struct.unpack_from("<I", b, off)[0]
        r3 = (((w | 1) + 0x95) & 0xFFFFFFFF)
        r3 = (((st + C1) & 0xFFFFFFFF) * r3) & 0xFFFFFFFF
        struct.pack_into("<I", b, off, ((st + C2) & 0xFFFFFFFF) ^ w)
        st = (r3 ^ (r3 >> 17)) & 0xFFFFFFFF
    return bytes(b)


print("控制组：已知真代码 layer3_plain 前 8KB  real_ratio=%.3f" % real_code_ratio(l3[:8192]))
print("控制组：原厂 init 代码段前 8KB     real_ratio=%.3f" % real_code_ratio(init[0x1000:0x3000]))
print("目标：密文原样 前 8KB            real_ratio=%.3f" % real_code_ratio(init[PAY:PAY + 8192]))

import hashlib
for name, st in [("SEED", SEED), ("0", 0)]:
    out = chain_xor(init[PAY:PAY + 8192], st)
    print("解密后(%s) 前 8KB real_ratio=%.3f head=%s" % (name, real_code_ratio(out), out[:16].hex()))
