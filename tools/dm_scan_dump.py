#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dm_scan_dump.py: 在整机 RAM dump 里找“像 1920x720 UI 帧”的内存块并导出 PNG。

  python dm_scan_dump.py <dump.bin> [--top 6]
偏移 0 对应 guest 物理地址 TCC8031_RAM_BASE（0x40000000 起算，按 invoke 时的模型常量）。
"""
import argparse
import sys

import numpy as np
from PIL import Image

W, H = 1920, 720
FRAME_PX = W * H
BLOCK_PX = 16384          # 64 KB / 4 B
NB = FRAME_PX // BLOCK_PX  # 84 个整块 + 半个块，取 84


def phys_base():
    return 0x40000000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--top", type=int, default=6)
    args = ap.parse_args()

    mm = np.memmap(args.dump, dtype=np.uint8, mode="r")
    pxs = mm.view(np.uint32)
    n = pxs.size
    nblocks = n // BLOCK_PX
    print("dump %.1f MB, %d pixels, %d blocks" % (mm.size / 1048576.0, n, nblocks), flush=True)

    sums = np.zeros(nblocks, dtype=np.uint32)
    step = 64 * 1024 * 1024 // 4  # 64 MB of pixels per chunk
    for off in range(0, n, step):
        end = min(off + step, nblocks * BLOCK_PX)
        arr = np.asarray(pxs[off:end])
        nz = (arr != 0).astype(np.uint32)
        m = nz.size // BLOCK_PX * BLOCK_PX
        sums[off // BLOCK_PX: off // BLOCK_PX + m // BLOCK_PX] = nz[:m].reshape(-1, BLOCK_PX).sum(axis=1)
        del arr, nz
    print("block stats done", flush=True)

    win = np.convolve(sums, np.ones(NB, dtype=np.uint32), mode="valid")
    order = np.argsort(win)[::-1]
    picked = []
    for idx in order[: args.top * 4]:
        if win[idx] < FRAME_PX * 0.02:
            break
        if any(abs(int(idx) - p) < NB for p in picked):
            continue
        picked.append(int(idx))
        if len(picked) >= args.top:
            break

    for i, b in enumerate(picked):
        px0 = b * BLOCK_PX
        po = (px0 // W) * W
        data = np.asarray(pxs[po:po + FRAME_PX]).reshape(H, W)
        rgb = np.zeros((H, W, 3), dtype=np.uint8)
        rgb[:, :, 0] = ((data >> 16) & 0xFF).astype(np.uint8)
        rgb[:, :, 1] = ((data >> 8) & 0xFF).astype(np.uint8)
        rgb[:, :, 2] = (data & 0xFF).astype(np.uint8)
        frac = win[b] / float(FRAME_PX)
        pa = phys_base() + po * 4
        name = "scan_%02d_pa%08x.png" % (i, pa)
        Image.fromarray(rgb).save(name)
        print("cand %d: pa=0x%08x nonzero=%.1f%% -> %s" % (i, pa, 100 * frac, name), flush=True)
    if not picked:
        print("no candidate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
