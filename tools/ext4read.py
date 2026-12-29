#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal read-only ext4 reader to extract a file from the emmc image."""

import struct
import sys

IMG = "qemu_work/system_emmc.img"
SYS_OFF = 2048 * 512        # GPT: partition 0 "system"


class Ext4:
    def __init__(self, path, base):
        self.f = open(path, "rb")
        self.base = base
        self.f.seek(base + 1024)
        sb = self.f.read(1024)
        self.blk = 1024 << struct.unpack_from("<I", sb, 0x18)[0]
        self.first_data_block = struct.unpack_from("<I", sb, 0x14)[0]
        self.bpg = struct.unpack_from("<I", sb, 0x20)[0]
        self.ipg = struct.unpack_from("<I", sb, 0x28)[0]
        self.inode_size = struct.unpack_from("<H", sb, 0x58)[0]
        incompat = struct.unpack_from("<I", sb, 0x60)[0]
        self.is64 = bool(incompat & 0x80)
        self.desc_size = struct.unpack_from("<H", sb, 0xFE)[0] if self.is64 else 32
        if self.desc_size < 32:
            self.desc_size = 32
        gdt = (self.first_data_block + 1) * self.blk
        self.f.seek(base + gdt)
        self.gdt = self.f.read(self.desc_size * 32)

    def read(self, off, n):
        self.f.seek(self.base + off)
        return self.f.read(n)

    def inode(self, ino):
        g, i = divmod(ino - 1, self.ipg)
        d = self.gdt[g * self.desc_size:(g + 1) * self.desc_size]
        it_lo = struct.unpack_from("<I", d, 8)[0]
        it_hi = struct.unpack_from("<I", d, 0x28)[0] if self.desc_size >= 64 else 0
        it = (it_lo | (it_hi << 32)) * self.blk
        raw = self.read(it + i * self.inode_size, self.inode_size)
        mode = struct.unpack_from("<H", raw, 0)[0]
        size = struct.unpack_from("<I", raw, 4)[0]
        if mode & 0xF000 == 0x8000:
            size |= struct.unpack_from("<I", raw, 0x6C)[0] << 32
        return {"mode": mode, "size": size, "iblock": raw[0x28:0x28 + 60]}

    def _extent_blocks(self, node, out, depth=0):
        magic, entries, emax, ed = struct.unpack_from("<HHHH", node, 0)
        if magic != 0xF30A:
            raise ValueError("bad extent magic 0x%x" % magic)
        for k in range(entries):
            o = 12 + 12 * k
            if ed == 0:
                ee_block, ee_len, hi, lo = struct.unpack_from("<IHHI", node, o)
                start = lo | (hi << 32)
                if ee_len > 32768:
                    ee_len -= 32768      # unwritten
                out.append((ee_block, ee_len, start))
            else:
                # index entry: ee_block(u32), ei_leaf_lo(u32), ei_leaf_hi(u16)
                _eb, leaf_lo, leaf_hi = struct.unpack_from("<IIH", node, o)
                idx_blk = leaf_lo | (leaf_hi << 32)
                child = self.read(idx_blk * self.blk, self.blk)
                self._extent_blocks(child, out, depth + 1)

    def blocks(self, ino):
        n = self.inode(ino)
        out = []
        self._extent_blocks(n["iblock"], out)
        out.sort()
        return n, out

    def read_file(self, ino):
        n, exts = self.blocks(ino)
        buf = bytearray()
        for ee_block, ee_len, start in exts:
            buf += self.read(start * self.blk, ee_len * self.blk)
        return bytes(buf[:n["size"]])

    def listdir(self, ino):
        n, exts = self.blocks(ino)
        res = {}
        for _, ee_len, start in exts:
            for b in range(ee_len):
                blk = self.read((start + b) * self.blk, self.blk)
                first_ino, rec = struct.unpack_from("<IH", blk, 0)
                if first_ino == 0 and rec == self.blk and b == 0:
                    continue             # dx root / index block
                off = 0
                while off + 8 <= self.blk:
                    r_ino, r_len, r_nl, r_ft = struct.unpack_from("<IHBB", blk, off)
                    if r_len < 8 or off + r_len > self.blk:
                        break
                    if r_ino != 0:
                        res[blk[off + 8:off + 8 + r_nl].decode("utf-8", "replace")] = r_ino
                    off += r_len
        return res

    def lookup(self, path):
        cur = 2
        for part in [p for p in path.split("/") if p]:
            d = self.listdir(cur)
            if part not in d:
                raise FileNotFoundError("%s (in %r)" % (part, list(d)[:10]))
            cur = d[part]
        return cur


def main():
    e = Ext4(IMG, SYS_OFF)
    print("blk=%d ipg=%d inode_size=%d is64=%s" % (e.blk, e.ipg, e.inode_size, e.is64))
    root = e.lookup("/")
    print("root entries:", len(e.listdir(root)))
    want = sys.argv[1] if len(sys.argv) > 1 else "/system/framework/framework-res.apk"
    outpath = sys.argv[2] if len(sys.argv) > 2 else "qemu_work/fw_res.apk"
    try:
        ino = e.lookup(want)
    except FileNotFoundError as ex:
        print("not found:", ex)
        d = e.listdir(e.lookup("/system/framework"))
        print("framework entries:", [k for k in d][:60])
        return 1
    n, exts = e.blocks(ino)
    print("inode", ino, "size", n["size"], "extents", len(exts))
    data = e.read_file(ino)
    open(outpath, "wb").write(data)
    print("wrote", outpath, len(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
