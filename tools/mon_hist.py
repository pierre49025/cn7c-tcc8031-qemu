"""Sample CPU0/CPU1 PC repeatedly. usage: python mon_hist.py [port]"""
import collections
import re
import socket
import sys
import time

port = int(sys.argv[1]) if len(sys.argv) > 1 else 4444

s = socket.create_connection(("127.0.0.1", port), timeout=10)
s.settimeout(1.5)


def send(cmd, wait=0.5):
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


send("", 1.0)
hist = {0: collections.Counter(), 1: collections.Counter()}
for i in range(60):
    txt = send("info registers -a", 0.5)
    for idx, body in re.findall(r"CPU#(\d+)(.*?)(?=CPU#|\(qemu\)|\Z)", txt, re.S):
        m = re.search(r"R15=([0-9a-f]{8})", body)
        p = re.search(r"PSR=(\w+)", body)
        if m:
            hist[int(idx)][(m.group(1), p.group(1) if p else "?")] += 1
    time.sleep(0.3)

for c in (0, 1):
    print("== CPU%d ==" % c)
    for (pc, psr), n in hist[c].most_common(12):
        print("  %s psr=%s x%d" % (pc, psr, n))
