"""Walk two ext4 images and diff their file path sets."""
import sys
sys.path.insert(0, r'.')
from ext4read import Ext4

S_IFDIR = 0x4000


def walk(e, ino, path, out, depth=0, maxdepth=14):
    if depth > maxdepth:
        return
    try:
        entries = e.listdir(ino)
    except Exception:
        return
    for name, child in entries.items():
        if name in ('.', '..'):
            continue
        p = path.rstrip('/') + '/' + name
        out.add(p)
        try:
            st = e.inode(child)
            mode = st['mode'] if isinstance(st, dict) else st[0]
        except Exception:
            continue
        if (mode & 0xF000) == S_IFDIR:
            walk(e, child, p, out, depth + 1, maxdepth)


def collect(img):
    e = Ext4(img, 0)
    out = set()
    walk(e, e.lookup('/'), '', out)
    return e, out


A = r'C:\Users\Aipi\Desktop\new\伊兰特刷机包\伊兰特全功能包\system.img'
B = r'dm\system_custom.img'
ea, sa = collect(A)
eb, sb = collect(B)
only_a = sorted(sa - sb)
only_b = sorted(sb - sa)
print('full paths', len(sa), 'dm paths', len(sb))
print('--- only in full (%d) ---' % len(only_a))
for x in only_a[:150]:
    print('  ' + x)
print('--- only in dm (%d) ---' % len(only_b))
for x in only_b[:150]:
    print('  ' + x)
