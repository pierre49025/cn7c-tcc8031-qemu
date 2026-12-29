import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img', 2148532224)

def ls(ino):
    return {k: v for k, v in e.listdir(ino).items() if k not in ('.', '..')}

hit = []
def walk(ino, path, depth=0, maxd=5):
    if depth > maxd:
        return
    for nm, i in sorted(ls(ino).items()):
        p = path + '/' + nm
        st = e.inode(i)
        isdir = (st['mode'] & 0xF000) == 0x4000
        low = nm.lower()
        if any(k in low for k in ('license', 'device', 'cry', 'custom', '.bin')) or (not isdir and nm.endswith('.bin')):
            hit.append((p, st['size'], isdir))
        if isdir and depth < maxd and low not in ('sdcard',):
            walk(i, p, depth + 1, maxd)

walk(e.lookup('/'), '/data', 0, 5)
print('--- 命中 license/device/cry/custom/bin 的路径')
for p, sz, isdir in hit[:40]:
    print('  %-70s %10d %s' % (p, sz, 'DIR' if isdir else ''))
print('--- /data/app')
try:
    for nm, i in sorted(ls(e.lookup('/app')).items()):
        st = e.inode(i)
        print('  %-60s %s %d' % (nm, 'DIR' if (st['mode'] & 0xF000) == 0x4000 else 'FILE', st['size']))
except Exception as ex:
    print('  ', ex)
print('--- /data/dalvik-cache/arm')
try:
    for nm, i in sorted(ls(e.lookup('/dalvik-cache/arm')).items()):
        print('  %-80s %10d' % (nm, e.inode(i)['size']))
except Exception as ex:
    print('  ', ex)
