"""Merge DRIVEMODS projection delta into the 全功能包 system image."""
import sys, time
sys.path.insert(0, r'.')
from ext4read import Ext4
from ext4write import Ext4RW

SRC = r'dm\system_custom.img'
DST = r'newpkg\system_mix.img'

src = Ext4(SRC, 0)
files = {
    '/system/app/CarPlay': ('CarPlay.apk', '/system/app/CarPlay/CarPlay.apk'),
    '/system/app/AndroidAuto': ('AndroidAuto.apk', '/system/app/AndroidAuto/AndroidAuto.apk'),
    '/system/app/ProjectedDB': ('ProjectedDB.apk', '/system/app/ProjectedDB/ProjectedDB.apk'),
    '/system/app/lxm-app-menu': ('lxm-app-menu.apk', '/system/app/lxm-app-menu/lxm-app-menu.apk'),
}
TINY = {
    '/': [('.cryseed', '/.cryseed'), ('.region', '/.region')],
}

t0 = time.time()
fs = Ext4RW(DST)
for d, (name, p) in files.items():
    data = src.read_file(src.lookup(p))
    parent = d.rsplit('/', 1)[0]
    if fs.lookup(d) is None:
        pino = fs.lookup(parent)
        fs.mkdir(pino, d.rsplit('/', 1)[1])
        print('mkdir', d)
    dino = fs.lookup(d)
    fs.write_file(dino, name, data)
    print('write %-28s %9d B' % (name, len(data)))

for parent, items in TINY.items():
    pino = fs.lookup(parent)
    for name, p in items:
        data = src.read_file(src.lookup(p))
        fs.write_file(pino, name, data)
        print('write /%-20s %9d B' % (name, len(data)))

print("counts", fs.fix_counts())
fs.close()
print('done in %.1fs' % (time.time() - t0))
