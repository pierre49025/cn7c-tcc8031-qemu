import sys, json, os, math, collections
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\.workbuddy\tmp-sysimg\system_rebuilt.img'
e = Ext4(IMG, 0)

bp = e.read_file(e.lookup('/system/build.prop')).decode('utf-8', 'replace')
keys = ('ro.product.', 'ro.build.', 'ro.software', 'ro.fota', 'ro.odm', 'persist.sys.', 'ro.debuggable', 'ro.secure')
for line in bp.splitlines():
    if any(line.startswith(k) for k in keys) or 'drivemod' in line.lower() or 'mod' in line.lower()[:20]:
        print(line)
