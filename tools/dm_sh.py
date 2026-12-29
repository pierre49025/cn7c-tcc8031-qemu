"""Direct guest shell over QEMU serial TCP, no pygame / no Android init.

Boots the disk image with init=/system/bin/sh so PID 1 is mksh on ttyAMA0.
That gives a root shell before Android init, which is enough to prove the
image itself is readable by the *guest* kernel (not just by our Python
ext4 reader) and to mount /data and inspect what the earlier Android boot
left behind.

usage: python dm_sh.py emmc_mix.img "ls -l /app" "mount -t ext4 /dev/mmcblk0p3 /data" ...
"""
import os
import re
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
QEMU = os.path.join(ROOT, "qemu-src", "build", "qemu-system-arm.exe")
KERNEL = os.path.join(ROOT, ".workbuddy", "main_zImage")
DTB = os.path.join(ROOT, ".workbuddy", "main_nousb_3584.dtb")
APPEND = ("root=PARTUUID=a5e2c1d4-6b7f-4e8a-9c3d-1f2e3d4c5b6a rootwait rw "
          "init=/init console=ttyAMA0,115200 androidboot.selinux=permissive "
          "androidboot.selinux=permissive loglevel=%s"
          % os.environ.get("TCC8031_KERNEL_LOGLEVEL", "4"))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def launch(disk, mem=3584, smp=2, log="dm_sh_qemu.log"):
    port = free_port()
    cmd = [QEMU, "-machine", "tcc8031", "-cpu", "cortex-a15",
           "-smp", str(smp), "-m", str(mem), "-kernel", KERNEL, "-dtb", DTB,
           "-drive", "file=%s,if=sd,format=raw" % disk,
           "-append", APPEND,
           "-serial", "tcp:127.0.0.1:%d,server,nowait" % port,
           "-monitor", "none", "-display", "none", "-no-reboot", "-nographic"]
    logf = open(os.path.join(HERE, log), "wb")
    env = os.environ.copy()
    env["PATH"] = r"C:\msys64\ucrt64\bin;" + env.get("PATH", "")
    env["TCC8031_FB_SHM"] = "tcc8031sh"
    env["TCC8031_FB_PERIOD_MS"] = "1000"
    proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT,
                            cwd=ROOT, env=env)
    print("[sh] qemu pid=%d serial port=%d" % (proc.pid, port), flush=True)
    return proc, port


class Console:
    def __init__(self, port, timeout=15.0):
        self.sock = None
        self.buf = b""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), 1.0)
                break
            except OSError:
                time.sleep(0.3)
        if self.sock is None:
            raise SystemExit("[sh] cannot connect serial")
        self.sock.settimeout(0.4)

    def pump(self, seconds):
        out = b""
        end = time.time() + seconds
        while time.time() < end:
            try:
                d = self.sock.recv(65536)
                if not d:
                    break
                out += d
            except socket.timeout:
                continue
            except OSError:
                break
        self.buf += out
        return out.decode("utf-8", "replace")

    PROMPT = re.compile(r"[:/$#] ?[#$] ?$")

    def wait_prompt(self, seconds=40.0):
        end = time.time() + seconds
        text = ""
        while time.time() < end:
            text += self.pump(0.5)
            flat = text.replace("\r", "")
            if "console:/" in flat[-400:]:
                # 内核 loglevel 高时 printk 会和提示符挤在同一行，别要求行尾匹配
                self.pump(0.5)
                return text, True
            if self.PROMPT.search(flat[-80:]):
                return text, True
        return text, False

    def run(self, cmd, wait=25.0):
        self.sock.sendall((cmd + "\n").encode())
        text = ""
        end = time.time() + wait
        while time.time() < end:
            chunk = self.pump(0.5)
            text += chunk
            tail = text.replace("\r", "")
            if self.PROMPT.search(tail[-80:]):
                break
        return text

    def wait_boot(self, cap=480.0):
        """Block until system_server is really up (package service exists)."""
        t0 = time.time()
        while time.time() - t0 < cap:
            out = self.run("getprop sys.boot_completed; service check package", wait=20)
            body = out.split("\r\n")[-1] if "\r\n" in out else out
            if "found" in body and re.search(r"(^|\n)1\s*(\n|$)", out.replace("\r", "")):
                print("[sh] system_server up at %.0fs" % (time.time() - t0), flush=True)
                return True
            time.sleep(5)
        print("[sh] system_server never came up within %.0fs" % cap, flush=True)
        return False


def main():
    disk = sys.argv[1]
    cmds = sys.argv[2:]
    if not os.path.isabs(disk):
        disk = os.path.join(HERE, disk)
    proc, port = launch(disk)
    con = Console(port)
    print("[sh] connected, waiting for kernel + shell ...", flush=True)
    text, ok = con.wait_prompt(240)
    print("[sh] boot output >>>")
    print(text[-4000:])
    print("<<< prompt=%r" % ok)
    if not ok:
        proc.kill()
        return 1
    con.wait_boot()
    for c in cmds:
        print("\n[sh] $ %s" % c, flush=True)
        out = con.run(c, wait=30)
        print(out[-4000:], flush=True)
    print("\n[sh] done; killing qemu", flush=True)
    proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
