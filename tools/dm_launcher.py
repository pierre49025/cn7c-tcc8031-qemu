import sys, zipfile, io, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
out = r'D:\study\2026-12-25-14-53-34\qemu_work\dm'
KEY = [b'carplay', b'CarPlay', b'androidauto', b'AndroidAuto', b'projected', b'ProjectedEnabled',
       b'dn8clauncher', b'PhoneProjection', b'startProjection']
for tag, img in (('s1', 'system_stage1.img'), ('c3', 'system_custom.img')):
    e = Ext4(r'%s\%s' % (out, img), 0)
    data = e.read_file(e.lookup('/system/vendor/app/HumaxLauncher/HumaxLauncher.apk')) if False else None
# vendor 分区里的 launcher
for tag, img, base in (('s1', 'vendor_stage1.img', 0), ('c3', 'vendor_custom.img', 0)):
    e = Ext4(r'%s\%s' % (out, img), base)
    data = e.read_file(e.lookup('/app/HumaxLauncher/HumaxLauncher.apk'))
    open(r'%s\launcher_%s.apk' % (out, tag), 'wb').write(data)
    z = zipfile.ZipFile(io.BytesIO(data))
    print('== %s launcher %d B, %d entries' % (tag, len(data), len(z.infolist())))
    blob = b''
    for i in z.infolist():
        if i.filename.endswith('.dex'):
            blob += z.read(i.filename)
            print('   %-20s %9d' % (i.filename, i.file_size))
    for k in KEY:
        print('   %-18s %d' % (k.decode(), blob.count(k)))
