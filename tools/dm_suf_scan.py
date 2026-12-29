import sys, struct

p = r'D:\study\2026-12-25-14-53-34\qemu_work\stage3_custom.suf'
f = open(p, 'rb')
head = f.read(1024)
print('--- first 256 bytes ---')
for off in range(0, 256, 16):
    chunk = head[off:off+16]
    print('%08x  %-48s %s' % (off, chunk.hex(' '), ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)))

sigs = {
    b'3a\xff\x26\xed': 'sparse_le',
    b'\xed\x26\xff\x3a': 'sparse_be',
    b'ANDROID!': 'bootimg',
    b'\x53\xef': 'ext4_magic',
    b'PK\x03\x04': 'zip',
    b'\x1f\x8b': 'gzip',
}
f.seek(0)
size = 0
CH = 1 << 24
hits = {k: [] for k in sigs}
ext4_at = []
while True:
    buf = f.read(CH)
    if not buf:
        break
    for sig, name in sigs.items():
        start = 0
        while True:
            i = buf.find(sig, start)
            if i < 0:
                break
            abs_off = size + i
            hits[name].append(abs_off)
            if name == 'ext4_magic':
                ext4_at.append(abs_off - 0x438)
            start = i + 1
    size += len(buf)
print('--- total', size)
for name in hits:
    v = hits[name]
    print(name, len(v), [hex(x) for x in v[:12]])
