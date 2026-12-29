"""持久占用 QEMU monitor 连接的守护进程（QEMU 的 monitor tcp 只服务一个客户端，
断开就没了，所以必须常连）。

功能：
  1) 每 4 s 采一次 `info registers -a`，把双核 PC 写成一行追加到 trace 文件；
  2) 检测到连续多次 PC 完全不变（疑似冻住）时，自动 dump 全寄存器 + 导出物理内存；
  3) 支持外部投递命令：把 monitor 命令写进 cmd 文件，下一轮就会执行，输出落到 out 文件。

用法: python mon_daemon.py <port> <cmd_file> <out_file> <trace_file> [pmemsave_path]
"""
import os
import re
import socket
import sys
import time

port = int(sys.argv[1])
cmd_file = sys.argv[2]
out_file = sys.argv[3]
trace_file = sys.argv[4]
pmem = sys.argv[5] if len(sys.argv) > 5 else ""

s = socket.create_connection(("127.0.0.1", port), timeout=10)
s.settimeout(1.0)


def recv_all(wait=0.8):
    buf = b""
    end = time.time() + wait
    while time.time() < end:
        try:
            d = s.recv(1 << 16)
            if not d:
                break
            buf += d
        except socket.timeout:
            continue
    return buf.decode("utf-8", "replace")


def send(cmd, wait=0.8):
    s.sendall((cmd + "\n").encode())
    return recv_all(wait)


def pcs(txt):
    out = []
    for idx, body in re.findall(r"CPU#(\d+)(.*?)(?=CPU#|\(qemu\)|\Z)", txt, re.S):
        m = re.search(r"R15=([0-9a-f]{8})", body)
        if m:
            out.append("%s:%s" % (idx, m.group(1)))
    return out


recv_all(1.5)
prev = None
same = 0
dumped = False

while True:
    try:
        # 外部命令
        if os.path.exists(cmd_file):
            try:
                lines = [x.strip() for x in open(cmd_file, encoding="utf-8").read().splitlines() if x.strip()]
            except OSError:
                lines = []
            if lines:
                os.remove(cmd_file)
                with open(out_file, "a", encoding="utf-8") as f:
                    for ln in lines:
                        f.write("\n### %s\n%s\n" % (ln, send(ln, 2.0)))

        txt = send("info registers -a", 1.2)
        cur = pcs(txt)
        with open(trace_file, "a", encoding="utf-8") as f:
            f.write("%.0f %s\n" % (time.time(), " ".join(cur)))

        if cur and cur == prev:
            same += 1
        else:
            same = 0
            dumped = False
        prev = cur

        if same >= 12 and not dumped:
            dumped = True
            with open(out_file, "a", encoding="utf-8") as f:
                f.write("\n### STALL DETECTED after %d identical samples\n" % same)
                f.write(send("info registers -a", 2.5))
            if pmem:
                send('pmemsave 0x20000000 0x8000000 "%s"' % pmem.replace("\\", "/"), 25.0)
                with open(out_file, "a", encoding="utf-8") as f:
                    f.write("\n### pmemsave -> %s\n" % pmem)
    except Exception as e:  # noqa: BLE001
        with open(out_file, "a", encoding="utf-8") as f:
            f.write("\n### daemon error: %r\n" % (e,))
        break

    time.sleep(3.0)
