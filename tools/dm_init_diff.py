import sys
d1 = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage1.bin', 'rb').read()
d3 = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
print('stage1 %d  stage3 %d  delta=%d (0x%x)' % (len(d1), len(d3), len(d3) - len(d1), len(d3) - len(d1)))
print('stage1 内 xz 魔数位置:', [hex(i) for i in range(len(d1)) if d1[i:i + 6] == b'\xfd7zXZ\x00'][:5])
# 逐段差异
same = 0
diff_ranges = []
cur = None
for k in range(min(len(d1), len(d3))):
    eq = d1[k] == d3[k]
    if eq:
        same += 1
        if cur:
            diff_ranges.append((cur, k))
            cur = None
    else:
        if not cur:
            cur = k
if cur:
    diff_ranges.append((cur, len(d1)))
print('相同字节', same, '差异段数', len(diff_ranges))
for a, b in diff_ranges[:40]:
    print('  0x%06x..0x%06x  %d B' % (a, b, b - a))
if len(diff_ranges) > 40:
    print('  ... 共', len(diff_ranges))
# stage3 追加区结构
app = d3[0x170000:]
print('追加区 %d B; head %s' % (len(app), app[:32].hex(' ')))
for mg, nm in [(b'hsqs', 'squashfs'), (b'070701', 'cpio-newc'), (b'070702', 'cpio-crc'), (b'\x1f\x8b', 'gzip'),
               (b'PK\x03\x04', 'zip'), (b'dex\n035', 'dex'), (b'\x28\xb5\x2f\xfd', 'zstd'),
               (b'\x02\x21\x4c\x18', 'lz4'), (b'ANDROID!', 'bootimg'), (b'\x3a\xff\x26\xed', 'sparse'),
               (b'\xfd7zXZ\x00', 'xz'), (b'BZh9', 'bzip2'), (b'\x89LZO', 'lzo'), (b'CRY', 'CRY-magic'),
               (b'cry', 'cry'), (b'CRYP', 'CRYP')]:
    pos = [hex(i) for i in range(0, len(app)) if app[i:i + len(mg)] == mg][:3]
    if pos:
        print('  %-10s at %s' % (nm, pos))
