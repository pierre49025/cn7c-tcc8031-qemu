import sys, os, json, time
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = sys.argv[1] if len(sys.argv) > 1 else r'D:\study\2026-12-25-14-53-34\.workbuddy\tmp-sysimg\system_rebuilt.img'
OUT = sys.argv[2] if len(sys.argv) > 2 else r'D:\study\2026-12-25-14-53-34\qemu_work\dm_tree.tsv'
e = Ext4(IMG, 0)

rows = []
t0 = time.time()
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
    if n_dir % 200 == 0:
        print('dirs', n_dir, 'rows', len(rows), '%.0fs' % (time.time() - t0), flush=True)

with open(OUT, 'w', encoding='utf-8') as f:
    for p, size, kind, ino in rows:
        f.write('%s\t%d\t%s\t%d\n' % (p, size, kind, ino))
print('DONE dirs', n_dir, 'rows', len(rows), '%.0fs' % (time.time() - t0))
