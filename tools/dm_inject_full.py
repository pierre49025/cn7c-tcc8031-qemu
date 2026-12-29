"""把 DRIVEMODS 的四个投射包注进「全功能包」system.img（真正缺包的那一边）。

之前的 dm_mix.py 把 DST 指向了 DRIVEMODS 自己的 system_custom.img —— 那里本来
就有这四个包，于是每个包被写了两遍，客机 PackageManager 报
"Split name null defined more than once"，四个包全被丢掉。

这里 DST 是 全功能包\system.img 的副本，源文件从 DRIVEMODS 镜像里取。
"""
import os
import shutil
import sys
import time

W = r"D:\study\2026-12-25-14-53-34\qemu_work"
sys.path.insert(0, W)
from ext4read import Ext4      # noqa: E402
from ext4write import Ext4RW   # noqa: E402

SRC = os.path.join(W, "dm", "system_custom.img")
FULL = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\伊兰特全功能包\system.img"
DST = os.path.join(W, "newpkg", "system_full.img")

FILES = [
    ("/system/app/CarPlay", "CarPlay.apk", "/system/app/CarPlay/CarPlay.apk"),
    ("/system/app/AndroidAuto", "AndroidAuto.apk", "/system/app/AndroidAuto/AndroidAuto.apk"),
    ("/system/app/ProjectedDB", "ProjectedDB.apk", "/system/app/ProjectedDB/ProjectedDB.apk"),
    ("/system/app/lxm-app-menu", "lxm-app-menu.apk", "/system/app/lxm-app-menu/lxm-app-menu.apk"),
]
TINY = [("/", ".cryseed", "/.cryseed"), ("/", ".region", "/.region")]


def main():
    t0 = time.time()
    print("copy 全功能包 system.img -> system_full.img")
    shutil.copyfile(FULL, DST)
    src = Ext4(SRC, 0)
    fs = Ext4RW(DST)

    for d, name, srcpath in FILES:
        data = src.read_file(src.lookup(srcpath))
        parent, leaf = d.rsplit("/", 1)
        if fs.lookup(d) is None:
            pino = fs.lookup(parent)
            fs.mkdir(pino, leaf)
            print("mkdir  %s" % d)
        dino = fs.lookup(d)
        if name in fs._ls(dino):
            print("skip   %s/%s (already there)" % (d, name))
            continue
        fs.write_file(dino, name, data)
        print("write  %-46s %9d B" % (d + "/" + name, len(data)))

    for parent, name, srcpath in TINY:
        data = src.read_file(src.lookup(srcpath))
        pino = fs.lookup(parent)
        if name in fs._ls(pino):
            print("skip   /%s" % name)
            continue
        fs.write_file(pino, name, data)
        print("write  /%-45s %9d B" % (name, len(data)))

    print("counts", fs.fix_counts())
    fs.close()

    chk = Ext4(DST, 0)
    ok = True
    for d, name, _ in FILES:
        p = d + "/" + name
        try:
            got = chk.read_file(chk.lookup(p))
            want = src.read_file(src.lookup(p.replace("/system/app", "/system/app")))
        except Exception as e:                     # noqa: BLE001
            print("verify %s FAIL %r" % (p, e))
            ok = False
            continue
        names = chk.listdir(chk.lookup(d))
        dup = [n for n in names if n == name]
        print("verify %-46s %s (%d B) entries_with_that_name=%d"
              % (p, "OK" if len(got) == len(want) else "SIZE-DIFF", len(got), len(dup)))
    print("done in %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
