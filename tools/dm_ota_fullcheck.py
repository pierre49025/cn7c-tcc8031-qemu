#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 system.new.dat.br 全量解压并算 md5，判定它是不是"原样镜像 + brotli"（零块是否被抽掉）"""
import brotli, zipfile, hashlib, os

PKG = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE"
ZIP = os.path.join(PKG, "stage-3", "bhcn-t3103c_update_custom.suf")
IMG = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img"

m1 = hashlib.md5()
f = open(IMG, "rb")
n = 0
while True:
    c = f.read(1 << 22)
    if not c:
        break
    m1.update(c)
    n += len(c)
f.close()
print("镜像 md5=%s size=%d (0x%X)" % (m1.hexdigest(), n, n))

z = zipfile.ZipFile(ZIP)
d = brotli.Decompressor()
m2 = hashlib.md5()
tot = 0
with z.open("system.new.dat.br") as f:
    while True:
        c = f.read(1 << 20)
        if not c:
            break
        out = d.process(c)
        if out:
            m2.update(out)
            tot += len(out)
        if tot % (200 << 20) < (1 << 20) and tot:
            print("  ... %d MB" % (tot >> 20), flush=True)
print("解压 md5=%s size=%d (0x%X)" % (m2.hexdigest(), tot, tot))
print("一致:", m1.hexdigest() == m2.hexdigest())
print("差值(块):", (tot - n) / 4096.0)
