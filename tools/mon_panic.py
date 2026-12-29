"""抓 CPU0 的当前寄存器，并把它引用的字符串读出来（用于解 panic 现场）。"""
import re
import socket
import sys
import time

s = socket.create_connection(("127.0.0.1", 4444), timeout=10)
s.settimeout(1.5)


def send(cmd, wait=1.0):
    s.sendall((cmd + "\n").encode())
    buf = b""
    end = time.time() + wait
    while time.time() < end:
        try:
            d = s.recv(1 << 16)
            if not d:
                break
            buf += d
        except socket.timeout:
            break
    return buf.decode("utf-8", "replace")


send("", 1.2)
txt = send("info registers -a", 3.0)
blocks = re.findall(r"CPU#(\d+)\s*((?:.|\n)*?)PSR=", txt)
for idx, body in blocks:
    regs = dict((k, v) for k, v in re.findall(r"R(\d\d)=([0-9a-f]{8})", body))
    print("CPU#%s" % idx, " ".join("r%s=%s" % (k, regs[k]) for k in sorted(regs)[:13]))
    if idx != "0":
        continue
    for k in ("00", "01", "02", "03"):
        if k not in regs:
            continue
        addr = int(regs[k], 16)
        if not (0xc0000000 <= addr < 0xc2000000):
            continue
        out = send("x /80cb 0x%08x" % addr, 1.5)
        chars = "".join(re.findall(r"'(.?)'", out))
        print("  r%s->0x%08x : %r" % (k, addr, chars[:120]))
