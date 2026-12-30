#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dm_captcheck.py: 一次性验证“强制地址抓帧”的通路是否真的读到了客机内存。

步骤：起机 -> 整机 RAM dump -> 在 dump 里挑一块“非零密度最高”的 1920x720 区域 ->
把它换算成物理地址写进 TCC8031_FB_PA_FILE -> 抓一帧看是否出现同样的数据。

  python dm_captcheck.py <disk.img> [--tag cc]
"""
import argparse
import os
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tcc8031_host as host  # noqa: E402

DTB = os.path.join(os.path.dirname(HERE), ".workbuddy", "main_nousb_3584.dtb")
W, H = 1920, 720
FRAME_PX = W * H
RAM_BASE = 0x20000000


def pick_pa(dump_path):
    mm = np.memmap(dump_path, dtype=np.uint8, mode="r")
    px = mm.view(np.uint32)
    best, best_pa = -1, 0
    step_px = 1024 * 1024 // 4          # 1 MB 粒度
    n = px.size
    for off in range(0, n - FRAME_PX, step_px):
        blk = np.asarray(px[off:off + FRAME_PX])
        frac = float((blk[::512] != 0).mean())
        if frac > best:
            best, best_pa = frac, RAM_BASE + off * 4
    return best_pa, best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("disk")
    ap.add_argument("--tag", default="cc")
    ap.add_argument("--secs", type=float, default=420)
    args = ap.parse_args()

    disk = args.disk if os.path.isabs(args.disk) else os.path.join(HERE, args.disk)
    os.environ["TCC8031_DISK"] = disk
    pa_file = os.path.join(HERE, args.tag + "_fbpa.txt")
    with open(pa_file, "w") as f:
        f.write("0x40000000\n")
    dump = os.path.join(HERE, args.tag + "_dump.bin")
    for p in (dump, dump + ".tmp"):
        if os.path.exists(p):
            os.remove(p)
    os.environ["TCC8031_RAM_DUMP_REQ"] = dump
    os.environ["TCC8031_FB_SHM"] = args.tag
    os.environ["TCC8031_FB_PERIOD_MS"] = "100"
    os.environ["TCC8031_FB_PA_FILE"] = pa_file
    os.environ.pop("TCC8031_FB_TESTPATTERN", None)

    out = open(os.path.join(HERE, args.tag + "_run.txt"), "w", encoding="utf-8")

    def log(m):
        line = "[%s] %s %s" % (args.tag, time.strftime("%H:%M:%S"), m)
        print(line, flush=True)
        out.write(line + "\n")
        out.flush()

    log("disk=%s" % disk)
    proc, addr = host.launch_qemu(args.tag, os.path.join(HERE, args.tag + "_qemu.log"), False,
                                  mem_mb=3584, dtb=DTB, smp=2)
    ser = host.SerialLink(addr, os.path.join(HERE, args.tag + "_serial.log"))
    src = host.FrameSource(args.tag)
    t0 = time.time()
    brought = dumped = False
    pick = None
    try:
        while time.time() - t0 < args.secs:
            ser.pump()
            now = time.time() - t0
            if not brought and b"console:/" in bytes(ser.tail):
                brought = True
                log("console %.0fs" % now)
                for c in ("svc power stayon true", "echo 1 > /sys/devices/platform/lcd/onoff"):
                    ser.run(c, maxwait=20)
            if brought and not dumped and now > 30:
                dumped = True
                log("trigger ram dump")
                open(dump, "w").close()
                tw = time.time()
                while time.time() - tw < 300:
                    if os.path.exists(dump) and not os.path.exists(dump + ".tmp") \
                            and os.path.getsize(dump) > 100 * 1048576:
                        break
                    time.sleep(3)
                log("dump %.1f MB" % (os.path.getsize(dump) / 1048576.0))
                pick, frac = pick_pa(dump)
                log("picked pa=0x%x nonzero=%.3f" % (pick, frac))
                with open(pa_file, "w") as f:
                    f.write("0x%x\n" % pick)
                time.sleep(4)
                hdr = src.header()
                data = src.grab(hdr)
                if data:
                    nz = sum(1 for i in range(0, len(data), 40003)
                             if data[i] or data[i + 1] or data[i + 2])
                    log("capture nz=%d (0 means the forced-address read returns zeros)" % nz)
                    if nz:
                        im = Image.frombuffer("RGBA", (hdr["w"], hdr["h"]), data, "raw", "BGRA", 0, 1)
                        im.convert("RGB").save(os.path.join(HERE, args.tag + "_frame.png"))
                        log("saved %s_frame.png" % args.tag)
                else:
                    log("no frame")
                return 0
            time.sleep(0.2)
        return 1
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        out.close()


if __name__ == "__main__":
    sys.exit(main())

