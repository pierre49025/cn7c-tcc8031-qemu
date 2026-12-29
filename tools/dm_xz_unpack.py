import lzma, sys
d = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
start = 0x15c860
dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
out = bytearray()
CH = 1 << 22
pos = start
try:
    while pos < len(d) and len(out) < 300 * 1024 * 1024:
        chunk = d[pos:pos + CH]
        out += dec.decompress(chunk)
        pos += len(chunk)
        if dec.eof:
            break
except Exception as ex:
    print('decomp error after', len(out), ex)
print('consumed input to 0x%x, out=%d bytes (%.2f MB)' % (pos, len(out), len(out) / 1048576))
open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_payload_xz.bin', 'wb').write(out)
if out:
    print('head:', bytes(out[:64]))
    print('hex:', bytes(out[:64]).hex(' '))
