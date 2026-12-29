"""验证 ext4 组描述符校验和算法（crc16 / poly 0x8005 反射），并给镜像重算校验和。

先用未改动过的镜像自检：算出来的值必须等于镜像里存的值，否则算法不对。
"""
import struct
import sys

POLY = 0xA001
TABLE = []
for i in range(256):
    c = i
    for _ in range(8):
        c = (c >> 1) ^ POLY if c & 1 else c >> 1
    TABLE.append(c)


def crc16(crc, data):
    for b in data:
        crc = (crc >> 8) ^ TABLE[(crc ^ b) & 0xFF]
    return crc


def gd_checksum(uuid, group, gd, desc_size):
    c = crc16(0xFFFF, uuid)
    # 内核把组号按 __u16* 传但长度是 sizeof(__u32)=4，所以是 4 字节小端
    c = crc16(c, struct.pack("<I", group))
    c = crc16(c, gd[:0x1E])
    return c


def process(path, base=0, fix=False):
    with open(path, "r+b" if fix else "rb") as f:
        f.seek(base + 1024)
        sb = f.read(1024)
        blk = 1024 << struct.unpack_from("<I", sb, 0x18)[0]
        uuid = sb[0x68:0x78]
        inode_size = struct.unpack_from("<H", sb, 0x58)[0]
        ro_compat = struct.unpack_from("<I", sb, 0x64)[0]
        blocks = struct.unpack_from("<I", sb, 0x04)[0]
        bpg = struct.unpack_from("<I", sb, 0x20)[0]
        first = struct.unpack_from("<I", sb, 0x14)[0]
        desc_size = struct.unpack_from("<H", sb, 0xFE)[0] or 32
        ngroups = (blocks - first + bpg - 1) // bpg
        gdt = (first + 1) * blk
        bad = 0
        print("%s blk=%d ngroups=%d desc=%d gdt_csum=%s" %
              (path.rsplit("\\", 1)[-1], blk, ngroups, desc_size,
               bool(ro_compat & 0x10)))
        for g in range(ngroups):
            f.seek(base + gdt + g * desc_size)
            gd = bytearray(f.read(desc_size))
            stored = struct.unpack_from("<H", gd, 0x1E)[0]
            calc = gd_checksum(uuid, g, gd, desc_size)
            if stored != calc:
                bad += 1
                if fix:
                    struct.pack_into("<H", gd, 0x1E, calc)
                    f.seek(base + gdt + g * desc_size)
                    f.write(bytes(gd))
        print("  mismatched groups: %d%s" % (bad, " (fixed)" if fix and bad else ""))
        return bad


if __name__ == "__main__":
    for p in sys.argv[1:]:
        fix = p.startswith("+")
        process(p.lstrip("+"), fix=fix)
