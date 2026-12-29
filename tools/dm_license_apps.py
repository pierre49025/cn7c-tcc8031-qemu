import sys, zipfile, io, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

OUT = r'D:\study\2026-12-25-14-53-34\qemu_work\dm'
KEY = [b'license', b'License', b'LICENSE', b'device-id', b'device_id', b'deviceId',
       b'activate', b'Activate', b'activation', b'cryseed', b'device-license']
APKS = [
    ('vendor', '/priv-app/HumaxSetupCN7c/HumaxSetupCN7c.apk'),
    ('vendor', '/app/HumaxEngineeringMode/HumaxEngineeringMode.apk'),
    ('system', '/app/CarSettingsHumax/CarSettingsHumax.apk'),
    ('system', '/priv-app/Settings/Settings.apk'),
]
IMGS = {'vendor': (r'%s\vendor_custom.img' % OUT, 0), 'system': (r'%s\system_custom.img' % OUT, 0)}

for part, path in APKS:
    img, base = IMGS[part]
    e = Ext4(img, base)
    try:
        data = e.read_file(e.lookup(path))
    except Exception as ex:
        print('跳过 %s: %s' % (path, ex))
        continue
    name = path.rsplit('/', 1)[-1]
    z = zipfile.ZipFile(io.BytesIO(data))
    blob = b''
    dexes = []
    for i in z.infolist():
        if i.filename.endswith('.dex') or i.filename.endswith('.so') or i.filename == 'resources.arsc':
            blob += z.read(i.filename)
            dexes.append((i.filename, i.file_size))
    print('== %s  %d B  %s' % (path, len(data), dexes))
    hits = []
    for k in KEY:
        c = blob.count(k)
        if c:
            hits.append((k.decode(), c))
    print('   关键字:', hits)
    for k in KEY[:6]:
        st = 0
        n = 0
        while n < 3:
            i = blob.find(k, st)
            if i < 0:
                break
            ctx = blob[max(0, i - 40):i + 60].decode('latin-1', 'replace')
            print('   [%s] ...%s...' % (k.decode(), ctx.replace('\x00', '.')))
            st = i + 1
            n += 1
