import os
import socket
import time

s = socket.create_connection(("127.0.0.1", 4446), timeout=10)
s.settimeout(1.0)
time.sleep(0.8)
try:
    print("banner:", s.recv(65536)[-100:])
except Exception as e:
    print("no banner", e)
out = r"D:\study\2026-12-25-14-53-34\qemu_work\ram_test.bin"
if os.path.exists(out):
    os.remove(out)
cmd = 'pmemsave 0x20000000 0x100000 "%s"\n' % out
s.sendall(cmd.encode())
time.sleep(8)
try:
    print("resp:", s.recv(1 << 20)[:300])
except Exception as e:
    print("no resp", e)
print("file:", os.path.exists(out), os.path.getsize(out) if os.path.exists(out) else -1)
