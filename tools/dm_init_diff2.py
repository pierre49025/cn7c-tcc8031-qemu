import subprocess, sys
d1 = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage1.bin', 'rb').read()
d3 = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
# 聚合差异段
ranges = []
cur = None
for k in range(len(d1)):
    if d1[k] != d3[k]:
        if cur is None:
            cur = [k, k + 1]
        else:
            cur[1] = k + 1
    else:
        if cur:
            ranges.append(cur)
            cur = None
if cur:
    ranges.append(cur)
big = [r for r in ranges if r[1] - r[0] >= 2]
print('差异段 >=2B 的:', len(big), ' 最大连续段:')
for a, b in sorted(big, key=lambda r: r[0] - r[1])[:15]:
    print('  0x%06x..0x%06x (%d B) s1=%s s3=%s' % (a, b, b - a, d1[a:b].hex(' '), d3[a:b].hex(' ')))
# 只在 stage3 有新增内容的位置（stage1 为 0 而 stage3 非 0）
print('--- 0x1000 之后首个差异 0x%x' % ranges[0][0] if ranges else '')
zh = [r for r in ranges if r[0] > 0x150000]
print('0x150000 后差异:', [(hex(a), hex(b), d1[a:b].hex(' '), d3[a:b].hex(' ')) for a, b in zh][:10])
# 追加区
app = d3[0x170000:]
print('追加区 len=%d head=%s' % (len(app), app[:48].hex(' ')))
print('追加区尾部 64B:', app[-64:].hex(' '))
for mg, nm in [(b'hsqs', 'squashfs'), (b'070701', 'cpio'), (b'\x1f\x8b', 'gzip'), (b'PK\x03\x04', 'zip'),
               (b'dex\n035', 'dex'), (b'\x28\xb5\x2f\xfd', 'zstd'), (b'ANDROID!', 'bootimg'),
               (b'\x3a\xff\x26\xed', 'sparse'), (b'\xfd7zXZ\x00', 'xz'), (b'BZh9', 'bzip2'),
               (b'cry', 'cry'), (b'CRY', 'CRY'), (b'INI', 'INI'), (b'\x00\x00\x00\x00\x00', 'zeros5')]:
    pos = []
    st = 0
    while True:
        i = app.find(mg, st)
        if i < 0 or len(pos) >= 4:
            break
        pos.append(hex(i))
        st = i + 1
    if pos and nm != 'zeros5':
        print('  %-10s %s' % (nm, pos))
