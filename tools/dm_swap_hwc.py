"""Swap the vendor hwcomposer HAL of a standalone vendor ext4 image.

The DRIVEMODS (12-26) vendor ships a *software* HWC1.4 composer ("hwc_sw" in
`dumpsys SurfaceFlinger`, Composition: Overlay for every layer) that blends
layers on the CPU straight into the scanout buffer at 0x40000000.  The stock
K2 vendor ships the normal hardware composer, which under the QEMU model hands
nothing to the display (0 HWC layers) and lets SurfaceFlinger fall back to GL
-> Mali -> black screen.

Usage:  python dm_swap_hwc.py <vendor.img> <donor_disk.img> [--out vendor_hwsw.img]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ext4read import Ext4  # noqa: E402

VENDOR_BASE = 1611661312           # vendor partition offset in the full eMMC image
PATH = "/lib/hw/hwcomposer.tcc803x.so"


def grab(img, base):
    e = Ext4(img, base)
    ino = e.lookup(PATH)
    data = e.read_file(ino)
    return data


def extents(img, base):
    e = Ext4(img, base)
    ino = e.lookup(PATH)
    _node, exts = e.blocks(ino)
    return exts


def main():
    vendor, donor = sys.argv[1], sys.argv[2]
    out = os.path.join(HERE, "vendor_hwsw.img")
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    tgt = os.path.join(HERE, vendor)

    dst_data = grab(vendor, 0)
    src_data = grab(donor, VENDOR_BASE)
    print("target %d B  donor %d B" % (len(dst_data), len(src_data)))
    if len(dst_data) != len(src_data):
        raise SystemExit("size mismatch -- refusing in-place overwrite")

    exts = extents(vendor, 0)
    print("extents:", exts)

    with open(tgt, "r+b") as f:
        off = 0
        for _logical, nblk, pblk in exts:
            for i in range(nblk):
                if off >= len(src_data):
                    break
                chunk = src_data[off:off + 4096]
                f.seek((pblk + i) * 4096)
                f.write(chunk)
                off += len(chunk)
        if off != len(src_data):
            raise SystemExit("short write: %d of %d" % (off, len(src_data)))

    check = grab(vendor, 0)
    print("verify md5-equal after swap:", check == src_data)


if __name__ == "__main__":
    main()
