init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = init[0x170000:0x170000 + 0x1944000]
buf = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\emu_mmap_10100000_a3990.bin', 'rb').read()
print('buf len', len(buf))
print('buf[:64]', buf[:64].hex())
for magic in (b'\x7fELF', b'dex\n035', b'PK\x03\x04'):
    print('  buf 中 %r 命中=%d' % (magic, buf.count(magic)))
# 缓冲区内容是否来自段（用前 32 字节搜索）
needle = buf[0x18:0x48]
i = seg.find(needle)
print('buf[0x18:0x48] 在段中的位置: %s' % (('0x%x' % i) if i >= 0 else '未找到'))
needle2 = buf[0x1000:0x1040]
print('buf[0x1000:0x1040] 在段中: %s' % (('0x%x' % seg.find(needle2)) if seg.find(needle2) >= 0 else '未找到'))
# 前 512 字节里非零比例与结构
print('buf[:0x200] hex:', buf[:0x200].hex())
