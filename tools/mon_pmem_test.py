import os
import socket
import time

PORT = 4446
out = r"D:\study\2026-12-25-14-53-34\qemu_work\ram_t16.bin"
if os.path.exists(out):
    os.remove(out)
s = socket.create_connection(("127.0.0.1", PORT), timeout=10)
s.settimeout(1.0)
t0 = time.time()
try:
    print("banner", s.recv(65536)[-60:])
except Exception as e:
    print("no banner", e)
s.sendall(('pmemsave 0x20000000 0x1000000 "%s"\n' % out).encode())
for i in range(120):
    time.sleep(0.5)
    if os.path.exists(out):
        sz = os.path.getsize(out)
        if sz == 0x1000000:
            print("done in %.1fs" % (time.time() - t0), sz)
            break
        if i % 10 == 0:
            print("  正在写 %d" % sz)
else:
    print("超时", os.path.getsize(out) if os.path.exists(out) else -1)
