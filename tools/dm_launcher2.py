import zipfile
a = zipfile.ZipFile(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\launcher_s1.apk')
b = zipfile.ZipFile(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\launcher_c3.apk')
na = {i.filename: i.file_size for i in a.infolist()}
nb = {i.filename: i.file_size for i in b.infolist()}
print('仅定制版有的条目:')
for k in sorted(set(nb) - set(na)):
    print('  + %-60s %d' % (k, nb[k]))
print('仅原厂有的条目:')
for k in sorted(set(na) - set(nb)):
    print('  - %-60s %d' % (k, na[k]))
print('尺寸变化>1KB:')
for k in sorted(set(na) & set(nb)):
    if abs(nb[k] - na[k]) > 1024:
        print('  ~ %-58s %8d -> %8d (%+d)' % (k, na[k], nb[k], nb[k] - na[k]))
# 在 resources.arsc / 其它条目里找 CarPlay 字符串（UTF-8 与 UTF-16LE）
import re
for tag, z in (('s1', a), ('c3', b)):
    hits = []
    for i in z.infolist():
        if i.file_size > 6_000_000 or i.filename.endswith('.so'):
            continue
        d = z.read(i.filename)
        for pat, lbl in ((b'carplay', 'ascii'), ('carplay'.encode('utf-16-le'), 'utf16'),
                         (b'CarPlay', 'Camel'), ('CarPlay'.encode('utf-16-le'), 'Camel16'),
                         (b'androidauto', 'aa'), (b'AndroidAuto', 'AA')):
            if pat in d:
                hits.append((i.filename, lbl, d.count(pat)))
    print('== %s 关键字命中: %s' % (tag, hits[:20]))
