#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全 RAM 扫关键字符串（判断 /init 载荷是否已解密）。"""
import os
import socket
import sys
import time

PORT = 4446
CHUNK = 128 * 1024 * 1024
RAM_BASE = 0x20000000
RAM_SIZE = 3584 * 1024 * 1024
OUT = "D:/study/2026-12-25-14-53-34/qemu_work/ram_s.bin"

KW = [b"ProjectedEnabledActivity", b"CarPlayActivity", b"CarPlayService",
      b"com/humaxdigital/carplay", b"com.humaxdigital.carplay",
      b"CarPlayFirstConnectDialog", b"carplay_keys"]


def dump(addr, size, path):
    p = path.replace("\\", "/")
    if os.path.exists(p):
        os.remove(p)
    s = socket.create_connection(("127.0.0.1", PORT), timeout=15)
    s.settimeout(1.5)
    time.sleep(0.4)
    try:
        s.recv(65536)
    except socket.timeout:
        pass
    s.sendall(('pmemsave 0x%x 0x%x "%s"\n' % (addr, size, p)).encode())
    t0 = time.time()
    ok = False
    while time.time() - t0 < 240:
        if os.path.exists(p) and os.path.getsize(p) == size:
            ok = True
            break
        time.sleep(0.3)
    s.close()
    return ok


off = 0
total = 0
while off < RAM_SIZE:
    size = min(CHUNK, RAM_SIZE - off)
    if not dump(RAM_BASE + off, size, OUT):
        print("[!] 0x%08x 失败" % (RAM_BASE + off), flush=True)
        off += size
        continue
    d = open(OUT, "rb").read()
    hits = []
    for k in KW:
        st = 0
        while True:
            i = d.find(k, st)
            if i < 0:
                break
            hits.append((RAM_BASE + off + i, k))
            st = i + 1
    for a, k in hits:
        print("  hit 0x%08x %r" % (a, k), flush=True)
    total += len(hits)
    print("[*] 0x%08x 本块 %d 累计 %d" % (RAM_BASE + off, len(hits), total), flush=True)
    os.remove(OUT)
    off += size
print("=== 总命中 %d ===" % total, flush=True)
