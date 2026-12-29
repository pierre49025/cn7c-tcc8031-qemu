import sys, zipfile, io, re, os
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

cust = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)
vend = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_custom.img', 0)

def show(pat, data, span=120, limit=4, label=''):
    out = []
    st = 0
    while len(out) < limit:
        i = data.find(pat, st)
        if i < 0:
            break
        txt = ' '.join(''.join(c if 32 <= ord(c) < 127 else ' ' for c in data[max(0, i - span):i + span].decode('latin-1')).split())
        out.append(txt)
        st = i + 1
    if out:
        print('  [%s] %s' % (label, pat.decode('latin-1')))
        for t in out:
            print('       ', t[:230])

# 1) MFi 地址线索
d = vend.read_file(vend.lookup('/lib/libsimfapple.so'))
for pat in [b'/dev/i2c-3', b'i2c-3', b'i2c-1', b'Authentication Device', b'getCertificate']:
    show(pat, d, 200, 2, 'libsimfapple')

d = vend.read_file(vend.lookup('/lib/libsimfengine.so'))
for pat in [b'ADMETA_OPTION_APPLEAUTH_URL', b'CARPLAY_KEYCHAIN', b'run/media/rw', b'IsCarPlayDevice']:
    show(pat, d, 150, 2, 'libsimfengine')

# 3) Apple USB id
print('== 搜索 05ac / Apple VID')
for e, name, base in ((vend, 'vendor', 0), (cust, 'system', 0)):
    pass
for p in ['/etc/init/init.tcc803x.usb.rc', '/etc/permissions/android.hardware.usb.host.xml']:
    try:
        t = vend.read_file(vend.lookup(p)).decode('utf-8', 'replace')
        print('  --', p, t[:400].replace('\n', ' | ')[:300])
    except Exception as ex:
        print('  ', p, 'ERR', ex)

# 4) 设置里的投影源
z = zipfile.ZipFile(io.BytesIO(cust.read_file(cust.lookup('/system/app/CarSettingsHumax/CarSettingsHumax.apk'))))
for n in z.namelist():
    if n.endswith('.dex'):
        dd = z.read(n)
        for pat in [b'projection', b'Projection', b'carplay', b'CarPlay', b'carlife', b'Baicarlife', b'baidu']:
            c = dd.count(pat)
            if c:
                print('   CarSettingsHumax/%s %-14s %d' % (n, pat.decode(), c))
        for pat in [b'projection', b'Projection']:
            show(pat, dd, 110, 3, 'settings/' + n)
