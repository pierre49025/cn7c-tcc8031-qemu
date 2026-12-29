import sys, zipfile, io, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

src = open(r'D:\study\2026-12-25-14-53-34\qemu_work\axml_parse.py', encoding='utf-8').read()
ns = {}
exec(src.split("for n in [")[0], ns)
parse_axml = ns['parse_axml']

cust = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)

def apk(path):
    return zipfile.ZipFile(io.BytesIO(cust.read_file(cust.lookup(path))))

z = apk('/system/app/CarPlay/CarPlay.apk')
print('==== carplay_keys.xml (raw first 300B hex)')
d = z.read('res/xml/carplay_keys.xml')
print(d[:300].hex(' '))
try:
    for tag, attrs in parse_axml(d):
        print('  ', tag.strip(), {k: v for k, t, v in attrs})
except Exception as ex:
    print('  parse err', ex)

za = apk('/system/app/AndroidAuto/AndroidAuto.apk')
for name in ['res/xml/usb_device_filter.xml', 'res/xml/accessory_filter.xml']:
    print('====', name)
    try:
        for tag, attrs in parse_axml(za.read(name)):
            print('  ', tag.strip(), {k: v for k, t, v in attrs})
    except Exception as ex:
        print('  parse err', ex)

print('==== AndroidAuto manifest 关键项')
for tag, attrs in parse_axml(za.read('AndroidManifest.xml')):
    t = tag.strip()
    d2 = {k: v for k, t2, v in attrs}
    if t in ('manifest', 'activity', 'service', 'receiver', 'provider', 'activity-alias', 'uses-permission', 'meta-data'):
        keep = {k: v for k, v in d2.items() if k in ('package', 'versionName', 'versionCode', 'sharedUserId', 'name', 'exported', 'enabled', 'permission', 'targetActivity', 'authorities')}
        print('  %-16s %s' % (t, keep))
