"""通过 monitor 执行 pmemsave，把客机物理内存导出到文件。"""
import socket
import sys
import time

port = int(sys.argv[1])
pa = sys.argv[2]
size = sys.argv[3]
path = sys.argv[4]

s = socket.create_connection(("127.0.0.1", port), timeout=10)
s.settimeout(1.5)
time.sleep(1.0)
try:
    s.recv(65536)
except socket.timeout:
    pass
cmd = 'pmemsave %s %s "%s"\n' % (pa, size, path.replace("\\", "/"))
print("send:", cmd.strip())
s.sendall(cmd.encode())
t = time.time()
last = t
while time.time() - t < 120:
    try:
        d = s.recv(65536)
        if d:
            print(d.decode("utf-8", "replace").strip()[-200:])
            last = time.time()
    except socket.timeout:
        if time.time() - last > 3:
            break
print("done")
