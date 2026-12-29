#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动客机，并在 boot 完成后把 /init 的解密段从 /proc/1/mem 里落到 /data，
以便在宿主机上离线读取（磁盘就是 system_emmc.img，写进去就等于落到宿主机）。"""

import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
seg_start = 0x370000          # /init 新段 vaddr
seg_len = 0x1944000           # filesz
bs = 4096
skip = seg_start // bs        # 880
count = seg_len // bs         # 6468

sys.argv = [
    "run_vm.py",
    "--mem", os.environ.get("DIAG_MEM", "3584"),
    "--smp", "2",
    "--post-cmd", "settings put system screen_off_timeout 2147483647",
    "--post-cmd", "id; getenforce; cat /proc/sys/kernel/yama/ptrace_scope 2>/dev/null",
    "--post-cmd",
    "dd if=/proc/1/mem of=/data/local/tmp/initmem_37.bin bs=%d skip=%d count=%d" % (bs, skip, count),
    "--post-cmd", "ls -l /data/local/tmp/initmem_37.bin",
    "--post-cmd", "sync",
]

runpy.run_path(os.path.join(HERE, "run_vm.py"), run_name="__main__")
