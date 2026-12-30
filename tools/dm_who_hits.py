#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""反向定位：给定镜像内字节偏移，找出它落在哪个 inode（文件）里"""
import sys, struct, pickle, re, os
sys.path.insert(0, r"D:\study\2026-12-25-14-53-34\qemu_work")
from ext4read import Ext4

IMG = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img"
e = Ext4(IMG, 0)
keys = pickle.load(open(r"D:\study\2026-12-25-14-53-34\qemu_work\dm_p7keys.pkl", "rb"))
hm = [m for (n, h), m in keys.items() if "custom" not in n][0]

# 1) 收集目标块号
raw = open(IMG, "rb").read() if False else None
f = open(IMG, "rb")
hits_off = []
buf = bytearray()
CH = 1 << 24
pos = 0
while True:
    chunk = f.read(CH)
    if not chunk:
        break
    buf += chunk
    while True:
        i = buf.find(hm)
        if i < 0:
            break
        hits_off.append(pos + i)
        del buf[:i + 1]
    pos += len(chunk)
    buf = buf[-len(hm):]
f.close()
print("HUMAX 模数命中 %d 处" % len(hits_off))
blocks = {}
for o in hits_off:
    blocks.setdefault(o // e.blk, []).append(o)
print("涉及块 %d 个: %s" % (len(blocks), [hex(b) for b in list(blocks)[:12]]))

# 2) 枚举 inode，建 块->inode 映射
maxino = 98304
found = {}
for ino in range(1, maxino + 1):
    try:
        n = e.inode(ino)
    except Exception:
        continue
    if n["size"] == 0:
        continue
    try:
        _, exts = e.blocks(ino)
    except Exception:
        continue
    for eb, el, st in exts:
        for b in range(st, st + el):
            if b in blocks:
                found.setdefault(ino, []).append(b)

# 3) 给 inode 找路径
def path_of(e, target):
    stack = [(2, "/")]
    seen = set()
    while stack:
        ino, p = stack.pop()
        if ino in seen:
            continue
        seen.add(ino)
        try:
            d = e.listdir(ino)
        except Exception:
            continue
        for name, sub in d.items():
            if name in (".", ".."):
                continue
            q = p.rstrip("/") + "/" + name
            if sub == target:
                return q
            if len(q) < 120 and (e.inode(sub)["mode"] & 0xF000) == 0x4000:
                stack.append((sub, q))
    return None


for ino, bl in found.items():
    n = e.inode(ino)
    p = path_of(e, ino)
    print("  inode %-6d size=%-10d blocks=%-3d  %s" % (ino, n["size"], len(bl), p))
