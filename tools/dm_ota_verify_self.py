#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回读自检：把自造包里的 new.dat.br + transfer.list 还原成镜像，与源镜像比 md5"""
import os, zipfile, hashlib, brotli

OUT = r"D:\study\2026-12-25-14-53-34\qemu_work\newpkg\ota_self"
SUF = os.path.join(OUT, "bhcn-t3103c_update_custom.suf")
BLK = 4096
SRC = {"system": r"D:\study\2026-12-25-14-53-34\qemu_work\newpkg\system_dm2.img",
       "vendor": r"D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_custom.img"}


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


z = zipfile.ZipFile(SUF)
print("条目:", [i.filename for i in z.infolist()])
res = {}
for tag, src in SRC.items():
    lines = z.read(tag + ".transfer.list").decode().split("\n")
    total = int(lines[1])
    runs = []
    for l in lines[4:]:
        if not l.strip():
            continue
        k, rng = l.split(" ", 1)
        cnt, dst, _s = [int(x) for x in rng.split(",")]
        runs.append((k, cnt, dst))
    print("== %s: total=%d 块, runs=%d" % (tag, total, len(runs)))

    tmp = os.path.join(OUT, tag + ".dat.raw")
    d = brotli.Decompressor()
    n = 0
    with z.open(tag + ".new.dat.br") as f, open(tmp, "wb") as w:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            ob = d.process(chunk)
            if ob:
                w.write(ob)
                n += len(ob)
        try:
            tail = d.finish()
            if tail:
                w.write(tail)
                n += len(tail)
        except Exception:
            pass
    print("   数据流 %.1f MB" % (n / 1048576))

    out = os.path.join(OUT, tag + "_rebuilt.img")
    zero = bytes(BLK)
    with open(tmp, "rb") as f, open(out, "wb") as w:
        for k, cnt, dst in runs:
            if k == "new":
                for _ in range(cnt):
                    w.write(f.read(BLK))
            else:
                for _ in range(cnt):
                    w.write(zero)
        left = f.read()
        if left:
            print("   !! 数据流还有剩余 %d B" % len(left))
    os.remove(tmp)
    a, b = md5(src), md5(out)
    ok = (a == b) and (os.path.getsize(out) == os.path.getsize(src))
    res[tag] = ok
    print("   源 md5=%s\n   还原 md5=%s\n   一致: %s (size %d vs %d)" %
          (a, b, ok, os.path.getsize(src), os.path.getsize(out)))
print("\n结果:", res)
