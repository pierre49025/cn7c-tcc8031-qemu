"""用合并后的 system.img + 全功能包 vendor 组装可起机的 eMMC 镜像。
布局沿用 system_emmc.img: system@1048576, vendor@1611661312。"""
import os, shutil, sys

W = r"D:\study\2026-12-25-14-53-34\qemu_work"
BASE = os.path.join(W, "system_emmc.img")
OUT = os.path.join(W, "newpkg", "emmc_mix.img")
SYS_IMG = os.path.join(W, "newpkg", "system_mix.img")
VEN_IMG = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\伊兰特全功能包\vendor.img"
SYS_OFF = 1048576
VEN_OFF = 1611661312


def paste(f, path, off):
    size = os.path.getsize(path)
    f.seek(off)
    with open(path, "rb") as src:
        left = size
        while left:
            chunk = src.read(min(1 << 24, left))
            if not chunk:
                raise IOError("short read on %s" % path)
            f.write(chunk)
            left -= len(chunk)
    print("  wrote %-40s %d B @ %d" % (os.path.basename(path), size, off))


if __name__ == "__main__":
    if not os.path.exists(BASE):
        sys.exit("missing base image")
    print("copy base ->", OUT)
    shutil.copyfile(BASE, OUT)
    with open(OUT, "r+b") as f:
        paste(f, SYS_IMG, SYS_OFF)
        paste(f, VEN_IMG, VEN_OFF)
        f.flush()
    print("done, size = %d" % os.path.getsize(OUT))
