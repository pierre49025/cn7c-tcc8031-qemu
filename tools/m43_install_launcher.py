"""Install the Bluetooth-NPE-patched launcher into a vendor ext4 partition
(same-length overwrite, so no metadata changes).

The stock HumaxLauncher dies on the Bluetooth A2DP NPE in this image, which
leaves the screen stuck on the welcome page.  patch_launcher_inplace.py fixes
the dex in place (HumaxLauncher.inplace.apk, byte length identical to the
original), so it can be written straight over the vendor copy.

Usage: python m43_install_launcher.py <emmc.img> [apk] [--check]
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ext4read import Ext4  # noqa: E402

VEN_OFF = 3147776 * 512
APK = "/app/HumaxLauncher/HumaxLauncher.apk"


def put(img, extents, data):
    pos = 0
    with open(img, "r+b") as f:
        for _eb, el, start in extents:
            for i in range(el):
                if pos >= len(data):
                    break
                chunk = data[pos:pos + 4096]
                f.seek(VEN_OFF + (start + i) * 4096)
                f.write(chunk)
                pos += len(chunk)
        f.flush()
        os.fsync(f.fileno())
    return pos


def main():
    img = sys.argv[1]
    apk = os.path.join(HERE, "HumaxLauncher.inplace.apk")
    if len(sys.argv) > 2 and not sys.argv[2].startswith("--"):
        apk = sys.argv[2]
    e = Ext4(img, VEN_OFF)
    ino = e.lookup(APK)
    cur = e.read_file(ino)
    new = open(apk, "rb").read()
    print("installed %d B, new %d B, md5 %s"
          % (len(cur), len(new), hashlib.md5(cur).hexdigest()[:12]))
    if "--check" in sys.argv:
        return
    if len(cur) != len(new):
        raise SystemExit("length mismatch -- refuse to overwrite")
    if cur == new:
        print("already installed")
        return
    _n, exts = e.blocks(ino)
    print("wrote", put(img, exts, new), "bytes")
    after = Ext4(img, VEN_OFF).read_file(e.lookup(APK))
    print("verify equal:", after == new)


if __name__ == "__main__":
    main()
