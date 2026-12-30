"""Apply the M39 "software UI" recipe to any eMMC image (in place).

The 12-28 firmware that actually showed an upright, readable UI is:

  1. vendor /lib/hw/hwcomposer.tcc803x.so  = self-written software HWC
     (hwcsw/hwc/out/libhwc_sw.so) -- claims every layer as OVERLAY and blends
     on the CPU straight into fb0 (smem_start=0x40000000);
  2. vendor build.prop: ro.kernel.qemu=1 + qemu.gles=0
     -> ThreadedRenderer.isAvailable() == false in every app -> ViewRootImpl
     keeps hardware acceleration off -> the whole UI is drawn by Skia on the
     CPU into ordinary gralloc buffers;
  3. /system/lib/libEGL.so: "qemu.gles" -> "qemu.glex" and
     "_swiftshader.so" -> "_mali.so", so SurfaceFlinger's RenderEngine still
     initialises (status 2 -> /vendor/lib/egl/libGLES_mali.so) while the real
     qemu.gles stays 0.

Usage:  python m42_swui_apply.py <image> [--revert] [--hwc <libhwc_sw.so>]
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ext4read import Ext4  # noqa: E402

SYS_OFF = 2048 * 512
VEN_OFF = 3147776 * 512
HWC_PATH = "/lib/hw/hwcomposer.tcc803x.so"
EGL_PATH = "/system/lib/libEGL.so"
PROP = "/build.prop"

OLD_LINE = b"vendor.bluetooth.fw.version=C20713-PRAM-20200303-E_0201"
NEW_LINE = b"ro.kernel.qemu=1\nqemu.gles=0\n" + b"#softui" + b"-" * 19
assert len(OLD_LINE) == len(NEW_LINE) == 55

EGL_EDITS = [(b"qemu.gles\x00", b"qemu.glex\x00"),
             (b"_swiftshader.so", b"_mali.so\x00\x00\x00\x00\x00\x00\x00")]


def write_at(img, base, extents, logical, payload):
    def l2p(lo):
        lb, bo = divmod(lo, 4096)
        for eb, el, start in extents:
            if eb <= lb < eb + el:
                return (start + (lb - eb)) * 4096 + bo
        raise KeyError(lo)

    with open(img, "r+b") as f:
        cur = 0
        while cur < len(payload):
            lo = logical + cur
            bo = lo % 4096
            chunk = min(len(payload) - cur, 4096 - bo)
            f.seek(base + l2p(lo))
            f.write(payload[cur:cur + chunk])
            cur += chunk
        f.flush()
        os.fsync(f.fileno())


def patch_prop(img, revert):
    e = Ext4(img, VEN_OFF)
    ino = e.lookup(PROP)
    _n, exts = e.blocks(ino)
    data = e.read_file(ino)
    old, new = (NEW_LINE, OLD_LINE) if revert else (OLD_LINE, NEW_LINE)
    if new in data and old not in data:
        print("  build.prop: already in target state")
        return
    if old not in data:
        print("  build.prop: marker line missing -- skipped")
        return
    off = data.index(old)
    write_at(img, VEN_OFF, exts, off, new)
    txt = Ext4(img, VEN_OFF).read_file(ino).decode("utf-8", "replace")
    props = dict(l.split("=", 1) for l in txt.splitlines() if "=" in l and not l.startswith("#"))
    print("  build.prop: ro.kernel.qemu=%r qemu.gles=%r"
          % (props.get("ro.kernel.qemu"), props.get("qemu.gles")))


def patch_egl(img, revert):
    e = Ext4(img, SYS_OFF)
    ino = e.lookup(EGL_PATH)
    _n, exts = e.blocks(ino)
    data = e.read_file(ino)
    for old, new in EGL_EDITS:
        a, b = (new, old) if revert else (old, new)
        if b in data and a not in data:
            print("  libEGL: %r already patched" % a)
            continue
        if a not in data:
            print("  libEGL: literal %r not found -- skipped" % a)
            continue
        off = data.index(a)
        write_at(img, SYS_OFF, exts, off, b)
        print("  libEGL: 0x%x %r -> %r" % (off, a, b))


def report(img):
    e = Ext4(img, VEN_OFF)
    ino = e.lookup(HWC_PATH)
    d = e.read_file(ino)
    print("  vendor HWC md5=%s size=%d" % (hashlib.md5(d).hexdigest()[:12], len(d)))


def install_hwc(img, donor):
    e = Ext4(img, VEN_OFF)
    ino = e.lookup(HWC_PATH)
    _n, exts = e.blocks(ino)
    size = e.read_file(ino).__len__()
    data = open(donor, "rb").read()
    if len(data) != size:
        raise SystemExit("donor size %d != %d" % (len(data), size))
    # whole-file rewrite through extents
    pos = 0
    with open(img, "r+b") as f:
        for _eb, el, start in exts:
            for i in range(el):
                if pos >= len(data):
                    break
                f.seek(VEN_OFF + (start + i) * 4096)
                f.write(data[pos:pos + 4096])
                pos += len(data[pos:pos + 4096])
        f.flush()
        os.fsync(f.fileno())
    print("  vendor HWC replaced from %s (%d B written)" % (donor, pos))


def main():
    img = sys.argv[1]
    revert = "--revert" in sys.argv
    print("image:", img)
    if "--hwc" in sys.argv:
        install_hwc(img, sys.argv[sys.argv.index("--hwc") + 1])
    patch_prop(img, revert)
    patch_egl(img, revert)
    report(img)


if __name__ == "__main__":
    main()
