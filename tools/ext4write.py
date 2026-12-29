"""Minimal ext4 writer: create dirs/files inside a raw ext4 image (no e2fsprogs).

Target filesystem (伊兰特全功能包 system.img) has metadata_csum=off, extents=on,
64bit=off, so we can allocate blocks/inodes and patch bitmaps by hand.
"""
import struct, sys, os, time

BLK = 4096
U32 = lambda v: struct.pack('<I', v & 0xFFFFFFFF)


class Ext4RW:
    def __init__(self, path):
        self.path = path
        self.f = open(path, 'r+b')
        self.f.seek(1024)
        sb = self.f.read(1024)
        self.sb = bytearray(sb)
        self.blk = 1024 << struct.unpack_from('<I', sb, 0x18)[0]
        assert self.blk == BLK, self.blk
        self.first_data_block = struct.unpack_from('<I', sb, 0x14)[0]
        self.bpg = struct.unpack_from('<I', sb, 0x20)[0]
        self.ipg = struct.unpack_from('<I', sb, 0x28)[0]
        self.inode_size = struct.unpack_from('<H', sb, 0x58)[0]
        self.blocks_count = struct.unpack_from('<I', sb, 0x4)[0]
        self.inodes_count = struct.unpack_from('<I', sb, 0)[0]
        self.desc_size = 32
        self.gdt_off = (self.first_data_block + 1) * self.blk
        self.ngroups = (self.blocks_count - self.first_data_block + self.bpg - 1) // self.bpg
        self.gd = []
        for i in range(self.ngroups):
            off = self.gdt_off + i * self.desc_size
            self.gd.append(bytearray(self._rd(off, self.desc_size)))
        self.bitmaps = {}
        self.imaps = {}

    # ---------------- low level ----------------
    def _rd(self, off, n):
        self.f.seek(off)
        return self.f.read(n)

    def _wr(self, off, data):
        self.f.seek(off)
        self.f.write(data)

    def gd_u32(self, g, field):
        return struct.unpack_from('<I', self.gd[g], field)[0]

    def gd_u16(self, g, field):
        return struct.unpack_from('<H', self.gd[g], field)[0]

    def gd_set_u32(self, g, field, v):
        struct.pack_into('<I', self.gd[g], field, v)
        self._wr(self.gdt_off + g * self.desc_size + field, self.gd[g][field:field + 4])

    def gd_set_u16(self, g, field, v):
        struct.pack_into('<H', self.gd[g], field, v)
        self._wr(self.gdt_off + g * self.desc_size + field, self.gd[g][field:field + 2])

    def sb_set_u32(self, field, v):
        struct.pack_into('<I', self.sb, field, v)
        self._wr(1024 + field, U32(v))

    def block_bitmap(self, g):
        if g not in self.bitmaps:
            b = self.gd_u32(g, 0)
            self.bitmaps[g] = bytearray(self._rd(b * self.blk, self.blk))
        return self.bitmaps[g]

    def inode_bitmap(self, g):
        if g not in self.imaps:
            b = self.gd_u32(g, 4)
            self.imaps[g] = bytearray(self._rd(b * self.blk, self.blk))
        return self.imaps[g]

    def _sync_bitmaps(self, g):
        if g in self.bitmaps:
            self._wr(self.gd_u32(g, 0) * self.blk, bytes(self.bitmaps[g]))
        if g in self.imaps:
            self._wr(self.gd_u32(g, 4) * self.blk, bytes(self.imaps[g]))

    # ---------------- allocation ----------------
    def alloc_blocks(self, n, hint=None):
        """Return list of block numbers (prefer contiguous)."""
        out = []
        start_g = 0 if hint is None else max(0, (hint - self.first_data_block) // self.bpg)
        order = list(range(start_g, self.ngroups)) + list(range(0, start_g))
        for g in order:
            bm = self.block_bitmap(g)
            base_block = self.first_data_block + g * self.bpg
            for bit in range(self.bpg):
                if len(out) >= n:
                    break
                blk_no = base_block + bit
                if blk_no >= self.blocks_count:
                    break
                if bm[bit // 8] & (1 << (7 - bit % 8)):
                    continue
                bm[bit // 8] |= (1 << (7 - bit % 8))
                out.append(blk_no)
                self.gd_set_u16(g, 0x0C, self.gd_u16(g, 0x0C) - 1)
            if len(out) >= n:
                break
        if len(out) < n:
            raise RuntimeError('not enough free blocks: %d/%d' % (len(out), n))
        free = struct.unpack_from('<I', self.sb, 0x0C)[0] - n
        self.sb_set_u32(0x0C, free)
        return out

    def alloc_inode(self):
        for g in range(self.ngroups):
            bm = self.inode_bitmap(g)
            for bit in range(self.ipg):
                ino = g * self.ipg + bit + 1
                if ino > self.inodes_count:
                    break
                if bm[bit // 8] & (1 << (7 - bit % 8)):
                    continue
                bm[bit // 8] |= (1 << (7 - bit % 8))
                self.gd_set_u16(g, 0x0E, self.gd_u16(g, 0x0E) - 1)
                free = struct.unpack_from('<I', self.sb, 0x10)[0] - 1
                self.sb_set_u32(0x10, free)
                return ino
        raise RuntimeError('no free inode')

    # ---------------- inode ----------------
    def inode_off(self, ino):
        g, i = divmod(ino - 1, self.ipg)
        it = self.gd_u32(g, 8)
        return it * self.blk + i * self.inode_size

    def read_inode(self, ino):
        return bytearray(self._rd(self.inode_off(ino), self.inode_size))

    def write_inode(self, ino, raw):
        self._wr(self.inode_off(ino), bytes(raw))

    def make_inode(self, mode, size, flag_dir=False, extents=None, blocks512=0, ftype=None):
        ino = self.alloc_inode()
        raw = bytearray(256)
        struct.pack_into('<H', raw, 0, mode)
        struct.pack_into('<H', raw, 2, 0)          # uid
        struct.pack_into('<I', raw, 4, size & 0xFFFFFFFF)
        now = int(time.time())
        struct.pack_into('<III', raw, 8, now, now, now)
        struct.pack_into('<H', raw, 24, 0)         # gid
        struct.pack_into('<H', raw, 26, 1 if not flag_dir else 2)
        struct.pack_into('<I', raw, 28, blocks512)
        struct.pack_into('<I', raw, 32, 0)         # flags
        struct.pack_into('<I', raw, 108, size >> 32)
        iblock, extra = self._build_iblock(extents or [])
        raw[40:100] = iblock.ljust(60, b'\x00')[:60]
        struct.pack_into('<I', raw, 28, blocks512 + extra)
        self.write_inode(ino, raw)
        if flag_dir:
            g = (ino - 1) // self.ipg
            self.gd_set_u16(g, 0x10, self.gd_u16(g, 0x10) + 1)
        return ino

    def _build_iblock(self, exts):
        """Build the 60-byte i_block extent tree; returns (bytes, extra_512_blocks)."""
        if len(exts) <= 4:
            buf = struct.pack('<HHHHI', 0xF30A, len(exts), 4, 0, 0)
            for eb, ln, st in exts:
                buf += struct.pack('<IHHI', eb, ln, (st >> 32) & 0xFFFF, st & 0xFFFFFFFF)
            return buf, 0
        leaf = self.alloc_blocks(1)[0]
        blk = bytearray(self.blk)
        maxe = (self.blk - 12) // 12
        if len(exts) > maxe:
            raise RuntimeError('too many extents for one leaf: %d' % len(exts))
        struct.pack_into('<HHHHI', blk, 0, 0xF30A, len(exts), maxe, 0, 0)
        for k, (eb, ln, st) in enumerate(exts):
            struct.pack_into('<IHHI', blk, 12 + 12 * k, eb, ln, (st >> 32) & 0xFFFF, st & 0xFFFFFFFF)
        self._wr(leaf * self.blk, bytes(blk))
        buf = struct.pack('<HHHHI', 0xF30A, 1, 4, 1, 0)
        buf += struct.pack('<IIHH', exts[0][0], leaf & 0xFFFFFFFF, (leaf >> 32) & 0xFFFF, 0)
        return buf, self.blk // 512

    # ---------------- directory ----------------
    def dir_blocks(self, ino):
        raw = self.read_inode(ino)
        size = struct.unpack_from('<I', raw, 4)[0]
        if size == 0:
            return []
        blk = raw[40:100]
        magic, entries, emax, ed = struct.unpack_from('<HHHH', blk, 0)
        assert magic == 0xF30A, hex(magic)
        out = []
        for k in range(entries):
            o = 12 + 12 * k
            eb, elen, hi, lo = struct.unpack_from('<IHHI', blk, o)
            out.append((eb, elen, (hi << 32) | lo))
        return out

    def add_dirent(self, dir_ino, name, child_ino, ftype=1):
        nb = name.encode()
        need = (8 + len(nb) + 3) & ~3
        exts = self.dir_blocks(dir_ino)
        for eb, elen, start in exts:
            for b in range(elen):
                off = (start + b) * self.blk
                blk = bytearray(self._rd(off, self.blk))
                pos = 0
                while pos < self.blk:
                    r_ino, r_len, r_nl, r_ft = struct.unpack_from('<IHBB', blk, pos)
                    if r_len < 8 or pos + r_len > self.blk:
                        break
                    real = (8 + r_nl + 3) & ~3
                    if r_ino != 0 and r_len - real >= need:
                        # split
                        struct.pack_into('<H', blk, pos + 4, real)
                        np = pos + real
                        struct.pack_into('<IHBB', blk, np, child_ino, r_len - real, len(nb), ftype)
                        blk[np + 8:np + 8 + len(nb)] = nb
                        self._wr(off, blk)
                        return True
                    if r_ino == 0 and r_len >= need:
                        struct.pack_into('<IHBB', blk, pos, child_ino, r_len, len(nb), ftype)
                        blk[pos + 8:pos + 8 + len(nb)] = nb
                        self._wr(off, blk)
                        return True
                    pos += r_len
        return False

    def lookup(self, path):
        cur = 2
        for part in [p for p in path.split('/') if p]:
            cur = self._ls(cur).get(part)
            if cur is None:
                return None
        return cur

    def _ls(self, ino):
        res = {}
        for eb, elen, start in self.dir_blocks(ino):
            for b in range(elen):
                blk = bytearray(self._rd((start + b) * self.blk, self.blk))
                pos = 0
                while pos + 8 <= self.blk:
                    r_ino, r_len, r_nl, r_ft = struct.unpack_from('<IHBB', blk, pos)
                    if r_len < 8 or pos + r_len > self.blk:
                        break
                    if r_ino:
                        res[blk[pos + 8:pos + 8 + r_nl].decode('utf8', 'replace')] = r_ino
                    pos += r_len
        return res

    def mkdir(self, parent_ino, name):
        blks = self.alloc_blocks(1)
        ino = self.make_inode(0o40755, self.blk, flag_dir=True,
                              extents=[(0, 1, blks[0])], blocks512=self.blk // 512)
        blk = bytearray(self.blk)
        struct.pack_into('<IHBB', blk, 0, ino, 12, 1, 2)          # '.'
        blk[8:9] = b'.'
        struct.pack_into('<IHBB', blk, 12, parent_ino, self.blk - 12, 2, 2)  # '..'
        blk[20:22] = b'..'
        self._wr(blks[0] * self.blk, blk)
        if not self.add_dirent(parent_ino, name, ino, 2):
            raise RuntimeError('cannot add dir entry %s' % name)
        return ino

    def write_file(self, dir_ino, name, data, mode=0o100644):
        nblks = (len(data) + self.blk - 1) // self.blk
        blocks = self.alloc_blocks(nblks)
        # single extent if contiguous
        exts = []
        run_start = blocks[0]
        run_len = 0
        prev = None
        for b in blocks:
            if prev is None or b == prev + 1:
                run_len += 1
            else:
                exts.append((0, run_len, run_start))
                run_start = b
                run_len = 1
            prev = b
        exts.append((0, run_len, run_start))
        # fixee_block offsets
        ee = 0
        fixed = []
        for _, ln, st in exts:
            fixed.append((ee, ln, st))
            ee += ln
        # zero pad last block
        payload = bytearray(data)
        if len(payload) % self.blk:
            payload += b'\x00' * (self.blk - len(payload) % self.blk)
        for i, b in enumerate(blocks):
            self._wr(b * self.blk, bytes(payload[i * self.blk:(i + 1) * self.blk]))
        ino = self.make_inode(mode, len(data), extents=fixed, blocks512=nblks * (self.blk // 512))
        if not self.add_dirent(dir_ino, name, ino, 1):
            raise RuntimeError('cannot add file entry %s' % name)
        return ino

    def close(self):
        for g in list(self.bitmaps) + []:
            self._sync_bitmaps(g)
        self.f.close()


if __name__ == '__main__':
    print('module')
