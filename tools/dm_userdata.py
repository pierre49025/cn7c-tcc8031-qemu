import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img', 2148532224)
root = e.lookup('/')
print('userdata root entries:', sorted(e.listdir(root).keys()))

def walk(path, ino, depth=0, maxdepth=3):
    try:
        ent = e.listdir(ino)
    except Exception:
        return
    for n, i in sorted(ent.items()):
        if n in ('.', '..'):
            continue
        p = path + '/' + n
        nm = n.lower()
        try:
            sz = e.inode(i)['size']
        except Exception:
            sz = -1
        if any(k in nm for k in ('carpl', 'androidauto', 'project', 'carlife', 'lxm', 'drivemod')):
            print('%12s  %s' % (sz, p))
        if depth < maxdepth and (e.inode(i)['mode'] & 0xF000) == 0x4000:
            walk(p, i, depth + 1, maxdepth)

walk('', root)
