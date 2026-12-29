"""Run guest shell commands via SerialLink; commands come from a text file.

usage: python dm_cmd.py <disk.img> <cmd_file.txt>

Each line of cmd_file is one shell command (blank lines / #comments skipped).
Results are written to <cmd_file>.out so a long boot does not depend on the
console staying attached to this process.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tcc8031_host as host  # noqa: E402

DTB = os.path.join(os.path.dirname(HERE), ".workbuddy", "main_nousb_3584.dtb")


def log(fp, msg):
    print(msg, flush=True)
    fp.write(msg + "\n")
    fp.flush()


def main():
    disk, listfile = sys.argv[1], sys.argv[2]
    if not os.path.isabs(disk):
        disk = os.path.join(HERE, disk)
    if not os.path.isabs(listfile):
        listfile = os.path.join(HERE, listfile)
    os.environ["TCC8031_DISK"] = disk
    cmds = [l.strip() for l in open(listfile, encoding="utf-8")
            if l.strip() and not l.startswith("#")]
    out = open(listfile + ".out", "w", encoding="utf-8")
    log(out, "[cmd] disk=%s cmds=%d" % (disk, len(cmds)))

    proc, addr = host.launch_qemu("tcc8031run", os.path.join(HERE, "dm_cmd_qemu.log"),
                                  False, mem_mb=3584, dtb=DTB, smp=2)
    ser = host.SerialLink(addr, os.path.join(HERE, "dm_cmd_serial.log"))
    t0 = time.time()
    while time.time() - t0 < 420:
        ser.pump()
        if b"console:/" in ser.tail:
            break
        time.sleep(0.2)
    log(out, "[cmd] console at %.0fs" % (time.time() - t0))
    ser.run("echo 1 > /proc/sys/kernel/printk", maxwait=10, quiet=True)

    t1 = time.time()
    up = False
    while time.time() - t1 < 480:
        txt, _ = ser.run("service check package", maxwait=20, quiet=True)
        if "found" in txt and "not found" not in txt:
            up = True
            break
        time.sleep(6)
    log(out, "[cmd] package service ready=%s at %.0fs" % (up, time.time() - t1))

    for c in cmds:
        txt, done = ser.run(c, maxwait=90)
        marker = c[-24:]
        body = txt.split(marker)[-1] if marker in txt else txt
        log(out, "\n=== $ %s (done=%s)\n%s" % (c, done, body.strip()[-4000:]))
    log(out, "\n[cmd] all done")
    proc.kill()
    if ser.log:
        ser.log.close()
    out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
