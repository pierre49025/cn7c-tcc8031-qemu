"""审计注入后的 ext4：检查是否有两个文件共用同一个数据块（说明分配器踩到了别人的块）。"""
import struct
import sys
from collections import defaultdict

sys.path.insert(0, r"D:\study\2026-12-25-14-53-34\qemu_work")
from ext4read import Ext4  # noqa: E402


def walk(path):
    fs = Ext4(path, 0)
    sb = fs.read(1024, 1024)
    inodes = struct.unpack_from("<I", sb, 0)[0]
    ipg = struct.unpack_from("<I", sb, 0x28)[0]
    first = struct.unpack_from("<I", sb, 0x14)[0]
    gdt = (first + 1) * fs.blk
    desc_size = struct.unpack_from("<H", sb, 0xFE)[0] or 32
    owner = defaultdict(list)
    dirs = {2}
    for ino in range(1, inodes + 1):
        g = (ino - 1) // ipg
        idx = (ino - 1) % ipg
        try:
            gd = fs.read(gdt + g * desc_size, desc_size)
            itab = struct.unpack_from("<I", gd, 8)[0]
            off = itab * fs.blk + idx * 256
            raw = fs.read(off, 256)
            mode = struct.unpack_from("<H", raw, 0)[0]
            if not mode & 0o170000:
                continue
            size = struct.unpack_from("<I", raw, 4)[0] | (struct.unpack_from("<I", raw, 108)[0] << 32)
            if size == 0:
                continue
            n, exts = fs.blocks(ino)
            for eb, ln, start in exts:
                for b in range(ln):
                    owner[start + b].append(ino)
        except Exception:
            continue
    return fs, owner, inodes


if __name__ == "__main__":
    path = sys.argv[1]
    fs, owner, inodes = walk(path)
    dupes = {b: v for b, v in owner.items() if len(v) > 1}
    print("inodes=%d, blocks referenced=%d, duplicated blocks=%d" % (inodes, len(owner), len(dupes)))
    shown = 0
    for b, v in sorted(dupes.items()):
        if shown >= 10:
            break
        print("  block %d shared by inodes %s" % (b, v))
        shown += 1
