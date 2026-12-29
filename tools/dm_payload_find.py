import sys, math, collections, binascii
d = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()

def ent(b):
    c = collections.Counter(b)
    n = len(b)
    return -sum((v / n) * math.log2(v / n) for v in c.values())

# 4KB 粒度找高熵区间边界
W = 4096
start = None
end = None
for o in range(0, len(d) - W, W):
    H = ent(d[o:o + W])
    if H > 7.9:
        if start is None:
            start = o
        end = o + W
print('high-entropy span 0x%x .. 0x%x  (%.2f MB)' % (start, end, (end - start) / 1048576))
print('span head:', d[start:start + 64].hex(' '))
print('span tail:', d[end - 64:end].hex(' '))
print('just before start:', d[start - 64:start].hex(' '))

# 常见容器/压缩魔数
magics = {b'\x28\xb5\x2f\xfd': 'zstd', b'\xfd7zXZ\x00': 'xz', b'\x1f\x8b': 'gzip',
          b'PK\x03\x04': 'zip', b'dex\n': 'dex', b'\x04\x22\x4d\x18': 'lz4',
          b'BZh': 'bzip2', b'\x89PNG': 'png', b'\x00\x00\x00\x0cJXL': 'jxl'}
print('--- 在 span 头部附近找魔数')
for off in range(max(0, start - 4096), min(len(d), start + 256)):
    for m, name in magics.items():
        if d[off:off + len(m)] == m:
            print('  %s at 0x%x' % (name, off))
print('span 长度 %d = 0x%x' % (end - start, end - start))
seed = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\cryseed.bin', 'wb')
