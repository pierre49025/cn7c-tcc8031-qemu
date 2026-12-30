#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对 /init 里那 25.8 MB 区域做排除式解密：用已知的链式 XOR 变体 + 各种初值，
用 capstone 反汇编覆盖率打分，判断到底是密文还是随机填充。"""
import struct, hashlib, itertools
from capstone import *

INIT = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\init_real.bin"
init = open(INIT, "rb").read()
PAY = 0x213970          # 文件偏移 = 0x413970(VA) - 0x200000
PAY_END = 0x1AB4000
SEED = 0xF8761DC1
C1 = 0xB3596479
C2 = 0x84B54C1D
CRY = bytes.fromhex("557eac772b4c70ba6f8a2c9b21422d6d")

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
md.skipdata = True


def chain_xor(data, state, c1=C1, c2=C2):
    """返回解密结果；state 每处理一个 32bit 字推进一次"""
    b = bytearray(data)
    n = len(b) & ~3
    st = state & 0xFFFFFFFF
    for off in range(0, n, 4):
        w = struct.unpack_from("<I", b, off)[0]
        r3 = (((w | 1) + 0x95) & 0xFFFFFFFF)
        r4 = (st + c1) & 0xFFFFFFFF
        r3 = (r4 * r3) & 0xFFFFFFFF
        r5 = (st + c2) & 0xFFFFFFFF
        struct.pack_into("<I", b, off, r5 ^ w)
        st = (r3 ^ (r3 >> 17)) & 0xFFFFFFFF
    return bytes(b)


def score(buf, base_va=0):
    """反汇编覆盖字节数 / 总字节数"""
    total = 0
    for ins in md.disasm(buf, base_va):
        total += ins.size
    return total / max(1, len(buf))


def entropy(b):
    from collections import Counter
    c = Counter(b)
    import math
    n = len(b)
    return -sum((v / n) * math.log2(v / n) for v in c.values())


TAIL = init[PAY:PAY_END]
print("payload region: file 0x%X..0x%X  len=%d (0x%X)" % (PAY, PAY_END, len(TAIL), len(TAIL)))

# 参考：原始密文 / 原厂 init 正常代码 的分值
sample = TAIL[:8192]
print("raw ciphertext: entropy=%.4f thumb_score=%.3f" % (entropy(sample), score(sample, 0x1000)))

cases = {
    "SEED": SEED,
    "0": 0,
    "cry[0:4]": struct.unpack("<I", CRY[:4])[0],
    "cry[4:8]": struct.unpack("<I", CRY[4:8])[0],
    "cry[8:12]": struct.unpack("<I", CRY[8:12])[0],
    "cry[12:16]": struct.unpack("<I", CRY[12:16])[0],
    "SEED^C1": SEED ^ C1,
    "~SEED": (~SEED) & 0xFFFFFFFF,
    "SEED+cry0": (SEED + struct.unpack("<I", CRY[:4])[0]) & 0xFFFFFFFF,
}
print("\n%-12s %-10s %-8s %s" % ("case", "entropy", "thumb", "head16"))
for name, st in cases.items():
    out = chain_xor(sample, st)
    print("%-12s %-10.4f %-8.3f %s" % (name, entropy(out), score(out, 0x1000), out[:16].hex()))

# 逐页假设：page i 用 state=f(i)
print("\n-- per-page state hypotheses (page0..3) --")
hyps = {
    "SEED^i": lambda i: (SEED ^ i) & 0xFFFFFFFF,
    "SEED+i": lambda i: (SEED + i) & 0xFFFFFFFF,
    "murmur(i)": lambda i: None,
}
for name, fn in list(hyps.items())[:2]:
    ok = 0
    for p in range(4):
        off = PAY + p * 4096
        out = chain_xor(init[off:off + 4096], fn(p))
        s = score(out, 0x1000)
        print("  %-10s page%d thumb=%.3f head=%s" % (name, p, s, out[:16].hex()))
