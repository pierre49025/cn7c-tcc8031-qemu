import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img', 2148532224)

def listdir(ino):
    d = e.listdir(ino)
    return {k: v for k, v in d.items() if k not in ('.', '..')}

def walk(ino, path, depth=0, maxdepth=4):
    if depth > maxdepth:
        return
    for nm, i in sorted(listdir(ino).items()):
        p = path + '/' + nm
        try:
            st = e.inode(i)
        except Exception:
            continue
        if st['mode'] & 0xF000 == 0x4000:
            print('  DIR  %s' % p)
            if 'dalvik' in nm or 'custom' in nm or 'local' in nm or nm == 'app' or nm == 'system':
                walk(i, p, depth + 1, maxdepth)
        else:
            print('  FILE %-72s %10d' % (p, st['size']))

print('--- /data/.custom')
try:
    walk(e.lookup('/.custom'), '/data/.custom', 0, 3)
except Exception as ex:
    print('  无 /data/.custom', ex)
print('--- /data/local')
try:
    walk(e.lookup('/local'), '/data/local', 0, 3)
except Exception as ex:
    print('  无', ex)
print('--- /data/dalvik-cache')
try:
    walk(e.lookup('/dalvik-cache'), '/data/dalvik-cache', 0, 2)
except Exception as ex:
    print('  无', ex)
