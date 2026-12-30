#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TCC8031 host-side display window (M1).

Shows the VIOC RDMA scanout frames that QEMU publishes into a named shared
memory object (TCC8031_FB_SHM=<name>).  Start QEMU with
`python qemu_work/tcc8031_e2e.py --fb-shm tcc8031fb ...` (or export
TCC8031_FB_SHM yourself) and run this window on the host: frames are pulled
lock-free from the shared mapping (seq odd = copy in flight, even = stable)
and scaled to the window with the correct aspect ratio.

Keys:  Esc / close = quit,  S = save a PNG screenshot of the window.
Mouse: left click is mapped to frame coordinates and printed (M3 hook: sent
to QEMU when --input-addr host:port is given).

Examples:
  python qemu_work/tcc8031_host.py
  python qemu_work/tcc8031_host.py --duration 30 --screenshot shot.png
  python qemu_work/tcc8031_host.py --shm tcc8031fb --max-fps 30
"""

import argparse
import ctypes
import json
import os
import queue
import re
import socket
import struct
import subprocess
import sys
import threading
import time

PKG = "com.humaxdigital.automotive.dn8clauncher"
CARMAIN = "com.humaxdigital.automotive.carmainservice"

# One command per entry: sent after boot, in this order, until the DN8C desktop
# is on screen (M41 recipe).  Each runs through the guest console root shell.
BRINGUP = (
    # The charger driver prints "Fault Check timer ... elapsed" several times a
    # second at a level that survives loglevel=4; at 115200 baud that flood
    # shreds shell replies (`getprop`, `grep /proc/meminfo` came back empty).
    # Turn the console loglevel down to emerg for the session.
    ("quiet-console", "echo 1 > /proc/sys/kernel/printk"),
    # A car head unit sleeps its panel after a few idle minutes; the frame then
    # stops changing and the window looks "dead".  Keep the panel awake.
    ("stay-on", "svc power stayon true"),
    ("no-sleep", "settings put system screen_off_timeout 2147483647"),
    ("mkdir", "mkdir -p /data/local/tmp/gfx"),
    ("clear-wrap", "setprop wrap.%s ''" % PKG),
    # Starting the launcher twice in quick succession (start -> force-stop the
    # dialog -> start again) sometimes leaves no launcher process at all: the
    # second `am start` lands while the first one is still attaching and the
    # activity is dropped.  So: stop it, drop the dialog, then start it and
    # *verify* from the host side that pixels appeared, retrying if not.
    ("stop-launcher", "am force-stop " + PKG),
    ("drop-dialog", "am force-stop " + CARMAIN),
    ("ensure-desktop", "am start -n %s/.HomeActivity" % PKG),
)

# --bt-enable inserts these between "clear-wrap" and "stop-launcher": the
# launcher's HomeApplication.onCreate dies on a null BluetoothAdapter, which is
# null only because Bluetooth was never turned on (`dumpsys bluetooth_manager`
# says "enabled: false / Bluetooth never enabled").
BT_STAGES = (
    ("check-bt-svc", "service check bluetooth_manager"),
    ("bt-on", "svc bluetooth enable; echo BTRC=$?"),
    ("bt-wait", "sleep 40"),
    ("check-bt-ps", "ps -A | grep -i bluetooth"),
    ("check-bt-bm", "dumpsys bluetooth_manager | head -8"),
)

HDR_SIZE = 4096
MAX_W, MAX_H = 4096, 4096
SHM_SIZE = HDR_SIZE + MAX_W * MAX_H * 4
MAGIC = 0x46434354                       # "TCCF" little-endian, see tcc8031.c
HDR_STRUCT = struct.Struct("<IIIIIIIIQ")  # magic ver seq w h stride fmt pushes ts


class FrameSource:
    """Maps the shared memory and reads frames without tearing."""

    def __init__(self, name):
        self.name = name
        if os.name == "nt":
            self._open_win32()
            self._read = self._read_win32
        else:
            self._open_posix()
            self._read = self._read_posix

    def _open_win32(self):
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileMappingW.restype = wintypes.HANDLE
        k32.CreateFileMappingW.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
            wintypes.DWORD, wintypes.LPCWSTR]
        k32.MapViewOfFile.restype = ctypes.c_void_p
        k32.MapViewOfFile.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
            ctypes.c_size_t]
        invalid = wintypes.HANDLE(-1).value
        self._handle = k32.CreateFileMappingW(
            invalid, None, 0x04, SHM_SIZE >> 32, SHM_SIZE & 0xffffffff,
            self.name)
        if not self._handle:
            raise OSError("CreateFileMappingW(%s) failed: %d" %
                          (self.name, ctypes.get_last_error()))
        self._ptr = k32.MapViewOfFile(self._handle, 0x000F001F, 0, 0, SHM_SIZE)
        if not self._ptr:
            raise OSError("MapViewOfFile(%s) failed: %d" %
                          (self.name, ctypes.get_last_error()))

    def _read_win32(self, off, n):
        return ctypes.string_at(self._ptr + off, n)

    def _open_posix(self):
        import mmap
        path = "/dev/shm/" + self.name
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o666)
        os.ftruncate(fd, SHM_SIZE)
        self._map = mmap.mmap(fd, SHM_SIZE)
        os.close(fd)

    def _read_posix(self, off, n):
        return self._map[off:off + n]

    def header(self):
        magic, ver, seq, w, h, stride, fmt, pushes, ts = HDR_STRUCT.unpack(
            self._read(0, HDR_STRUCT.size))
        return {"magic": magic, "version": ver, "seq": seq, "w": w, "h": h,
                "stride": stride, "fmt": fmt, "pushes": pushes, "ts": ts}

    def grab(self, hdr):
        """Copy one stable frame; returns bytes or None if torn in flight."""
        w, h = hdr["w"], hdr["h"]
        if (hdr["magic"] != MAGIC or (hdr["seq"] & 1) or
                not (0 < w <= MAX_W and 0 < h <= MAX_H)):
            return None
        data = self._read(HDR_SIZE, w * h * 4)
        seq_now = struct.unpack("<I", self._read(8, 4))[0]
        if seq_now != hdr["seq"]:
            return None
        return data


def frame_dst(win_w, win_h, fw, fh):
    """Rect (ox, oy, tw, th) of the letterboxed frame inside the window."""
    scale = min(win_w / float(fw), win_h / float(fh))
    tw, th = max(1, int(fw * scale)), max(1, int(fh * scale))
    return (win_w - tw) // 2, (win_h - th) // 2, tw, th


def frame_richness(data):
    """Cheap "is there anything on screen" measure: distinct byte values.

    A uniform black frame gives 1 (all zero) or 2 (alpha 255 + zeros); a real
    UI frame gives dozens.  Sampling every 397 bytes is plenty.
    """
    if not data:
        return 0
    return len(set(data[0::397]))


def pick_font(pygame, size):
    for path in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf",
                 r"C:\Windows\Fonts\consola.ttf"):
        if os.path.exists(path):
            try:
                return pygame.font.Font(path, size)
            except Exception:
                pass
    return pygame.font.SysFont(None, size)


class SerialLink:
    """Guest console over QEMU's serial TCP socket.

    Drains the console stream (so the socket never backs up) and can send
    short shell commands.  Used by M3: a mouse click becomes
    `input tap <x> <y>` on the console, which reaches InputManager as a real
    pointer event even though no touch driver is modelled.
    """

    def __init__(self, addr, logpath=""):
        self.addr = addr
        self.sock = None
        self.tail = b""
        self.booted = False
        self.log = open(logpath, "ab") if logpath else None

    def connect(self, timeout=0.3):
        if self.sock is not None:
            return True
        try:
            host, port = self.addr.rsplit(":", 1)
            s = socket.create_connection((host, int(port)), timeout=timeout)
            s.setblocking(False)
            self.sock = s
            print("[host] serial connected %s" % self.addr, flush=True)
            return True
        except OSError:
            return False

    def pump(self):
        if self.sock is None:
            self.connect()
            if self.sock is None:
                return
        try:
            while True:
                d = self.sock.recv(65536)
                if not d:
                    raise OSError("console closed")
                self.tail = (self.tail + d)[-131072:]
                if b"input tap" in d:
                    # the guest console echoed our injected command: the tap
                    # really reached InputManager (vs. sitting in a dead socket)
                    print("[host] tap echoed by guest", flush=True)
                if not self.booted and b"sys.boot_completed=1" in self.tail:
                    self.booted = True
                if self.log:
                    self.log.write(d)
                    self.log.flush()
        except BlockingIOError:
            pass
        except OSError:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def send(self, text):
        """Write a console command, retrying briefly instead of failing silently.

        The socket is non-blocking, so a partial send used to be swallowed by
        `except OSError` (which also dropped the socket): clicks then looked
        forwarded but never reached the guest.  Retry until the deadline and say
        so when it does not fit.
        """
        if self.sock is None:
            self.connect()
            if self.sock is None:
                print("[host] serial send dropped: no console", flush=True)
                return False
        data = text.encode()
        sent = 0
        deadline = time.time() + 1.0
        while sent < len(data):
            try:
                sent += self.sock.send(data[sent:])
            except BlockingIOError:
                if time.time() > deadline:
                    print("[host] serial send timeout %d/%d bytes"
                          % (sent, len(data)), flush=True)
                    return False
                time.sleep(0.01)
            except OSError as e:
                print("[host] serial send failed: %r" % (e,), flush=True)
                self.sock = None
                return False
        return True

    def getprop(self, name, wait=1.5):
        """Ask the property service through the guest shell (quiet console).

        With loglevel=4 the init "sys.boot_completed=1" printk is no longer
        visible on the console, so boot completion is polled through
        `getprop`; returns the trimmed value or None.
        """
        self.tail = b""
        if not self.send("getprop %s\n" % name):
            return None
        end = time.time() + wait
        while time.time() < end:
            self.pump()
            time.sleep(0.05)
        text = bytes(self.tail).decode("utf-8", "replace").replace("\r", "")
        seg = text.split("getprop " + name)[-1]
        for raw in seg.split("\n")[:12]:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("[") or "tps254900" in line or "goodix" in line:
                continue
            if "console:/" in line:
                line = line.split("console:/")[0].strip()
                if not line:
                    break
            if re.fullmatch(r"[0-9A-Za-z_.\- ]{1,32}", line):
                return line.strip()
        return None

    def run(self, cmd, maxwait=30.0, drain=0.35, quiet=False):
        """Send one shell command and wait for the `console:/` prompt.

        Returns (text, done); text is the console slice with CRs stripped,
        kernel log lines included (callers filter), done is True when the
        prompt came back before maxwait.
        """
        self.tail = b""
        t_send = time.time()
        if not self.send(cmd + "\n"):
            return "", False
        done = False
        end = t_send + maxwait
        # The console echoes the command and only then prints the result and a
        # fresh prompt.  Kernel chatter can follow the prompt, so never test
        # "the tail ends with a prompt": require a prompt that appears *after*
        # the echoed command text.
        marker = cmd.encode()[-24:]
        while time.time() < end:
            self.pump()
            if (time.time() - t_send) > 0.3:
                i_cmd = self.tail.rfind(marker)
                i_pr = self.tail.rfind(b"console:/")
                if i_cmd >= 0 and i_pr > i_cmd:
                    done = True
                    break
            time.sleep(0.05)
        if done:
            t_end = time.time() + drain
            while time.time() < t_end:
                self.pump()
                time.sleep(0.03)
        text = bytes(self.tail).decode("utf-8", "replace").replace("\r", "")
        if not quiet:
            print("[host] shell: %s -> %s" % (cmd, "ok" if done else "timeout"),
                  flush=True)
        return text, done

    def wait_boot(self, timeout, poll=8.0, log=None):
        """Poll sys.boot_completed until it is 1 (or timeout)."""
        t0 = time.time()
        nxt = 0.0
        while time.time() - t0 < timeout:
            self.pump()
            now = time.time()
            if self.booted:
                return True
            if now >= nxt:
                nxt = now + poll
                val = self.getprop("sys.boot_completed", wait=1.2)
                if log:
                    log("probe boot_completed -> %r" % val)
                if val == "1":
                    self.booted = True
                    return True
            time.sleep(0.1)
        return False


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def launch_qemu(shm, logpath, testpattern, mem_mb=2048, dtb="", smp=1):
    """Start QEMU (serial on a free TCP port, frames into shared memory)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import tcc8031_e2e as e2e
    port = free_port()
    env = os.environ.copy()
    env["PATH"] = r"C:\msys64\ucrt64\bin;" + env.get("PATH", "")
    env["TCC8031_FB_SHM"] = shm
    if testpattern:
        env["TCC8031_FB_TESTPATTERN"] = "1"
    # 诊断用：设 TCC8031_MONITOR_PORT=4446 就把 QEMU monitor 开在 TCP 上，
    # 冻住时可以用 mon_probe.py / mon_hist.py 抓双核现场（默认仍是 none）。
    mon_port = os.environ.get("TCC8031_MONITOR_PORT", "").strip()
    monitor = ("tcp:127.0.0.1:%s,server,nowait" % mon_port) if mon_port else "none"
    cmd = [e2e.QEMU, "-machine", "tcc8031", "-cpu", "cortex-a15",
           "-smp", str(int(smp)),
           "-m", str(int(mem_mb)), "-kernel", e2e.KERNEL,
           "-dtb", dtb or e2e.DTB,
           "-drive", "file=%s,if=sd,format=raw" % e2e.DISK,
           "-append", e2e.APPEND,
           "-serial", "tcp:127.0.0.1:%d,server,nowait" % port,
           "-monitor", monitor, "-display", "none", "-no-reboot", "-nographic"]
    logf = open(logpath, "wb") if logpath else subprocess.DEVNULL
    proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT,
                            cwd=e2e.ROOT, env=env)
    print("[host] launched QEMU pid=%d serial=127.0.0.1:%d" %
          (proc.pid, port), flush=True)

    def _watch(p):
        rc = p.wait()
        print("[host] QEMU exited early rc=%r at %s"
              % (rc, time.strftime("%H:%M:%S")), flush=True)

    import threading
    threading.Thread(target=_watch, args=(proc,), daemon=True).start()
    return proc, "127.0.0.1:%d" % port


class TouchSender:
    """M3 hook: forwards clicks to QEMU as JSON lines over TCP."""

    def __init__(self, addr):
        self.addr = addr
        self.sock = None
        self.warned = False

    def tap(self, gx, gy, fw, fh):
        if not self.addr:
            return
        try:
            if self.sock is None:
                host, port = self.addr.rsplit(":", 1)
                self.sock = socket.create_connection((host, int(port)), timeout=1.0)
                self.sock.settimeout(1.0)
            msg = json.dumps({"ev": "tap", "x": gx, "y": gy,
                              "w": fw, "h": fh}) + "\n"
            self.sock.sendall(msg.encode())
        except OSError as e:
            if not self.warned:
                print("[host] touch send failed (%s); will retry" % e, flush=True)
                self.warned = True
            try:
                if self.sock:
                    self.sock.close()
            except OSError:
                pass
            self.sock = None


def main():
    ap = argparse.ArgumentParser(description="TCC8031 host display window")
    ap.add_argument("--shm", default="tcc8031fb",
                    help="shared memory object name (TCC8031_FB_SHM)")
    ap.add_argument("--max-fps", type=float, default=60.0)
    ap.add_argument("--duration", type=float, default=0.0,
                    help="auto-quit after N seconds (0 = run until closed)")
    ap.add_argument("--screenshot", default="",
                    help="save a PNG of the window to this path")
    ap.add_argument("--screenshot-frames", type=int, default=3,
                    help="take the screenshot after this many frames")
    ap.add_argument("--shot-at", type=float, default=0.0,
                    help="save a window PNG once t >= N seconds (0 = off)")
    ap.add_argument("--exit-after-shot", action="store_true",
                    help="quit right after the screenshot is saved")
    ap.add_argument("--wait", type=float, default=90.0,
                    help="give up if no frame arrived within N seconds "
                         "(only enforced when --screenshot is set)")
    ap.add_argument("--smooth", action="store_true",
                    help="smooth scaling (nicer, slower)")
    ap.add_argument("--no-hud", action="store_true")
    ap.add_argument("--input-addr", default="",
                    help="host:port of QEMU input socket (M3 touch hook)")
    ap.add_argument("--serial", default="",
                    help="guest console host:port (QEMU -serial tcp:...); "
                         "mouse clicks are sent as `input tap X Y`")
    ap.add_argument("--serial-log", default="",
                    help="append the guest console stream to this file")
    ap.add_argument("--launch", action="store_true",
                    help="start QEMU for the user (serial TCP + TCC8031_FB_SHM) "
                         "and shut it down when the window closes")
    ap.add_argument("--testpattern", action="store_true",
                    help="with --launch: set TCC8031_FB_TESTPATTERN=1")
    ap.add_argument("--launch-log", default="",
                    help="with --launch: QEMU stdout/stderr capture path")
    ap.add_argument("--auto-tap", default="", metavar="X,Y",
                    help="automation: after the guest has booted, tap frame "
                         "coordinate X,Y once through the normal click path")
    ap.add_argument("--tap-at", type=float, default=0.0, metavar="SEC",
                    help="delay --auto-tap until SEC seconds after start "
                         "(default 0 = 1 s after the first frame)")
    ap.add_argument("--mem", type=int, default=2048,
                    help="with --launch: guest RAM in MB (needs a dtb whose "
                         "memory node is that big, see dtb_mem.py)")
    ap.add_argument("--smp", type=int, default=1,
                    help="with --launch: number of guest CPUs (dtb lists 4; "
                         "PSCI CPU_ON is wired, so >1 is worth retrying)")
    ap.add_argument("--dtb", default="",
                    help="with --launch: override the dtb path")
    ap.add_argument("--bringup", action="store_true",
                    help="with --launch: once booted, run the M41 recipe "
                         "(clear wrap, start launcher, drop the permission "
                         "dialog, start it again) automatically")
    ap.add_argument("--fullscreen", action="store_true",
                    help="start fullscreen (F11 toggles)")
    ap.add_argument("--post-cmd", action="append", default=[], metavar="CMD",
                    help="with --bringup: extra guest shell command run after "
                         "the desktop is up (repeatable, output printed)")
    ap.add_argument("--bt-enable", action="store_true",
                    help="with --bringup: turn Bluetooth on (`svc bluetooth "
                         "enable`) before starting the launcher, and report the "
                         "bluetooth process/manager state")
    ap.add_argument("--late-at", type=float, default=0.0,
                    help="run --late-cmd at t >= N seconds (0 = off)")
    ap.add_argument("--late-cmd", action="append", default=[], metavar="CMD",
                    help="guest shell command to run at --late-at (repeatable)")
    args = ap.parse_args()

    os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
    import pygame

    qemu_proc = None
    serial = None
    if args.launch or args.serial:
        if args.launch:
            logpath = args.launch_log or os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "host_qemu.log")
            qemu_proc, saddr = launch_qemu(args.shm, logpath, args.testpattern,
                                           mem_mb=args.mem, dtb=args.dtb,
                                           smp=args.smp)
            if not args.serial:
                args.serial = saddr
        serial = SerialLink(args.serial, args.serial_log)

    src = FrameSource(args.shm)
    pygame.init()
    pygame.display.set_caption("TCC8031 车机 · 虚拟机窗口")

    info = pygame.display.Info()
    desk_w = info.current_w if info.current_w and info.current_w > 0 else 1280
    desk_h = info.current_h if info.current_h and info.current_h > 0 else 720

    win_w, win_h = 1024, 384
    full = args.fullscreen
    if full:
        win_w, win_h = desk_w, desk_h
        screen = pygame.display.set_mode((win_w, win_h), pygame.FULLSCREEN)
    else:
        screen = pygame.display.set_mode((win_w, win_h), pygame.RESIZABLE)
    font = pick_font(pygame, 15)
    font_big = pick_font(pygame, 20)
    touch = TouchSender(args.input_addr)

    # Console work (boot polling, bring-up, taps) all runs on one worker
    # thread so the window keeps repainting at 60 fps while a shell command
    # takes its 0.5~2 s in the guest.  Nothing else may touch `serial`.
    cmd_q = queue.Queue()
    state = {"stage": "等待串口", "note": "", "tap_check_at": 0.0,
             "last_heal": 0.0, "send_tap": None}

    # --- host-side command file -------------------------------------------
    # The guest console is the only channel into the VM, and it can only be
    # driven by whoever owns the serial socket (this process).  Watch a plain
    # text file next to this script so later steps can push commands without
    # restarting QEMU: write one command per line into host_cmd.txt; the reply
    # of each command is appended to host_cmd_out.txt.
    cmd_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "host_cmd.txt")
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "host_cmd_out.txt")

    def note_out(text):
        try:
            with open(out_path, "a", encoding="utf-8", errors="replace") as f:
                f.write(text)
                f.flush()
        except OSError:
            pass

    def cmd_file_worker():
        while True:
            time.sleep(0.4)
            try:
                if not os.path.exists(cmd_path):
                    continue
                with open(cmd_path, "r", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
                if not raw.strip():
                    continue
                open(cmd_path, "w", encoding="utf-8").close()
            except OSError:
                continue
            for line in raw.split("\n"):
                line = line.strip()
                if line:
                    cmd_q.put(("shell", ("usr", line, 25.0)))

    def serial_worker():
        serial.connect(0.5)
        brought = 0
        while True:
            item = cmd_q.get()
            if item is None:
                return
            kind, payload = item
            if kind == "boot":
                state["stage"] = "等客机启动"
                if serial.booted:
                    continue
                if time.time() < payload:
                    cmd_q.put(("boot", payload))
                    continue
                cmd_q.put(("boot", time.time() + 8.0))
                txt, _ok = serial.run("getprop sys.boot_completed",
                                      maxwait=8.0, quiet=True)
                if any(line.strip() == "1" for line in txt.split("\n")):
                    serial.booted = True
                    print("[host] guest boot_completed=1", flush=True)
                continue
            if kind == "tap":
                gx, gy = payload
                print("[host] tap frame (%d, %d)" % (gx, gy), flush=True)
                touch.tap(gx, gy, hdr["w"], hdr["h"])
                if serial.sock is None:
                    serial.connect(0.3)
                serial.send("input tap %d %d\n" % (gx, gy))
                state["tap_check_at"] = time.time() + 2.5
                continue
            if kind == "shell":
                stage, cmd, wait = payload
                state["stage"] = stage
                state["note"] = cmd
                if stage != "usr":
                    print("[host] bringup: %s (%s)" % (stage, cmd), flush=True)
                if stage == "usr":
                    if not serial.booted:
                        note_out(">>> %s\n<<< not booted yet\n" % cmd)
                        continue
                    txt, ok = serial.run(cmd, maxwait=wait, drain=2.0)
                    NOISE2 = ("tps254900", "goodix-ts", "logdr:", "Fault Check",
                              "goodix")
                    keep = [ln for ln in txt.split("\n")
                            if not any(k in ln for k in NOISE2)]
                    note_out(">>> %s\n%s\n<<< %s\n"
                             % (cmd, "\n".join(keep).strip(),
                                "ok" if ok else "timeout"))
                    continue
                if stage == "ensure-desktop":
                    # Start the activity, then look at the *frames* to decide
                    # whether it really came up: a live desktop is colourful,
                    # a lost/attached-late activity leaves a flat frame.
                    for attempt in range(1, 4):
                        txt, ok = serial.run(cmd, maxwait=wait)
                        t_end = time.time() + 35.0
                        best = 0
                        while time.time() < t_end:
                            serial.pump()
                            best = max(best, state.get("rich", 0))
                            if best >= 6:
                                break
                            time.sleep(0.5)
                        print("[host] ensure-desktop attempt %d: ok=%s richness=%d"
                              % (attempt, ok, best), flush=True)
                        if best >= 6:
                            state["stage"] = "桌面已就绪"
                            break
                        state["stage"] = "桌面未出图，重试 %d" % attempt
                        time.sleep(2.0)
                    if args.post_cmd:
                        for c in args.post_cmd:
                            cmd_q.put(("shell", ("check", c, 60.0)))
                    continue
                txt, ok = serial.run(cmd, maxwait=wait)
                if stage.startswith("check"):
                    NOISE = ("tps254900", "goodix-ts", "logdr:", "console:/",
                             "Fault Check", "Async property child")
                    for line in txt.split("\n"):
                        s = line.strip()
                        if not s or any(k in s for k in NOISE):
                            continue
                        print("[guest] " + s[:200], flush=True)
                continue

    worker = None
    if serial is not None:
        worker = threading.Thread(target=serial_worker, daemon=True)
        worker.start()
        threading.Thread(target=cmd_file_worker, daemon=True).start()
        cmd_q.put(("boot", time.time() + 20.0))

    clock = pygame.time.Clock()
    t0 = time.time()
    first_frame_t = None
    frames = 0
    last_seq = 0
    hdr = None
    surf = None
    surfsize = (0, 0)
    fit_done = False
    want_shot = False
    shot_done = False
    fps = 0.0
    fps_t = time.time()
    fps_n = 0
    next_stats = t0 + 5.0
    hud_text = ""
    hud_surf = None
    # 常驻的第二行提示：这台模型不执行 Mali job，客机画出的任何东西都不会有像素。
    # 有了这行字，看到全黑就不会再被误判成"固件/改包把画面弄坏了"。
    gpu_note = "GL 路径(Mali job)未实现 → 纯 GL 界面黑；开软件UI(ro.kernel.qemu=1+qemu.gles=0)+自写软HWC 才有画面"
    gpu_surf = font.render(gpu_note, True, (240, 190, 120))
    status = "等待 QEMU 帧 ... (TCC8031_FB_SHM=%s)" % args.shm
    status_surf = font_big.render(status, True, (205, 205, 210))

    auto_tap_done = False
    bringup_sent = False
    last_data = None

    def do_tap(gx, gy):
        touch.tap(gx, gy, hdr["w"], hdr["h"])
        if serial is not None:
            cmd_q.put(("tap", (gx, gy)))
        else:
            print("[host] tap frame (%d, %d) (no guest console)" % (gx, gy),
                  flush=True)

    running = True
    rc = 0
    while running:
        now = time.time()
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    running = False
                elif ev.key == pygame.K_F11:
                    full = not full
                    if full:
                        screen = pygame.display.set_mode((desk_w, desk_h),
                                                         pygame.FULLSCREEN)
                        win_w, win_h = desk_w, desk_h
                    else:
                        win_w, win_h = 1024, 384
                        screen = pygame.display.set_mode((win_w, win_h),
                                                         pygame.RESIZABLE)
                elif ev.key == pygame.K_s:
                    path = "tcc_host_%d.png" % int(now)
                    pygame.image.save(screen, path)
                    print("[host] screenshot ->", os.path.abspath(path), flush=True)
            elif ev.type == pygame.VIDEORESIZE:
                win_w, win_h = max(320, ev.w), max(180, ev.h)
                screen = pygame.display.set_mode((win_w, win_h), pygame.RESIZABLE)
            elif (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1
                  and hdr is not None):
                ox, oy, tw, th = frame_dst(win_w, win_h, hdr["w"], hdr["h"])
                x, y = ev.pos
                if ox <= x < ox + tw and oy <= y < oy + th:
                    gx = int((x - ox) * hdr["w"] / tw)
                    gy = int((y - oy) * hdr["h"] / th)
                    gx = min(max(gx, 0), hdr["w"] - 1)
                    gy = min(max(gy, 0), hdr["h"] - 1)
                    do_tap(gx, gy)

        h = src.header()
        if h["magic"] == MAGIC and (h["seq"] & 1) == 0 and h["seq"] != last_seq:
            data = src.grab(h)
            if data is not None:
                last_seq = h["seq"]
                hdr = h
                last_data = data
                state["rich"] = frame_richness(data)
                frames += 1
                fps_n += 1
                if first_frame_t is None:
                    first_frame_t = now
                    if not fit_done and not full:
                        max_w = int(desk_w * 0.85)
                        max_h = int(desk_h * 0.80)
                        s = min(max_w / h["w"], max_h / h["h"], 1.0)
                        win_w, win_h = max(320, int(h["w"] * s)), max(180, int(h["h"] * s))
                        screen = pygame.display.set_mode((win_w, win_h), pygame.RESIZABLE)
                        fit_done = True
                surf = pygame.image.frombuffer(
                    data, (h["w"], h["h"]), "BGRA").convert()
                # Optional horizontal flip for builds that push the scanout
                # rows in reverse order.  Measured: the current build pushes
                # them the right way round (the desktop reads correctly), so
                # the flip is OFF by default; set TCC8031_MIRROR_H=1 to force.
                if os.environ.get("TCC8031_MIRROR_H", "0") == "1":
                    surf = pygame.transform.flip(surf, True, False)
                surfsize = (h["w"], h["h"])
                if args.screenshot and not shot_done and frames >= args.screenshot_frames:
                    want_shot = True

        if (args.auto_tap and not auto_tap_done and frames > 0 and
                first_frame_t is not None and now - first_frame_t >= 1.0 and
                (serial is None or serial.booted) and
                (args.tap_at <= 0.0 or now - t0 >= args.tap_at)):
            auto_tap_done = True
            ax, ay = [int(v) for v in args.auto_tap.split(",")]
            do_tap(ax, ay)

        if (args.bringup and serial is not None and not bringup_sent
                and serial.booted and frames > 0):
            bringup_sent = True
            print("[host] guest booted -> bring-up recipe (M41)", flush=True)
            recipe = list(BRINGUP)
            if os.environ.get("TCC8031_NO_KILL"):
                # The launcher runs as android.uid.system and is the HOME
                # activity: force-stopping it leaves the whole system thrashing
                # (it lands in uninterruptible sleep, ANRs spread, the kernel
                # watchdog reboots around t=700s).  Keep the boot-time launcher
                # untouched and just make sure it is on top.
                recipe = [s for s in recipe
                          if s[0] not in ("stop-launcher", "drop-dialog")]
                print("[host] TCC8031_NO_KILL: keep the running launcher",
                      flush=True)
            if args.bt_enable:
                cut = [i for i, s in enumerate(recipe) if s[0] == "ensure-desktop"][0]
                recipe[cut:cut] = list(BT_STAGES)
            for stage, cmd in recipe:
                cmd_q.put(("shell", (stage, cmd, 55.0)))
            # Diagnostics asked for with --post-cmd are queued *after* the
            # recipe so they see the post-bring-up state (previously they were
            # skipped entirely whenever --bringup was on).
            for c in args.post_cmd:
                cmd_q.put(("shell", ("check", c, 60.0)))

        if (not args.bringup and args.post_cmd and serial is not None
                and not bringup_sent and serial.booted):
            bringup_sent = True
            for c in args.post_cmd:
                cmd_q.put(("shell", ("check", c, 60.0)))

        if (args.late_at and args.late_cmd and serial is not None
                and not state.get("late_sent") and now - t0 >= args.late_at):
            state["late_sent"] = True
            print("[host] late checks at t=%.0fs" % (now - t0), flush=True)
            for c in args.late_cmd:
                cmd_q.put(("shell", ("check", c, 60.0)))

        # Tapping through some dialogs takes the whole window stack away (M40:
        # the screen ends up with only the FB target).  After every tap, look
        # at the newest frame: if it collapsed to a flat colour, restart the
        # desktop instead of leaving a black window.
        if (serial is not None and state["tap_check_at"]
                and now >= state["tap_check_at"]):
            state["tap_check_at"] = 0.0
            rich = frame_richness(last_data)
            print("[host] post-tap frame richness=%d" % rich, flush=True)
            if rich < 6 and now - state["last_heal"] > 10.0:
                state["last_heal"] = now
                print("[host] blank after tap -> wake + restart desktop", flush=True)
                # The goodix touch driver also owns the panel GPIOs
                # (lcd_enable/lcd_reset/lcd_bl_en); when its panel_init fails it
                # powers the panel down and the guest keeps compositing black.
                # Wake it, pin it awake, then relaunch the launcher.
                cmd_q.put(("shell", ("heal-wake",
                                     "input keyevent 224; echo 1 > /sys/devices/platform/lcd/onoff; svc power stayon true",
                                     20.0)))
                cmd_q.put(("shell", ("heal-restart",
                                     "am start -n %s/.HomeActivity" % PKG, 55.0)))

        if surf is not None:
            screen.fill((12, 12, 14))
            fw, fh = surfsize
            ox, oy, tw, th = frame_dst(win_w, win_h, fw, fh)
            if (tw, th) != (fw, fh):
                if args.smooth:
                    scaled = pygame.transform.smoothscale(surf, (tw, th))
                else:
                    scaled = pygame.transform.scale(surf, (tw, th))
            else:
                scaled = surf
            screen.blit(scaled, (ox, oy))
            if not args.no_hud:
                text = "%dx%d · seq %d · %.1f fps · pushes %d" % (
                    fw, fh, last_seq, fps, hdr["pushes"] if hdr else 0)
                if serial is not None:
                    if serial.sock is None:
                        text += " · 串口未连接"
                    elif not serial.booted:
                        text += " · 客机启动中"
                    else:
                        text += " · 客机已启动"
                if state["stage"] and state["stage"] != "等待串口":
                    text += " · " + state["stage"]
                if text != hud_text:
                    hud_text = text
                    hud_surf = font.render(text, True, (230, 230, 235))
                pad = 6
                bg = pygame.Surface((hud_surf.get_width() + pad * 2,
                                     hud_surf.get_height() + pad * 2), pygame.SRCALPHA)
                bg.fill((0, 0, 0, 150))
                screen.blit(bg, (8, 8))
                screen.blit(hud_surf, (8 + pad, 8 + pad))
                y2 = 8 + pad * 2 + hud_surf.get_height()
                bg2 = pygame.Surface((gpu_surf.get_width() + pad * 2,
                                      gpu_surf.get_height() + pad * 2), pygame.SRCALPHA)
                bg2.fill((0, 0, 0, 150))
                screen.blit(bg2, (8, y2))
                screen.blit(gpu_surf, (8 + pad, y2 + pad))
        else:
            screen.fill((12, 12, 14))
            screen.blit(status_surf, ((win_w - status_surf.get_width()) // 2,
                                      (win_h - status_surf.get_height()) // 2))

        pygame.display.flip()

        if want_shot:
            want_shot = False
            shot_done = True
            pygame.image.save(screen, args.screenshot)
            print("[host] screenshot saved after %d frames -> %s" %
                  (frames, os.path.abspath(args.screenshot)), flush=True)
            if args.exit_after_shot:
                running = False

        if (args.shot_at and surf is not None and not shot_done
                and now - t0 >= args.shot_at):
            shot_done = True
            path = args.screenshot or ("tcc_host_%d.png" % int(now))
            pygame.image.save(screen, path)
            print("[host] shot at t=%.0fs -> %s" % (now - t0, os.path.abspath(path)),
                  flush=True)
            if args.exit_after_shot:
                running = False

        if now - fps_t >= 1.0:
            fps = fps_n / (now - fps_t)
            fps_n = 0
            fps_t = now

        if now >= next_stats:
            next_stats = now + 2.0
            print("[host] t=%.1fs frames=%d fps=%.1f seq=%d size=%s pushes=%s" % (
                now - t0, frames, fps, last_seq,
                "%dx%d" % surfsize if surf is not None else "-",
                hdr["pushes"] if hdr else 0), flush=True)

        if (args.screenshot and first_frame_t is None and
                now - t0 > args.wait):
            print("[host] no frame arrived within %.0fs" % args.wait, flush=True)
            rc = 2
            break
        if args.duration and now - t0 >= args.duration:
            break

        clock.tick(args.max_fps)

    pygame.quit()
    cmd_q.put(None)
    if qemu_proc is not None:
        try:
            qemu_proc.terminate()
            qemu_proc.wait(timeout=5)
        except Exception:
            qemu_proc.kill()
        print("[host] QEMU stopped", flush=True)
    print("[host] exit: frames=%d fps=%.1f last_seq=%d shots=%s" %
          (frames, fps, last_seq, shot_done), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
