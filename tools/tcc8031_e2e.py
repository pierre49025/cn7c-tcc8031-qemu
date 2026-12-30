#!/usr/bin/env python3
"""One-click boot / soak regression runner for the TCC8031 QEMU model.

Everything needed to reproduce a run and decide PASS/FAIL lives in this file:

  * boots Android 9 on the modelled board with the known-good command line;
  * talks to the guest console over the emulated PL011 serial port (TCP) using
    only SHORT commands (the guest console is spammed by tps254900/goodix
    kernel log lines and its line editor corrupts long command lines);
  * decides boot completion from the guest kernel log (init action
    "sys.boot_completed=1"), optionally confirming with "getprop";
  * counts the failure markers that the Mali / VIOC models used to hit
    (Hard-Stopped, Spurious interrupt, GPU fault, tcc_setup_interrupt timed_out,
    SIGSEGV) and reports job throughput;
  * supports a long soak (keep running after boot, health-probe every minute);
  * can save the last scanout frame as a PPM (requires the QEMU binary built
    from hw/arm/tcc8031.c with the RDMA capture model).

Usage:
  python tcc8031_e2e.py                 # boot check only (~4 min)
  python tcc8031_e2e.py --soak-minutes 30
  python tcc8031_e2e.py --mali-delay-ms 20 --vioc-delay-ms 5 --fb-out fb.ppm
  python tcc8031_e2e.py --no-serial-confirm     # log marker only
Exit code: 0 on PASS, 1 on FAIL, 2 on harness error.
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "qemu_work")
QEMU = os.environ.get("TCC8031_QEMU") or os.path.join(ROOT, "qemu-src", "build", "qemu-system-arm.exe")
KERNEL = os.path.join(ROOT, ".workbuddy", "main_zImage")
DTB = os.path.join(ROOT, ".workbuddy", "main.dtb")
DISK = os.environ.get("TCC8031_DISK") or os.path.join(WORK, "system_emmc.img")
APPEND_BASE = ("root=PARTUUID=a5e2c1d4-6b7f-4e8a-9c3d-1f2e3d4c5b6a rootwait rw "
               "init=/init console=ttyAMA0,115200 androidboot.selinux=permissive")
# Console loglevel.  The guest drivers (tps254900 charger, goodix-ts, tca
# display) print at info level every ~100 ms; at 115200 baud that saturates
# the UART and shreds interactive shell output / command lines.  loglevel=4
# keeps only err/crit/alert/emerg printks (panic, Oops, "Disabling IRQ #",
# "nobody cared" still visible) and makes the console usable for `input tap`,
# `dumpsys`, `getprop`.  Pass 7 (or TCC8031_KERNEL_LOGLEVEL=7) for the old
# fully verbose console.
KERNEL_LOGLEVEL = int(os.environ.get("TCC8031_KERNEL_LOGLEVEL", "4"))
APPEND = APPEND_BASE + " loglevel=%d" % KERNEL_LOGLEVEL

ERROR_MARKERS = {
    "hard_stopped": "Hard-Stopped",
    "spurious": "Spurious interrupt",
    "gpu_fault": "GPU fault",
    "disp_timeout": "timed_out",
    "sigsegv": "signal 11",
    "fatal_signal": "Fatal signal",
    "kernel_panic": "Kernel panic",
    "oops": "Internal error",
    "irq_disabled": "Disabling IRQ",
    "irq_nobody_cared": "nobody cared",
}
BOOTVAL_RE = re.compile(r"^[01]$")
ANIM_RE = re.compile(r"^(running|stopped)$")


class Serial:
    """Line-oriented reader for the guest console (PL011 -> TCP)."""

    def __init__(self, port, timeout=60):
        self.sock = None
        self.buf = bytearray()
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), 0.5)
                self.sock.setblocking(False)
                return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("could not connect to QEMU serial port %d" % port)

    @property
    def text(self):
        return self.buf.decode("utf-8", "replace").replace("\r", "")

    def pump(self, seconds):
        """Read whatever arrives during `seconds`."""
        end = time.time() + seconds
        while True:
            left = end - time.time()
            if left <= 0:
                break
            self.sock.settimeout(min(0.5, left))
            try:
                chunk = self.sock.recv(65536)
                if chunk:
                    self.buf.extend(chunk)
                    # keep the buffer bounded (only the tail matters for
                    # short-command responses; full transcript is in the log)
                    if len(self.buf) > 64 * 1024 * 1024:
                        del self.buf[:32 * 1024 * 1024]
            except (socket.timeout, OSError):
                pass

    def send(self, line, wait=2.0):
        self.sock.sendall((line + "\n").encode())
        self.pump(wait)

    def getprop(self, name, wait=2.5, expect=None):
        """Run a short `getprop <name>` and return the echoed value or None.

        The console is noisy, so the answer is searched for as a standalone
        line after the last echo of the command; a bare prompt line ends the
        search.  Only short commands are used: the guest line editor is
        damaged by interleaved kernel log lines on long command lines.
        If `expect` (a compiled regex) is given, only a matching value is
        returned: anything else is treated as console noise (this prevents a
        stray kernel-log word such as "completed" from being reported as the
        property value).
        """
        cmd = "getprop " + name
        marker = len(self.buf)
        self.sock.sendall((cmd + "\n").encode())
        self.pump(wait)
        seg = bytes(self.buf[marker:]).decode("utf-8", "replace").replace("\r", "")
        seg = seg.split(cmd)[-1]
        for raw in seg.split("\n")[:14]:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("["):
                continue          # kernel-log noise interleaved in the reply
            # strip a kernel log prefix/suffix glued to the answer, e.g.
            # "1[  123.456789] tps254900_charger ..."
            line = re.split(r"\[\s*\d+\.\d+\]", line)[0].strip()
            if not line or "tps254900" in line or "goodix" in line:
                continue
            if "console:/" in line:
                # prompt: strip trailing prompt decorations and take the
                # text in front of it
                line = line.split("console:/")[0].strip()
                if not line:
                    break
            m = re.match(r"^([0-9A-Za-z_.\- ]{1,32})$", line)
            if m:
                val = m.group(1).strip()
                if expect is not None and not expect.match(val):
                    continue
                return val
        return None

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass


def free_port(start=4570):
    for port in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no free TCP port for the serial console")


def scan(text):
    stats = {k: text.count(v) for k, v in ERROR_MARKERS.items()}
    stats["job_done"] = text.count("job done")
    stats["boot_marker"] = text.count("processing action (sys.boot_completed=1")
    stats["soft_stop"] = text.count("soft-stop")
    stats["hard_stop_cmd"] = text.count("hard-stop")
    stats["guest_reboot"] = text.count("reboot: Restarting system")
    stats["powerctl"] = text.count("sys.powerctl")
    return stats


def build_cmd(args, port):
    cmd = [
        QEMU, "-machine", "tcc8031", "-cpu", "cortex-a15", "-smp", "1",
        "-m", "2048", "-kernel", KERNEL, "-dtb", DTB,
        "-drive", "file=%s,if=sd,format=raw" % DISK,
        "-append", APPEND,
        "-serial", "tcp:127.0.0.1:%d,server,nowait" % port,
        "-monitor", "none", "-display", "none", "-no-reboot", "-nographic",
    ]
    return cmd


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", default=os.path.join(WORK, "e2e_qemu.log"),
                    help="QEMU stdout/stderr capture (mali/vioc traces go here)")
    ap.add_argument("--transcript", default=os.path.join(WORK, "e2e_serial.txt"),
                    help="raw guest console transcript")
    ap.add_argument("--summary", default=os.path.join(WORK, "e2e_summary.json"),
                    help="machine-readable result")
    ap.add_argument("--boot-timeout", type=int, default=420,
                    help="seconds to wait for sys.boot_completed (default 420)")
    ap.add_argument("--soak-minutes", type=float, default=0,
                    help="keep running this long after boot (stability soak)")
    ap.add_argument("--soak-timeout", type=int, default=3600,
                    help="hard cap for the whole run in seconds (default 3600)")
    ap.add_argument("--mali-delay-ms", type=int, default=None,
                    help="TCC8031_MALI_JOB_DELAY_MS for the run")
    ap.add_argument("--vioc-delay-ms", type=int, default=None,
                    help="TCC8031_VIOC_FRAME_DELAY_MS for the run")
    ap.add_argument("--fb-out", default=None,
                    help="save the last scanout frame (PPM) to this path")
    ap.add_argument("--fb-shm", default=None, metavar="NAME",
                    help="publish scanout frames to a named shared memory "
                         "object for qemu_work/tcc8031_host.py "
                         "(sets TCC8031_FB_SHM=NAME)")
    ap.add_argument("--mali-log", action="store_true",
                    help="enable TCC8031_MALI_LOG")
    ap.add_argument("--vioc-log", action="store_true",
                    help="enable TCC8031_VIOC_LOG")
    ap.add_argument("--mmu-log", action="store_true",
                    help="enable TCC8031_MALI_MMU_LOG")
    ap.add_argument("--parse", action="store_true",
                    help="enable TCC8031_MALI_PARSE (dump decoded job chains)")
    ap.add_argument("--no-serial-confirm", action="store_true",
                    help="trust the kernel log marker, skip `getprop`")
    ap.add_argument("--no-boot-check", action="store_true",
                    help="skip boot_completed check entirely (pure soak)")
    ap.add_argument("--paint-test", action="store_true",
                    help="after boot, make the guest paint /dev/fb0 from CPU "
                         "(cat /dev/urandom) to prove the scanout capture path "
                         "(note: needs a guest shell allowed to write /dev/fb0)")
    ap.add_argument("--testpattern", action="store_true",
                    help="enable TCC8031_FB_TESTPATTERN: the model writes one "
                         "synthetic gradient frame into the scanout buffer the "
                         "first time it captures an all-black frame, validating "
                         "capture + PPM encoding (synthetic, not guest-rendered)")
    ap.add_argument("--stop-on-error", action="store_true",
                    help="abort as soon as an error marker appears")
    ap.add_argument("--kernel-loglevel", type=int, default=None,
                    help="console loglevel passed on the kernel cmdline "
                         "(default 4; 7 = old fully verbose console)")
    args = ap.parse_args()

    global APPEND
    if args.kernel_loglevel is not None:
        APPEND = APPEND_BASE + (" loglevel=%d" % args.kernel_loglevel
                                if args.kernel_loglevel < 7 else "")
        print("[e2e] kernel cmdline:", APPEND, flush=True)

    for path in (QEMU, KERNEL, DTB, DISK):
        if not os.path.exists(path):
            print("missing required file:", path)
            return 2

    env = os.environ.copy()
    env["PATH"] = r"C:\msys64\ucrt64\bin;" + env.get("PATH", "")
    if args.mali_delay_ms is not None:
        env["TCC8031_MALI_JOB_DELAY_MS"] = str(args.mali_delay_ms)
    if args.vioc_delay_ms is not None:
        env["TCC8031_VIOC_FRAME_DELAY_MS"] = str(args.vioc_delay_ms)
    if args.fb_out:
        env["TCC8031_FB_DUMP"] = os.path.abspath(args.fb_out)
    if args.fb_shm:
        env["TCC8031_FB_SHM"] = args.fb_shm
    if args.testpattern:
        env["TCC8031_FB_TESTPATTERN"] = "1"
    for flag, name in ((args.mali_log, "TCC8031_MALI_LOG"),
                       (args.vioc_log, "TCC8031_VIOC_LOG"),
                       (args.mmu_log, "TCC8031_MALI_MMU_LOG"),
                       (args.parse, "TCC8031_MALI_PARSE")):
        if flag:
            env[name] = "1"

    port = free_port()
    cmd = build_cmd(args, port)
    t0 = time.time()
    result = {"ok": False, "reason": "", "boot_seconds": None,
              "wall_seconds": None, "stats": {}, "args": vars(args)}

    def wall():
        return round(time.time() - t0, 1)

    print("[e2e] starting QEMU (port %d, log %s)" % (port, args.log), flush=True)
    logf = open(args.log, "wb")
    proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT,
                            cwd=ROOT, env=env)
    ser = None
    st = {}
    try:
        try:
            ser = Serial(port, timeout=60)
        except RuntimeError as e:
            result["reason"] = str(e)
            return finish(args, proc, ser, logf, result, t0)
        print("[e2e] serial connected at %.1fs" % wall(), flush=True)

        booted = args.no_boot_check
        boot_via = "skipped" if booted else None
        next_status = time.time() + 20
        soak_end = None
        last_health = 0.0
        last_boot_probe = 0.0
        probe_cycles = 0
        tr_fp = open(args.transcript, "wb")
        written = 0

        def merged_stats():
            sm = {}
            for src in (ser.text, log_tail()):
                if not src:
                    continue
                for k, v in scan(src).items():
                    sm[k] = sm.get(k, 0) + v
            return sm

        def log_tail():
            try:
                with open(args.log, "rb") as lf:
                    return lf.read().decode("utf-8", "replace")
            except OSError:
                return ""

        def last_line():
            lines = [l for l in ser.text.split("\n") if l.strip()]
            return lines[-1][-110:] if lines else ""

        while True:
            ser.pump(1.0)
            now = time.time()
            if len(ser.buf) > written:
                tr_fp.write(bytes(ser.buf[written:]))
                tr_fp.flush()
                written = len(ser.buf)
            text = ser.text
            st = merged_stats()

            if not booted:
                # Path 1: guest init log line (may be garbled by console noise)
                if st["boot_marker"] > 0:
                    booted = True
                    boot_via = "kernel-log"
                    result["boot_seconds"] = wall()
                # Path 2: shell is up -> ask the property service directly.
                # Only short commands: the console line editor breaks on
                # long lines when kernel log noise interleaves.
                elif "console:/ $" in text and now - last_boot_probe >= 10:
                    last_boot_probe = now
                    val = ser.getprop("sys.boot_completed", wait=2.5,
                                      expect=BOOTVAL_RE)
                    if val == "1":
                        # confirm once: a stray "1" from console noise must not
                        # be mistaken for boot completion
                        ser.pump(0.5)
                        val2 = ser.getprop("sys.boot_completed", wait=2.5,
                                           expect=BOOTVAL_RE)
                        val = "1" if val2 == "1" else "1?!%r" % val2
                    print("[e2e] probe getprop sys.boot_completed -> %r (t=%.0fs)"
                          % (val, wall()), flush=True)
                    if val == "1":
                        booted = True
                        boot_via = "getprop"
                        result["boot_seconds"] = wall()
                        result["getprop_boot_completed"] = val
                if booted:
                    result["boot_via"] = boot_via
                    print("[e2e] BOOT detected (%s) at %.1fs" % (boot_via, wall()),
                          flush=True)
                    if not args.no_serial_confirm and boot_via != "getprop":
                        val = None
                        for _ in range(6):
                            val = ser.getprop("sys.boot_completed", wait=2.5,
                                              expect=BOOTVAL_RE)
                            if val == "1":
                                break
                            ser.pump(2.0)
                        result["getprop_boot_completed"] = val
                        print("[e2e] getprop confirm -> %r" % val, flush=True)
                    if args.paint_test:
                        # Short command: guest shell line editing is only
                        # reliable for short lines (kernel log noise).
                        ser.send("cat /dev/urandom > /dev/fb0", wait=0.3)
                        ser.pump(0.8)
                        try:
                            ser.sock.sendall(b"\x03")
                        except OSError:
                            pass
                        ser.pump(1.0)
                        tail = ser.text[-1500:]
                        if "Permission denied" in tail:
                            print("[e2e] paint-test: guest shell cannot write "
                                  "/dev/fb0 (uid 2000, Permission denied); "
                                  "use --testpattern for a model-side capture "
                                  "self-test", flush=True)
                        else:
                            print("[e2e] paint-test command sent to guest",
                                  flush=True)
                        time.sleep(1.0)
                        ser.pump(1.5)
                    if args.soak_minutes > 0:
                        soak_end = time.time() + args.soak_minutes * 60
                        print("[e2e] entering soak for %.1f min (until wall %.0fs)"
                              % (args.soak_minutes, soak_end - t0), flush=True)
                    else:
                        break

            if args.stop_on_error and any(st[k] for k in ERROR_MARKERS):
                result["reason"] = "error marker observed"
                break

            if now >= next_status:
                next_status = now + 30
                print("[e2e] t=%.0fs jobs=%d stops=%d errs=%s booted=%s | %s"
                      % (wall(), st["job_done"], st["soft_stop"],
                         {k: st[k] for k in ERROR_MARKERS if st[k]}, booted,
                         last_line()),
                      flush=True)

            if not booted and wall() > args.boot_timeout:
                result["reason"] = "boot timeout (%ds, no boot_completed)" % args.boot_timeout
                break

            if booted and soak_end is not None:
                # periodic health probe over the console (short commands only)
                if now - last_health > 60 and now < soak_end:
                    last_health = now
                    probe_cycles += 1
                    v = ser.getprop("sys.boot_completed", wait=2.0,
                                    expect=BOOTVAL_RE)
                    anim = ser.getprop("init.svc.bootanim", wait=2.0,
                                       expect=ANIM_RE)
                    hs = merged_stats()
                    print("[e2e] soak probe #%d t=%.0fs boot_completed=%r "
                          "bootanim=%r jobs=%d errs=%s"
                          % (probe_cycles, wall(), v, anim, hs["job_done"],
                             {k: hs[k] for k in ERROR_MARKERS if hs[k]}),
                          flush=True)
                if now >= soak_end:
                    break

            if wall() > args.soak_timeout:
                result["reason"] = "hard wall-clock cap hit"
                break

            if proc.poll() is not None:
                result["reason"] = "QEMU exited early (rc=%s)" % proc.returncode
                result["early_exit"] = True
                break
        tr_fp.close()
    finally:
        if ser:
            st = {}
            for src in (ser.text,):
                for k, v in scan(src).items():
                    st[k] = st.get(k, 0) + v
            try:
                with open(args.log, "rb") as lf:
                    for k, v in scan(lf.read().decode("utf-8", "replace")).items():
                        st[k] = st.get(k, 0) + v
            except OSError:
                pass
        result["stats"] = st
        result["wall_seconds"] = wall()

    # PASS/FAIL
    errs = {k: st.get(k, 0) for k in ERROR_MARKERS if st.get(k, 0)}
    boot_ok = args.no_boot_check or result.get("boot_via") in ("getprop", "kernel-log")
    result["errors"] = errs
    if not boot_ok:
        result["reason"] = result["reason"] or "boot_completed not detected"
    elif result.get("early_exit"):
        # The guest went away before the run finished (e.g. system_server
        # requested a reboot and -no-reboot made QEMU exit 0).  Model error
        # markers may all be zero, but an unfinished soak is NOT a pass.
        result["ok"] = False
        if st.get("guest_reboot") or st.get("powerctl"):
            result["reason"] = ("guest-initiated reboot/shutdown before run "
                                "completed (%s)" % result["reason"])
        else:
            result["reason"] = "QEMU exited before run completed (%s)" % result["reason"]
    elif errs:
        result["reason"] = result["reason"] or "error markers present"
    else:
        result["ok"] = True
        result["reason"] = result["reason"] or "clean"
    return finish(args, proc, ser, logf, result, t0)

def finish(args, proc, ser, logf, result, t0):
    if ser:
        try:
            with open(args.transcript, "wb") as f:
                f.write(bytes(ser.buf))
        except OSError:
            pass
        ser.close()
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    logf.close()
    result["wall_seconds"] = round(time.time() - t0, 1)
    fb_info = None
    if args.fb_out and os.path.exists(args.fb_out):
        try:
            raw = open(args.fb_out, "rb").read()
            i = raw.index(b"255\n") + 4
            px = raw[i:]
            nz = sum(1 for k in range(0, len(px), 3)
                     if px[k] or px[k + 1] or px[k + 2])
            fb_info = ("frame saved: %s %d bytes; non-black pixels: %d"
                       % (args.fb_out, len(raw), nz))
            result["fb_nonzero_pixels"] = nz
        except Exception as e:  # noqa
            fb_info = ("frame saved: %s %d bytes; nonzero check failed: %r"
                       % (args.fb_out, os.path.getsize(args.fb_out), e))
    elif args.fb_out:
        fb_info = "frame saved: none"
    with open(args.summary, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print("\n==== SUMMARY ====")
    print("PASS" if result["ok"] else "FAIL", "-", result["reason"])
    print("boot marker at: %s s; wall: %s s" % (result.get("boot_seconds"),
                                               result["wall_seconds"]))
    print("stats:", json.dumps(result.get("stats", {}), ensure_ascii=False))
    print(fb_info or "frame saved: none")
    print("qemu log:", args.log)
    print("transcript:", args.transcript)
    print("summary json:", args.summary)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
