import struct
import zlib
import os

P = r"D:\study\2026-12-25-14-53-34\qemu_work\payload_region.bin"
BASE = 0xf6400000
d = open(P, "rb").read()
print("size", len(d))

pos = 0
dex = []
while True:
    i = d.find(b"dex\n", pos)
    if i < 0:
        break
    ver = d[i:i + 8]
    if ver[:8] == b"dex\n035\0":
        checksum, = struct.unpack_from("<I", d, i + 8)
        fsize, = struct.unpack_from("<I", d, i + 0x20)
        if 0x70 <= fsize <= 60 * 1024 * 1024 and i + fsize <= len(d):
            body = d[i + 12:i + fsize]
            ok = (zlib.adler32(body) & 0xffffffff) == checksum
            hdr = d[i + 0x70 - 0x70:i + 0x70]
            endian, = struct.unpack_from("<I", d, i + 0x28)
            dex.append((i, fsize, checksum, ok, endian))
        else:
            dex.append((i, fsize, checksum, None, None))
    pos = i + 4

print("dex 候选:")
for i, fsize, cks, ok, endian in dex:
    print("  off 0x%08x pa 0x%08x size=%d checksum_ok=%s endian=0x%x" %
          (i, BASE + i, fsize, ok, endian or 0))

# 关键字符串
for kw in [b"CarPlay", b"carplay", b"com/humaxdigital/carplay", b"AndroidAuto",
           b"ProjectedEnabledActivity", b"license", b"cryseed", b"CarPlayService"]:
    idx = d.find(kw)
    print("  字符串 %-32r -> %s" % (kw, ("0x%08x" % (BASE + idx)) if idx >= 0 else "无"))
