import math
import re


def ent(data):
    if not data:
        return 0.0
    cnt = [0] * 256
    for c in data:
        cnt[c] += 1
    n = len(data)
    return -sum((c / n) * math.log2(c / n) for c in cnt if c)


def show(path, label, base=None):
    d = open(path, 'rb').read()
    print('== %s  %d 字节  熵=%.3f  可打印率=%.3f' % (label, len(d), ent(d), sum(1 for c in d if 32 <= c < 127) / max(1, len(d))))
    print('   首 48 字节:', d[:48].hex())
    # 每 4K 熵抽样
    print('   前若干 4K 块熵:', ['%.2f' % ent(d[i:i + 4096]) for i in range(0, min(len(d), 65536), 4096)][:8])
    strs = re.findall(rb'[ -~]{8,}', d[:400000])
    print('   前 400K 中的 ASCII 串(前 15):')
    for s in strs[:15]:
        print('     ', s[:90])


show(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\emu_mmap_10100000_a3990.bin', '匿名缓冲 670KB')
show(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', '原始 /init 文件', None)
d = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\emu_seg_after.bin', 'rb').read()
# 段导出从 lo=0x8000 开始，载荷段 0x370000 -> 偏移 0x368000
p = d[0x368000:0x368000 + 0x1944000]
print('== 仿真后载荷段 熵=%.3f 可打印=%.3f' % (ent(p), sum(1 for c in p if 32 <= c < 127) / len(p)))
print('   首 48:', p[:48].hex())
print('   4K 熵抽样:', ['%.2f' % ent(p[i:i + 4096]) for i in range(0, 65536, 4096)][:8])
