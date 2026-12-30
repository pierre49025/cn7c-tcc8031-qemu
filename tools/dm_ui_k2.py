#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dm_ui_k2: 用 m24/m27 那套“强制扫描地址”把客机真实渲染的内存抓成画面。

  python dm_ui_k2.py <disk.img> [--pa 0x40000000] [--secs 480] [--tag k2ui] [--act android.settings.SETTINGS]

说明：
  * 模型只在 0x40000000 这块 carveout 上有真实像素（老实验证明），默认 RDMA base 是黑的。
  * 抓下来的帧是水平镜像的（旧模型 MIRROR_H 已被移除），这里在主机侧翻正。
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tcc8031_host as host  # noqa: E402

DTB = os.path.join(os.path.dirname(HERE), ".workbuddy", "main_nousb_3584.dtb")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("disk")
    ap.add_argument("--pa", default="0x40000000")
    ap.add_argument("--secs", type=float, default=480)
    ap.add_argument("--tag", default="k2ui")
    ap.add_argument("--act", default="android.settings.SETTINGS")
    ap.add_argument("--pa2", default="", help="第二个候选扫描地址，脚本会周期性切换")
    ap.add_argument("--keys", default="", help="额外要发的 keyevent，逗号分隔")
    ap.add_argument("--pre", default="", help="console 就绪后、起应用前要执行的额外命令，逗号分隔")
    args = ap.parse_args()

    disk = args.disk if os.path.isabs(args.disk) else os.path.join(HERE, args.disk)
    os.environ["TCC8031_DISK"] = disk
    pa_file = os.path.join(HERE, args.tag + "_fbpa.txt")
    with open(pa_file, "w") as f:
        f.write(args.pa + "\n")
    shm = args.tag
    os.environ["TCC8031_FB_SHM"] = shm
    os.environ["TCC8031_FB_PERIOD_MS"] = "50"
    os.environ["TCC8031_FB_PA_FILE"] = pa_file
    os.environ.pop("TCC8031_FB_TESTPATTERN", None)

    out = open(os.path.join(HERE, args.tag + "_run.txt"), "w", encoding="utf-8")

    def log(m):
        line = "[%s] t=%s %s" % (args.tag, time.strftime("%H:%M:%S"), m)
        print(line, flush=True)
        out.write(line + "\n")
        out.flush()

    log("disk=%s pa=%s" % (disk, args.pa))
    proc, addr = host.launch_qemu(shm, os.path.join(HERE, args.tag + "_qemu.log"), False,
                                  mem_mb=3584, dtb=DTB, smp=2)
    ser = host.SerialLink(addr, os.path.join(HERE, args.tag + "_serial.log"))
    src = host.FrameSource(shm)

    t0 = time.time()
    brought = False
    launched = False
    last_try = -100.0
    shot_i = 0
    last_grab = 0.0
    try:
        while time.time() - t0 < args.secs:
            ser.pump()
            now = time.time() - t0
            if not brought and b"console:/" in bytes(ser.tail):
                brought = True
                log("console")
                for c in ("svc power stayon true",
                          "echo 1 > /sys/devices/platform/lcd/onoff",
                          "settings put global device_provisioned 1",
                          "settings put secure user_setup_complete 1"):
                    txt, done = ser.run(c, maxwait=25)
                    log("$ %s done=%s" % (c, done))
                for c in [x.strip() for x in args.pre.split(",") if x.strip()]:
                    txt, done = ser.run(c, maxwait=25)
                    log("$ %s done=%s" % (c, done))
            if brought and not launched and time.time() - t0 > last_try + 10:
                last_try = time.time() - t0
                chk, _ = ser.run("service check activity", maxwait=20)
                if "found" in chk and "not found" not in chk:
                    c = ("am start -n " + args.act) if "/" in args.act else ("am start -a " + args.act)
                    txt, done = ser.run(c, maxwait=30)
                    log("$ %s done=%s" % (c, done))
                    for ln in txt.splitlines():
                        if ln.strip() and "console" not in ln:
                            log("   | " + ln.strip()[:120])
                    launched = True
                    for k in [k.strip() for k in args.keys.split(",") if k.strip()]:
                        ser.run("input keyevent " + k, maxwait=15)
            if brought and now - last_grab > 6:
                last_grab = now
                if args.pa2 and int(now / 30) % 2:
                    with open(pa_file, "w") as f:
                        f.write(args.pa2 + "\n")
                    cur = args.pa2
                else:
                    with open(pa_file, "w") as f:
                        f.write(args.pa + "\n")
                    cur = args.pa
                hdr = src.header()
                data = src.grab(hdr)
                if data:
                    nz = sum(1 for i in range(0, len(data), 40003) if data[i] or data[i + 1] or data[i + 2])
                    if nz:
                        from PIL import Image
                        im = Image.frombuffer("RGBA", (hdr["w"], hdr["h"]), data, "raw", "BGRA", 0, 1)
                        im = im.transpose(Image.FLIP_LEFT_RIGHT).convert("RGB")
                        p = os.path.join(HERE, "%s_%02d.png" % (args.tag, shot_i))
                        im.save(p)
                        log("shot %s nz=%d pa=%s" % (os.path.basename(p), nz, cur))
                        shot_i += 1
                    else:
                        log("blank pa=%s" % cur)
            time.sleep(0.2)
        log("end shots=%d" % shot_i)
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
