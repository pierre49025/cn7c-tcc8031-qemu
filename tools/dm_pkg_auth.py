#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""①看刷机包根目录的证书/签名文件；②对 /init 25.8MB 区域做整体链式解密并搜结构标志"""
import struct, re, os, hashlib

PKG = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE"
INIT = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\init_real.bin"
PAY, PAY_END = 0x213970, 0x1AB4000
SEED, C1, C2 = 0xF8761DC1, 0xB3596479, 0x84B54C1D
CRY = bytes.fromhex("557eac772b4c70ba6f8a2c9b21422d6d")

print("======== 刷机包根目录的授权/签名文件 ========")
for name in ["cert_custom.rsa", "p7_custom.der", "p7sig.bin", "p7sig.der"]:
    p = os.path.join(PKG, name)
    if not os.path.exists(p):
        print(name, "MISSING")
        continue
    d = open(p, "rb").read()
    head = d[:32]
    kind = "?"
    if head[:1] == b"\x30":
        kind = "ASN.1 DER (SEQUENCE)"
    elif b"-----BEGIN" in d[:64]:
        kind = "PEM"
    print("%-16s %6d B  %s  md5=%s" % (name, len(d), kind, hashlib.md5(d).hexdigest()))
    print("   head:", d[:24].hex(), repr(d[:24]))
    # 是否含 cryseed
    if CRY in d:
        print("   *** 含 .cryseed 16 字节 ***")
    # 是否含公钥模长
    print("   tail:", d[-24:].hex())

print("\n======== 证书文件里的可读字符串 ========")
for name in ["cert_custom.rsa", "p7_custom.der", "p7sig.der"]:
    p = os.path.join(PKG, name)
    if not os.path.exists(p):
        continue
    d = open(p, "rb").read()
    ss = re.findall(rb"[ -~]{6,}", d)
    print("--", name, len(ss), "strings")
    for s in ss[:14]:
        print("   ", s[:90].decode("latin1"))

print("\n======== /init 载荷区整体链式解密后搜结构 ========")
init = open(INIT, "rb").read()
tail = bytearray(init[PAY:PAY_END])
print("len", len(tail))


def chain_xor_inplace(b, state):
    st = state & 0xFFFFFFFF
    for off in range(0, len(b) & ~3, 4):
        w = struct.unpack_from("<I", b, off)[0]
        r3 = (((w | 1) + 0x95) & 0xFFFFFFFF)
        r3 = (((st + C1) & 0xFFFFFFFF) * r3) & 0xFFFFFFFF
        struct.pack_into("<I", b, off, ((st + C2) & 0xFFFFFFFF) ^ w)
        st = (r3 ^ (r3 >> 17)) & 0xFFFFFFFF
    return bytes(b)


MARKERS = [b"\x7fELF", b"dex\n035", b"PK\x03\x04", b"\x1f\x8b\x08", b"AndroidManifest", b"/system/", b"classes.dex", b"CarPlay", b"carlife"]
for name, st in [("SEED", SEED), ("0", 0)]:
    out = chain_xor_inplace(bytearray(tail), st)
    hits = {m: [hex(m2.start()) for m2 in re.finditer(re.escape(m), out)][:5] for m in MARKERS}
    print(" 解密初值 %-5s -> %s" % (name, {k.decode('latin1'): v for k, v in hits.items() if v}))
    print("    head32:", out[:32].hex())
