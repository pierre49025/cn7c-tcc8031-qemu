import sys, time
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
OUT = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\stock_tree.tsv'
e = Ext4(IMG, 1048576)
rows = []
stack = [('', 2)]
n_dir = 0
while stack:
    path, ino = stack.pop()
    try:
        ent = e.listdir(ino)
    except Exception:
        continue
    n_dir += 1
    for name, i in ent.items():
        if name in ('.', '..'):
            continue
        p = path + '/' + name
        try:
            n = e.inode(i)
        except Exception:
            continue
        isdir = (n['mode'] & 0xF000) == 0x4000
        rows.append((p, n['size'], 'd' if isdir else 'f', i))
        if isdir:
            stack.append((p, i))
with open(OUT, 'w', encoding='utf-8') as f:
    for p, size, kind, ino in rows:
        f.write('%s\t%d\t%s\t%d\n' % (p, size, kind, ino))
print('DONE dirs', n_dir, 'rows', len(rows))
