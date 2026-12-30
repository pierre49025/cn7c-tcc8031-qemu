#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用整盘组装：base(GPT) + system + vendor，并清零 userdata/cache 首部
用法: python dm_build_emmc2.py base.img system.img vendor.img out.img
"""
import os, shutil, sys

SYS_OFF = 1048576
VEN_OFF = 1611661312
UD_OFF = 4196352 * 512     # userdata
CA_OFF = 5769216 * 512     # cache


def paste(f, path, off):
    size = os.path.getsize(path)
    f.seek(off)
    with open(path, "rb") as src:
        left = size
        while left:
            c = src.read(min(1 << 24, left))
            if not c:
                raise IOError("short read %s" % path)
            f.write(c)
            left -= len(c)
    print("  %-28s %d B @ %d" % (os.path.basename(path), size, off))


def zero(f, off, length):
    f.seek(off)
    chunk = b"\0" * (1 << 20)
    left = length
    while left:
        n = min(1 << 20, left)
        f.write(chunk[:n])
        left -= n
    print("  zero %d B @ %d" % (length, off))


if __name__ == "__main__":
    base, sysimg, venimg, out = sys.argv[1:5]
    print("copy base ->", out)
    shutil.copyfile(base, out)
    with open(out, "r+b") as f:
        paste(f, sysimg, SYS_OFF)
        paste(f, venimg, VEN_OFF)
        zero(f, UD_OFF, 64 << 20)
        zero(f, CA_OFF, 8 << 20)
        f.flush()
    print("done size = %d" % os.path.getsize(out))
