import os
import re
import socket
import sys
import time

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 4446
CMDS = sys.argv[2:] or ["help pmemsave"]

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\[[KD]")


def clean(b):
    t = b.decode("utf-8", "replace")
    t = ANSI.sub("", t)
    return t.replace("\b", "").replace("\r", "")


s = socket.create_connection(("127.0.0.1", PORT), timeout=10)
s.settimeout(0.5)
time.sleep(0.5)
buf = b""
try:
    while True:
        buf += s.recv(65536)
except socket.timeout:
    pass
print("=== banner:", clean(buf)[-200:])

for c in CMDS:
    s.sendall((c + "\n").encode())
    buf = b""
    end = time.time() + 20
    while time.time() < end:
        try:
            d = s.recv(1 << 20)
            buf += d
            if buf.rstrip().endswith(b"(qemu)"):
                break
        except socket.timeout:
            continue
    print("=== %s\n%s" % (c, clean(buf)))
