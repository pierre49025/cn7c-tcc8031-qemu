import sys

def load(p):
    d = {}
    for l in open(p, encoding='utf-8'):
        f = l.rstrip('\n').split('\t')
        d[f[0]] = (int(f[1]), f[2])
    return d

pairs = [(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\stage1_tree.tsv',
          r'D:\study\2026-12-25-14-53-34\qemu_work\dm_tree.tsv', 'system'),
         (r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_stage1_tree.tsv',
          r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_tree.tsv', 'vendor')]
for a_p, b_p, part in pairs:
    a, b = load(a_p), load(b_p)
    only_b = sorted((p, b[p]) for p in b if p not in a)
    only_a = sorted((p, a[p]) for p in a if p not in b)
    diff = sorted((p, a[p][0], b[p][0]) for p in a if p in b and a[p][0] != b[p][0])
    print('########', part, 'stage1 files', len(a), 'custom files', len(b))
    print('-- 定制新增', len(only_b))
    for p, v in only_b[:70]:
        print('   %10d %s' % (v[0], p))
    print('-- 原厂独有', len(only_a))
    for p, v in only_a[:25]:
        print('   %10d %s' % (v[0], p))
    print('-- 大小变化', len(diff))
    for p, x, y in diff[:40]:
        print('   %10d -> %10d  %s' % (x, y, p))
