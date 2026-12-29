def load(p):
    m = {}
    for line in open(p, encoding='utf-8'):
        parts = line.rstrip('\n').split('\t')
        if len(parts) < 2:
            continue
        try:
            m[parts[0]] = int(parts[1])
        except ValueError:
            m[parts[0]] = 0
    return m
s1 = load(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_stage1_tree.tsv')
c3 = load(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_tree.tsv')
only1 = sorted(set(s1) - set(c3))
only3 = sorted(set(c3) - set(s1))
diff = sorted((p, s1[p], c3[p]) for p in set(s1) & set(c3) if s1[p] != c3[p])
print('vendor: only1=%d only3=%d diff=%d' % (len(only1), len(only3), len(diff)))
for p in only3:
    print('  + %-70s %10d' % (p, c3[p]))
for p in only1:
    print('  - %-70s %10d' % (p, s1[p]))
for p, a, c in diff:
    print('  ~ %-70s %10d -> %10d (%+d)' % (p, a, c, c - a))
