"""通过 QEMU monitor TCP 端口抓双核寄存器快照。

用法: python mon_probe.py <port> <outfile> [cmd1 cmd2 ...]
"""
import socket
import sys
import time

port = int(sys.argv[1]) if len(sys.argv) > 1 else 4444
out = sys.argv[2] if len(sys.argv) > 2 else "mon_probe.txt"
cmds = sys.argv[3:] or ["info registers"]

s = socket.create_connection(("127.0.0.1", port), timeout=10)
s.settimeout(2.0)


def drain(t=1.0):
    buf = b""
    end = time.time() + t
    while time.time() < end:
        try:
            d = s.recv(65536)
            if not d:
                break
            buf += d
        except socket.timeout:
            break
    return buf.decode("utf-8", "replace")


banner = drain(1.5)
text = [banner]
for c in cmds:
    s.sendall((c + "\n").encode())
    text.append("\n### " + c + "\n" + drain(2.5))

data = "".join(text)
open(out, "w", encoding="utf-8").write(data)
print(data[:4000])
