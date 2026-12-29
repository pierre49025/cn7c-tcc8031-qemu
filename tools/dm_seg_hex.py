init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
print('file size', len(init))
for base in (0x170000, 0x170010, 0x170100, 0x370760 - 0x370000 + 0x170000):
    print('off 0x%x:' % base, init[base:base + 64].hex())
# 统计从 0x170000 起多少字节为 0
i = 0x170000
nz = 0
while i < len(init) and init[i] == 0:
    i += 1
    nz += 1
print('从 0x170000 起连续零字节 = %d (0x%x)' % (nz, nz))
print('第一个非零处 0x%x: %s' % (i, init[i:i + 48].hex()))
seg = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\emu_seg_after.bin', 'rb').read()
print('emu seg off 0x368000:', seg[0x368000:0x368040].hex())
