import socket
import time

s = socket.create_connection(("127.0.0.1", 4446), timeout=10)
s.settimeout(1.0)


def read(t=2.0):
    buf = b""
    end = time.time() + t
    while time.time() < end:
        try:
            buf += s.recv(65536)
        except socket.timeout:
            break
    return buf


print("A:", read(2))
s.sendall(b"\n")
print("B:", read(2))
s.sendall(b"info status\n")
print("C:", read(3))
s.sendall(b"info registers\n")
print("D:", read(4)[:300])
