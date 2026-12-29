import sys, struct
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)

def mode_ino(path):
    ino = e.lookup(path)
    n = e.inode(ino)
    return ino, n

for p in ['/.cryseed', '/d', '/.region', '/init']:
    try:
        ino, n = mode_ino(p)
        kind = {0x4000: 'dir', 0x8000: 'file', 0xa000: 'symlink'}.get(n['mode'] & 0xF000, hex(n['mode'] & 0xF000))
        print(p, 'ino', ino, kind, 'size', n['size'], 'mode', oct(n['mode']))
        if kind == 'file' and n['size'] < 4096:
            print('   data:', e.read_file(ino).hex(' '))
        if kind == 'symlink':
            print('   target:', n['iblock'][:n['size']])
    except Exception as ex:
        print(p, 'ERR', ex)

# scan /init for embedded dex/zip magic and high-entropy chunks
ino = e.lookup('/init')
n = e.inode(ino)
data = e.read_file(ino)
print('init size', len(data))
for sig, name in [(b'dex\n035', 'dex035'), (b'dex\n036', 'dex036'), (b'dex\n038', 'dex038'),
                  (b'PK\x03\x04', 'zip'), (b'\x1f\x8b\x08', 'gzip'), (b'cryseed', 'cryseed'),
                  (b'carplay', 'carplay_lc'), (b'CarPlay', 'CarPlay'),
                  (b'androidauto', 'androidauto_lc'), (b'AndroidAuto', 'AndroidAuto'),
                  (b'AES', 'AES')]:
    offs = []
    i = data.find(sig)
    while i >= 0 and len(offs) < 8:
        offs.append(i)
        i = data.find(sig, i + 1)
    if offs:
        print('%-14s %d hits %s' % (name, len(offs), [hex(o) for o in offs]))

# ELF header?
print('head', data[:20].hex(' '))
with open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_custom', 'wb') as f:
    f.write(data)
