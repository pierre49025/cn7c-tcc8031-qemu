import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
BASE = 1048576
e = Ext4(IMG, BASE)
ino = e.lookup('/init.rc')
d = e.read_file(ino)
print('init.rc size', len(d))
txt = d.decode('utf-8', 'replace')
lines = txt.split('\n')
for k, l in enumerate(lines):
    if 'console' in l or 'user shell' in l or l.strip().startswith('service '):
        print('%4d| %s' % (k, l))
