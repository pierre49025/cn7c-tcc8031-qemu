#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QEMU monitor pmemsave 分块导出客机物理内存，扫 dex/apk/ELF 魔数。

用法: python dm_ram_scan.py <tag> [port] [chunk_mb] [start_mb]
每个块用独立连接（HMP 只允许一个客户端），路径用正斜杠。
"""
import os
import socket
import sys
import time

TAG = sys.argv[1] if len(sys.argv) > 1 else "a"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 4446
CHUNK = (int(sys.argv[3]) if len(sys.argv) > 3 else 128) * 1024 * 1024
START_MB = int(sys.argv[4]) if len(sys.argv) > 4 else 0
RAM_BASE = 0x20000000
RAM_SIZE = 3584 * 1024 * 1024
OUT = "D:/study/2026-12-25-14-53-34/qemu_work/ram_%s.bin" % TAG
MAGICS = [b"dex\n035", b"dex\n036", b"dex\n037", b"dey\n036",
          b"PK\x03\x04", b"\x7fELF"]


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


def scan(path, base_addr):
    hits = []
    data = open(path, "rb").read()
    for m in MAGICS:
        start = 0
        while True:
            i = data.find(m, start)
            if i < 0:
                break
            hits.append((base_addr + i, m))
            start = i + 1
    return hits


off = START_MB * 1024 * 1024
all_hits = []
print("[开始] tag=%s base=0x%08x chunk=%dMB" % (TAG, RAM_BASE + off, CHUNK >> 20), flush=True)
while off < RAM_SIZE:
    size = min(CHUNK, RAM_SIZE - off)
    if not dump(RAM_BASE + off, size, OUT):
        print("[!] 0x%08x 导出失败，跳过" % (RAM_BASE + off), flush=True)
        off += size
        continue
    hits = scan(OUT, RAM_BASE + off)
    for a, m in hits:
        print("  hit 0x%08x %r" % (a, m), flush=True)
    all_hits.extend(hits)
    print("[*] 0x%08x 完成 本块%d 累计%d" %
          (RAM_BASE + off, len(hits), len(all_hits)), flush=True)
    os.remove(OUT)
    off += size

print("=== 汇总 %d 条 ===" % len(all_hits), flush=True)
with open("D:/study/2026-12-25-14-53-34/qemu_work/ram_hits_%s.txt" % TAG, "w",
          encoding="utf-8") as f:
    for a, m in all_hits:
        line = "0x%08x %r" % (a, m)
        print(line, flush=True)
        f.write(line + "\n")
