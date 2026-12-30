#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 /init 与第三层明文里找：授权文件名字符串、AES S盒、常见密码学常数"""
import struct, re, sys, os

BASE = r"D:\study\2026-12-25-14-53-34\qemu_work\dm"
init = open(os.path.join(BASE, "init_real.bin"), "rb").read()
l3 = open(os.path.join(BASE, "layer3_plain.bin"), "rb").read()
print("init=%d (0x%X)  layer3=%d" % (len(init), len(init), len(l3)))

AES_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf")
MU2 = struct.pack("<I", 0x5BD1E995)
CONSTS = {
    "murmur2_c1 0x5bd1e995": MU2,
    "tea 0x9e3779b9": struct.pack("<I", 0x9E3779B9),
    "sha256_iv 0x6a09e667": struct.pack("<I", 0x6A09E667),
    "md5_a 0x67452301": struct.pack("<I", 0x67452301),
    "crc32 0xedb88320": struct.pack("<I", 0xEDB88320),
    "xxhash 0x165667b1": struct.pack("<I", 0x165667B1),
}


def report(name, buf):
    print("---- %s ----" % name)
    for kw in [b".cryseed", b"cryseed", b".region", b"license", b"licence", b"/license", b"offline", b"auth", b"p7b"]:
        idx = [m.start() for m in re.finditer(re.escape(kw), buf)]
        if idx:
            print("  str %-14r hits=%d off=%s" % (kw, len(idx), [hex(i) for i in idx[:8]]))
    for k, pat in CONSTS.items():
        idx = [m.start() for m in re.finditer(re.escape(pat), buf)]
        if idx:
            print("  const %-22s hits=%d off=%s" % (k, len(idx), [hex(i) for i in idx[:6]]))
    i = buf.find(AES_SBOX)
    print("  AES sbox:", "FOUND at 0x%X" % i if i >= 0 else "not found")


report("layer3_plain.bin", l3)
report("init(full)", init)

# 计算各段边界
for off in [0x370000, 0x370864, 0x413970]:
    print("off 0x%X = %d" % (off, off))
print("tail from 0x413970 = %d bytes (0x%X)" % (len(init) - 0x413970, len(init) - 0x413970))
print("tail div 4096 =", (len(init) - 0x413970) / 4096.0)
print("tail div 512  =", (len(init) - 0x413970) / 512.0)
print("tail div 16   =", (len(init) - 0x413970) / 16.0)
