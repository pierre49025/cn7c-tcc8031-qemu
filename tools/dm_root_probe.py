import sys, os
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

p = r'D:\study\2026-12-25-14-53-34\.workbuddy\tmp-sysimg\system_rebuilt.img'
e = Ext4(p, 0)
root = e.lookup('/')

def show(path):
    try:
        ino = e.lookup(path)
    except Exception as ex:
        print('lookup fail', path, ex); return
    if ino is None:
        print('missing', path); return
    info = e.info(ino) if hasattr(e, 'info') else None
    try:
        d = e.listdir(ino)
        print('DIR', path, 'ino', ino, 'n', len(d))
        for n, i in sorted(d.items()):
            sz = ''
            try:
                sz = e.size(i) if hasattr(e, 'size') else ''
            except Exception:
                pass
            print('   ', n, i, sz)
    except Exception as ex:
        print('FILE', path, 'ino', ino, '(not dir)', ex)

for t in ['.cryseed', '.region', 'd', 'system']:
    show('/' + t)
