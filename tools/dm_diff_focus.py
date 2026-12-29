import io
def load(p):
    m = {}
    for line in open(p, encoding='utf-8'):
        parts = line.rstrip('\n').split('\t')
        if len(parts) < 3:
            continue
        path, size, typ = parts[0], parts[1], parts[2]
        try:
            m[path] = int(size)
        except ValueError:
            m[path] = 0
    return m

s1 = load(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\stage1_tree.tsv')
c3 = load(r'D:\study\2026-12-25-14-53-34\qemu_work\dm_tree.tsv')
only1 = sorted(set(s1) - set(c3))
only3 = sorted(set(c3) - set(s1))
diff = sorted((p, s1[p], c3[p]) for p in set(s1) & set(c3) if s1[p] != c3[p])
print('only stage1', len(only1), ' only stage3', len(only3), ' size-diff', len(diff))
print('--- 新增(仅定制)')
for p in only3:
    print('  + %-80s %10d' % (p, c3[p]))
print('--- 删除(仅原厂)')
for p in only1:
    print('  - %-80s %10d' % (p, s1[p]))
print('--- 尺寸变化 非 app/ 目录')
for p, a, b in diff:
    if '/app/' in p or '/priv-app/' in p:
        continue
    print('  ~ %-78s %10d -> %10d (%+d)' % (p, a, b, b - a))
print('--- 尺寸变化 app/ 目录(仅列变化>4KB)')
for p, a, b in diff:
    if ('/app/' in p or '/priv-app/' in p) and abs(b - a) > 4096:
        print('  ~ %-78s %10d -> %10d (%+d)' % (p, a, b, b - a))
