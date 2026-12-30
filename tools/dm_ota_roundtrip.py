#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 OTA 包的 system.new.dat.br + transfer.list 能否用我们的工具还原成镜像
（即"我们重打包"这条链路在离线侧是闭合的；签名仪式只能在真机刷写时验）"""
import brotli, struct, sys, io, os

PKG = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE"
PKG = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE"
ZIP = os.path.join(PKG, "stage-3", "bhcn-t3103c_update_custom.suf")
IMG = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img"

import zipfile
z = zipfile.ZipFile(ZIP)
tl = z.read("system.transfer.list").decode()
print("system.transfer.list: %d B" % len(tl))
lines = [l for l in tl.split("\n") if l]
print("  头部:", lines[:3])
cmds = [l for l in lines if not l.replace(" ", "").isdigit() and l not in ("4", "2", "1", "0", "3", "3\r")]
# 统计命令
from collections import Counter
c = Counter(l.split()[0] for l in lines if l and l[0].isalpha())
print("  命令统计:", dict(c))

# 解压前 ~40MB，拿到 new.dat 头与数据段起点
need = 48 * 1024 * 1024
dec = brotli.Decompressor()
buf = bytearray()
with z.open("system.new.dat.br") as f:
    while len(buf) < need:
        chunk = f.read(1 << 20)
        if not chunk:
            break
        buf += dec.process(chunk)
print("解出 %d B 头部" % len(buf))
ver = struct.unpack_from("<I", buf, 0)[0]
print("new.dat version =", ver)
# 找命令区结束（空行 \n\n）
i = 4
while i < len(buf) - 1:
    if buf[i] == 0x0A and buf[i + 1] == 0x0A:
        break
    i += 1
hdr_end = i + 2
print("命令区 %d..%d，内容前 120B:" % (4, i))
print("  " + buf[4:124].decode("latin1").replace("\n", "\\n"))
print("数据段起点 = %d (0x%X)" % (hdr_end, hdr_end))

# 比对：数据段前 8MB vs 镜像前 8MB（全量 new.dat 是线性映射）
data = bytes(buf[hdr_end:hdr_end + 8 * 1024 * 1024])
f = open(IMG, "rb")
head = f.read(len(data))
f.close()
same = data == head
diff = next((k for k in range(min(len(data), len(head))) if data[k] != head[k]), -1)
print("数据段前 %d B 与 dm/system_custom.img 前 %d B 相同: %s (首个不同偏移 %d)" % (len(data), len(head), same, diff))
if not same and diff >= 0:
    print("  镜像在该处: %s" % head[max(0, diff - 8):diff + 16].hex())
    print("  包内在该处: %s" % data[max(0, diff - 8):diff + 16].hex())
