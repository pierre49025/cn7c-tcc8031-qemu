import lzma, zlib
d = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
i = d.find(b'\xfd7zXZ\x00', 0x150000, 0x170000)
while i != -1:
    print('magic at 0x%x   streamflags=%s  crc_check=%s  crc_of_flags=%s' % (
        i, d[i+6:i+8].hex(' '), d[i+8:i+12].hex(' '), '%08x' % zlib.crc32(d[i+6:i+8])))
    # 试解
    try:
        dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
        out = dec.decompress(d[i:i + (1 << 24)])
        print('   OK out=%d eof=%s head=%s' % (len(out), dec.eof, bytes(out[:32])))
    except Exception as ex:
        print('   fail:', ex)
    i = d.find(b'\xfd7zXZ\x00', i + 1, 0x170000)
