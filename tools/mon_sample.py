"""连续采样双核 PC，判断哪个核在动。"""
import re
import socket
import time

s = socket.create_connection(("127.0.0.1", 4444), timeout=10)
s.settimeout(2.0)


def send(cmd, wait=2.0):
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


send("", 1.5)
for i in range(5):
    txt = send("info registers -a", 3.0)
    cpus = re.findall(r"CPU#(\d+)(.*?)PSR=(\w+)", txt, re.S)
    out = []
    for idx, body, psr in cpus:
        pc = re.search(r"R1[45]=([0-9a-f]{8})", body)
        lr = re.search(r"R14=([0-9a-f]{8})", body)
        out.append("cpu%s pc=%s lr=%s psr=%s" % (idx, pc.group(1) if pc else "?", lr.group(1) if lr else "?", psr))
    jit = send("info jit", 2.0)
    tb = re.findall(r"TB count\s+(\d+)", jit)
    print(i, " | ".join(out), "| tb=", tb[:1])
    time.sleep(4)
