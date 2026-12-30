#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""找"授权信任锚"到底嵌在哪：刷机工具 exe / stage-1 各 suf / 自定义 suf 头部结构"""
import os, re, pickle, hashlib

PKG = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE"
keys = pickle.load(open(r"D:\study\2026-12-25-14-53-34\qemu_work\dm_p7keys.pkl", "rb"))
tg = {}
for (n, h), m in keys.items():
    tg["custom" if "custom" in n else "humax"] = m

FILES = [
    os.path.join(PKG, "stage-2", "bhcn-t3103c_flash_tool.exe"),
    os.path.join(PKG, "stage-1", "bhcn_t3103c_bootloader.suf"),
    os.path.join(PKG, "stage-1", "bhcn_t3103c_micom.suf"),
    os.path.join(PKG, "stage-3", "bhcn-t3103c_update_custom.suf"),
    os.path.join(PKG, "p7_custom.der"),
]
for f in FILES:
    if not os.path.exists(f):
        print("MISS", f)
        continue
    b = open(f, "rb").read()
    print("== %-42s %12d B" % (os.path.basename(f), len(b)))
    for k, m in tg.items():
        hits = [x.start() for x in re.finditer(re.escape(m), b)]
        print("    %-7s mod hits=%d %s" % (k, len(hits), [hex(h) for h in hits[:5]]))

# 自定义 suf 的结构：看它头部是不是 PKCS#7 / 是否有明文容器头
f = os.path.join(PKG, "stage-3", "bhcn-t3103c_update_custom.suf")
b = open(f, "rb").read()
print("\n== custom.suf 头 256B ==")
print(b[:256].hex())
print(repr(b[:256]))
off = b.find(tg["custom"])
print("\ncustom 公钥模数位置 0x%X，前后 64B ==" % off)
print(b[off - 64:off + 288][:64].hex())
# 是否就是 p7_custom.der 原样嵌入
p7 = open(os.path.join(PKG, "p7_custom.der"), "rb").read()
print("p7_custom.der 整块是否原样出现在 custom.suf 里:", b.find(p7) >= 0, hex(b.find(p7)) if b.find(p7) >= 0 else "")
p7s = open(os.path.join(PKG, "p7sig.der"), "rb").read()
print("p7sig.der 整块是否原样出现:", b.find(p7s) >= 0)
