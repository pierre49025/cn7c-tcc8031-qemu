import sys, zipfile, io
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

stock = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img', 1048576)
cust = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)

for name, e in (('STOCK', stock), ('CUSTOM', cust)):
    print('=====', name)
    try:
        d = e.listdir(e.lookup('/system/app'))
        keys = [k for k in d if 'ar' in k.lower() or 'play' in k.lower() or 'auto' in k.lower() or 'project' in k.lower() or 'lxm' in k.lower()]
        print('  app matches:', keys)
        for k in keys:
            sub = e.listdir(d[k])
            for fn, fi in sub.items():
                if fn in ('.', '..'):
                    continue
                print('     %-22s %-24s %d' % (k, fn, e.inode(fi)['size']))
    except Exception as ex:
        print('  ERR', ex)

# dex 内容检索
targets = ['/system/priv-app/CarMainService/CarMainService.apk',
           '/system/priv-app/HmxVcrm/HmxVcrm.apk',
           '/system/app/bt_setting/bt_setting.apk',
           '/system/app/CarPlay/CarPlay.apk']
for p in targets:
    try:
        data = cust.read_file(cust.lookup(p))
        z = zipfile.ZipFile(io.BytesIO(data))
    except Exception as ex:
        print(p, 'ERR', ex)
        continue
    print('====', p)
    for n in z.namelist():
        if not n.endswith('.dex'):
            continue
        d = z.read(n)
        for pat in (b'com/humaxdigital/carplay', b'com/humaxdigital/androidauto', b'carplay/CarPlayService',
                    b'phoneprojection', b'ProjectedEnabled', b'carplay'):
            c = d.count(pat)
            if c:
                print('   %-28s %-22s %d' % (n, pat.decode(), c))
