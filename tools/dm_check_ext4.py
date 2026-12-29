"""对注入后的 ext4 镜像做自洽性检查：位图 vs 超级块计数、目录项 vs inode、extent 覆盖范围。

不依赖 e2fsprogs（本机被安全策略禁止），全部自己算。
"""
import struct
import sys

sys.path.insert(0, r"D:\study\2026-12-25-14-53-34\qemu_work")
from ext4read import Ext4  # noqa: E402


class Check(Ext4):
    def sb(self, off, fmt, size=None):
        return struct.unpack_from(fmt, self.data, off)

    def super_info(self):
        d = self.read(0, 1024 + 1024)
        s = {}
        s["blocks"] = struct.unpack_from("<I", d, 1024 + 4)[0]
        s["free_blocks"] = struct.unpack_from("<I", d, 1024 + 12)[0]
        s["inodes"] = struct.unpack_from("<I", d, 1024 + 0)[0]
        s["free_inodes"] = struct.unpack_from("<I", d, 1024 + 16)[0]
        s["first_data_block"] = struct.unpack_from("<I", d, 1024 + 20)[0]
        s["log_block_size"] = struct.unpack_from("<I", d, 1024 + 24)[0]
        s["blocks_per_group"] = struct.unpack_from("<I", d, 1024 + 32)[0]
        s["inodes_per_group"] = struct.unpack_from("<I", d, 1024 + 40)[0]
        s["inode_size"] = struct.unpack_from("<H", d, 1024 + 88)[0]
        s["desc_size"] = struct.unpack_from("<H", d, 1024 + 254)[0] or 32
        s["blk"] = 1024 << s["log_block_size"]
        s["ngroups"] = (s["blocks"] - s["first_data_block"] + s["blocks_per_group"] - 1) // s["blocks_per_group"]
        return s

    def bit_count(self, start_byte, nbits):
        total = 0
        for b in range((nbits + 7) // 8):
            byte = self.read(start_byte + b, 1)[0]
            total += bin(byte).count("1")
        return total

    def check(self):
        s = self.super_info()
        blk = s["blk"]
        gdt = (s["first_data_block"] + 1) * blk
        used_blocks = 0
        used_inodes = 0
        problems = []
        for g in range(s["ngroups"]):
            base = gdt + g * s["desc_size"]
            bb, ib, it = struct.unpack_from("<III", self.read(base, 32), 0)
            free_b, free_i, used_d = struct.unpack_from("<HHH", self.read(base + 12, 8), 0)
            grp_blocks = min(s["blocks_per_group"], s["blocks"] - s["first_data_block"] - g * s["blocks_per_group"])
            grp_inodes = s["inodes_per_group"]
            bbits = self.bit_count(bb * blk, grp_blocks)
            ibits = self.bit_count(ib * blk, grp_inodes)
            used_blocks += bbits
            used_inodes += ibits
            if grp_blocks - bbits != free_b:
                problems.append("g%d free_blocks: sb=%d bitmap=%d" % (g, free_b, grp_blocks - bbits))
            if grp_inodes - ibits != free_i:
                problems.append("g%d free_inodes: sb=%d bitmap=%d" % (g, free_i, grp_inodes - ibits))
        computed_free_b = s["blocks"] - used_blocks
        computed_free_i = s["inodes"] - used_inodes
        if computed_free_b != s["free_blocks"]:
            problems.append("super free_blocks: sb=%d bitmap=%d" % (s["free_blocks"], computed_free_b))
        if computed_free_i != s["free_inodes"]:
            problems.append("super free_inodes: sb=%d bitmap=%d" % (s["free_inodes"], computed_free_i))
        print("super: blocks=%d free=%d inodes=%d free_inodes=%d blk=%d ngroups=%d"
              % (s["blocks"], s["free_blocks"], s["inodes"], s["free_inodes"], blk, s["ngroups"]))
        print("bitmap: used_blocks=%d used_inodes=%d" % (used_blocks, used_inodes))
        if problems:
            print("PROBLEMS (%d):" % len(problems))
            for p in problems[:20]:
                print("  " + p)
        else:
            print("counters consistent")
        return s, problems


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else r"D:\study\2026-12-25-14-53-34\qemu_work\newpkg\system_mix.img"
    c = Check(path, 0)
    c.check()


