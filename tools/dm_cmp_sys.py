#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对比两块 system 镜像里显示栈相关文件的 md5，证明“改包没动显示栈”。"""
import hashlib
import sys

from ext4read import Ext4

PATHS = [
    "/system/lib64/libhwui.so",
    "/system/lib64/libgui.so",
    "/system/lib64/libsurfaceflinger.so",
    "/system/lib64/libGLESv2.so",
    "/system/lib64/libEGL.so",
    "/system/etc/init/hw/init.rc",
    "/system/bin/surfaceflinger",
    "/system/bin/app_process64",
    "/system/etc/init/zz_console.rc",
]

SYS_OFF = 1048576


def md5_of(e, path):
    try:
        ino = e.lookup(path)
    except Exception:
        return "MISSING"
    d = e.read_file(ino)
    return hashlib.md5(d).hexdigest() + "  %d" % len(d)


def main():
    a, b = sys.argv[1], sys.argv[2]
    ea, eb = Ext4(a, SYS_OFF), Ext4(b, SYS_OFF)
    print("%-42s %-46s %s" % ("path", "A=" + a.split("\\")[-1], "B=" + b.split("\\")[-1]))
    same = 0
    for p in PATHS:
        ha, hb = md5_of(ea, p), md5_of(eb, p)
        print("%-42s %-46s %s %s" % (p, ha, hb, "SAME" if ha == hb else "DIFF"))
        if ha == hb:
            same += 1
    print("same %d/%d" % (same, len(PATHS)))


if __name__ == "__main__":
    sys.exit(main())
