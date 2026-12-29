import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
e = Ext4(IMG, 1048576)
d = e.read_file(e.lookup('/init.rc'))
txt = d.decode('utf-8', 'replace')
lines = txt.split('\n')
for k, l in enumerate(lines):
    if ('user ' in l) or ('console' in l) or l.startswith('service '):
        print('%4d|%s' % (k, l))
