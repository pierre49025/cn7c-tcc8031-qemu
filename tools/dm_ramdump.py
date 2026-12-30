#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dm_ramdump.py: 起机 -> 拉一个会画图的界面 -> 触发模型整机 RAM dump。

  python dm_ramdump.py <disk.img> --out dump.bin [--act android.settings.SETTINGS] [--secs 600]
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
    ap.add_argument("--out", required=True)
    ap.add_argument("--act", default="android.settings.SETTINGS")
    ap.add_argument("--secs", type=float, default=700)
    ap.add_argument("--tag", default="rd")
    args = ap.parse_args()

    disk = args.disk if os.path.isabs(args.disk) else os.path.join(HERE, args.disk)
    req = os.path.abspath(args.out)
    tmp = req + ".tmp"
    for p in (req, tmp):
        if os.path.exists(p):
            os.remove(p)

    os.environ["TCC8031_DISK"] = disk
    os.environ["TCC8031_RAM_DUMP_REQ"] = req
    shm = args.tag
    os.environ["TCC8031_FB_SHM"] = shm
    os.environ["TCC8031_FB_PERIOD_MS"] = "1000"
    os.environ.pop("TCC8031_FB_PA_FILE", None)
    os.environ.pop("TCC8031_FB_TESTPATTERN", None)

    log_f = open(os.path.join(HERE, args.tag + "_run.txt"), "w", encoding="utf-8")

    def log(m):
        line = "[%s] %s %s" % (args.tag, time.strftime("%H:%M:%S"), m)
        print(line, flush=True)
        log_f.write(line + "\n")
        log_f.flush()

    log("disk=%s dump=%s" % (disk, req))
    proc, addr = host.launch_qemu(shm, os.path.join(HERE, args.tag + "_qemu.log"), False,
                                  mem_mb=3584, dtb=DTB, smp=2)
    ser = host.SerialLink(addr, os.path.join(HERE, args.tag + "_serial.log"))
    t0 = time.time()
    brought = False
    asked = False
    try:
        while time.time() - t0 < args.secs:
            ser.pump()
            now = time.time() - t0
            if not brought and b"console:/" in bytes(ser.tail):
                brought = True
                log("console at %.0fs" % now)
                for c in ("svc power stayon true",
                          "echo 1 > /sys/devices/platform/lcd/onoff",
                          "settings put global device_provisioned 1",
                          "settings put secure user_setup_complete 1",
                          "am start -a " + args.act):
                    _, done = ser.run(c, maxwait=25)
                    log("$ %s done=%s" % (c, done))
            if brought and not asked and now > 40:
                asked = True
                log("waiting 30s for UI to settle")
                time.sleep(30)
                ser.pump()
                # 顺手记一份窗口/合成器状态
                for c in ("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'",
                          "dumpsys SurfaceFlinger | grep -E 'Display 0|numLayers|flips|isSecure' | head -6"):
                    txt, _ = ser.run(c, maxwait=25)
                    for ln in txt.splitlines():
                        if "console" not in ln:
                            log("  | " + ln.strip())
                for c in ("pidof system_server", "pidof com.android.settings",
                          "getprop init.svc.bootanim"):
                    txt, _ = ser.run(c, maxwait=20)
                    for ln in txt.splitlines():
                        if "console" not in ln and ln.strip():
                            log("  > %s | %s" % (c, ln.strip()))
                log("trigger ram dump")
                open(req, "w").close()
                # 等 dump 完成：tmp 必须先出现，再消失，最终 req 足够大
                tw = time.time()
                started = False
                last = -1
                while time.time() - tw < 300:
                    ser.pump()
                    if os.path.exists(tmp):
                        started = True
                        sz = os.path.getsize(tmp)
                        if sz - last > 200 * 1048576:
                            log("  dump %.1f MB" % (sz / 1048576.0))
                            last = sz
                    elif started and os.path.getsize(req) > 100 * 1048576:
                        log("dump done -> %s (%.1f MB)" % (req, os.path.getsize(req) / 1048576.0))
                        return 0
                    time.sleep(3)
                log("dump timeout")
                return 1
            time.sleep(0.2)
        log("timeout before dump")
        return 1
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        log_f.close()


if __name__ == "__main__":
    sys.exit(main())
