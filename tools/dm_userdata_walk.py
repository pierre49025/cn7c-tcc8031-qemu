import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img', 2148532224)
root = 2
def walk(ino, path, depth=0, maxdepth=3):
    if depth > maxdepth:
        return
    try:
        d = e.listdir(ino)
    except Exception as ex:
        print('  ERR', path, ex)
        return
    for nm, i in sorted(d.items()):
        p = path + '/' + nm
        try:
            st = e.inode(i)
        except Exception:
            continue
        if st['mode'] & 0x4000:
            print('  DIR ', p)
            if any(k in nm.lower() for k in ('cry', 'simf', 'carplay', 'admeta', 'local', 'app', 'dalvik')):
                walk(i, p, depth + 1, 4)
            else:
                walk(i, p, depth + 1, maxdepth)
        else:
            if st['size'] > 100000 or nm.endswith(('.dex', '.jar', '.apk', '.bin', '.so')):
                print('  FILE %-70s %10d' % (p, st['size']))
print('--- /data 顶层')
walk(root, '/data', 0, 2)

