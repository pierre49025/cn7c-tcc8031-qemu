import numpy as np
b = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
s = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage1.bin', 'rb').read()
seg = b[0x170000:0x1ab4000]
n = 0x1568c0
a = np.frombuffer(seg[:n], dtype=np.uint8)
c = np.frombuffer(s[:n], dtype=np.uint8)
eq = (a == c)
print('前 0x%x 字节与 stock init 相同比例: %.4f' % (n, eq.mean()))
diff_idx = np.flatnonzero(~eq)
print('差异字节数', len(diff_idx), '首 10 个位置', [hex(int(i)) for i in diff_idx[:10]])
# 差异在最后 4KB 内的分布
if len(diff_idx):
    print('最后差异位置', hex(int(diff_idx[-1])))
# 打印 0x156000..0x156900 段内的相同性
for base in (0x156000, 0x156800, 0x1568c0, 0x157000, 0x160000):
    aa = seg[base:base + 64]
    cc = s[base:base + 64] if base + 64 <= len(s) else b''
    print('seg[0x%06x] = %s' % (base, aa.hex(' ')))
    if cc:
        print('  stock      = %s  %s' % (cc.hex(' '), 'SAME' if aa == cc else 'DIFF'))
