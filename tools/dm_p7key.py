#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""直接按 DER 形态抓 RSA-2048 模数：02 82 01 01 00 <256B> 02 03 01 00 01"""
import os, re, hashlib, pickle

PKG = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE"
PAT = b"\x02\x82\x01\x01\x00"


def keys_of(path):
    b = open(path, "rb").read()
    res = []
    for m in re.finditer(re.escape(PAT), b):
        o = m.start() + len(PAT)
        mod = b[o:o + 256]
        tail = b[o + 256:o + 256 + 5]
        if len(mod) == 256 and tail == b"\x02\x03\x01\x00\x01":
            res.append(mod)
    return res


allkeys = {}
for name in ["p7_custom.der", "cert_custom.rsa", "p7sig.der"]:
    p = os.path.join(PKG, name)
    ks = keys_of(p)
    print("== %s: %d 个 RSA-2048 公钥 ==" % (name, len(ks)))
    for m in ks:
        h = hashlib.sha1(m).hexdigest()[:16]
        print("   mod head=%s tail=%s sha1=%s" % (m[:8].hex(), m[-8:].hex(), h))
        allkeys[(name, h)] = m

pickle.dump(allkeys, open(r"D:\study\2026-12-25-14-53-34\qemu_work\dm_p7keys.pkl", "wb"))
print("saved", len(allkeys))
