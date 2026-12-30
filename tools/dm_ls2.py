#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定向列目录：只看根、/system 一层、以及指定路径"""
import sys, re
sys.path.insert(0, r"D:\study\2026-12-25-14-53-34\qemu_work")
from ext4read import Ext4

KW = re.compile(r"(lic|cry|seed|key|auth|region|sign|mfi|p7b|pem|cer$|token|activat|serial|vin)", re.I)


def ls(e, path):
    try:
        ino = e.lookup(path)
    except FileNotFoundError as ex:
        print("  [missing] %s" % path)
        return
    n = e.inode(ino)
    if (n["mode"] & 0xF000) != 0x4000:
        print("  %10d  %s (file)" % (n["size"], path))
        return
    d = e.listdir(ino)
    rows = []
    for name, sub in d.items():
        if name in (".", ".."):
            continue
        try:
            rows.append((e.inode(sub)["size"], name, (e.inode(sub)["mode"] & 0xF000) == 0x4000))
        except Exception:
            rows.append((0, name, False))
    print("== %s (%d entries) ==" % (path, len(rows)))
    for sz, name, isdir in sorted(rows):
        mark = "/" if isdir else ""
        flag = "  <== KEY" if KW.search(name) else ""
        print("  %10d  %s%s%s" % (sz, name, mark, flag))


if __name__ == "__main__":
    img = sys.argv[1]
    base = int(sys.argv[2])
    e = Ext4(img, base)
    print("blk=%d inode_size=%d" % (e.blk, e.inode_size))
    for p in sys.argv[3:]:
        ls(e, p)
