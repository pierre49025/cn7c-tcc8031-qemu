import lzma
d = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
MAGIC = b'\xfd7zXZ\x00'
outs = []
i = d.find(MAGIC)
idx = 0
while i != -1:
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    buf = bytearray()
    p = i
    ok = True
    try:
        while p < len(d):
            chunk = d[p:p + (1 << 20)]
            buf += dec.decompress(chunk)
            p += len(chunk)
            if dec.eof:
                break
    except Exception as ex:
        ok = False
        print('#%d @0x%x FAIL %s' % (idx, i, ex))
    if ok:
        kind = 'other'
        h = bytes(buf[:8])
        if h[:3] == b'\x7fEL': kind = 'ELF'
        elif h.startswith(b'dex'): kind = 'DEX'
        elif h.startswith(b'PK'): kind = 'ZIP'
        elif h.startswith(b'\x1f\x8b'): kind = 'gz'
        elif h.startswith(b'ANDROID'): kind = 'sparse'
        name = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\initblob_%02d_%s.bin' % (idx, kind)
        open(name, 'wb').write(buf)
        outs.append((idx, i, len(buf), kind, name))
        print('#%d @0x%08x .. 0x%08x  out=%9d  %-5s %s' % (idx, i, p, len(buf), kind, bytes(buf[:48])))
    idx += 1
    i = d.find(MAGIC, p if ok else i + 4)
print('total streams', idx, 'ok', len(outs))
