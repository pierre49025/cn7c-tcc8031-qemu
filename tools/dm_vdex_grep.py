import sys, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)

targets = [
    '/system/framework/oat/arm/android.humaxdigital.carlife.vdex',
    '/system/framework/boot-android.extension.car.vdex',
    '/system/framework/boot-ext.vdex',
    '/system/framework/boot.vdex',
    '/system/framework/oat/arm/services.vdex',
    '/system/framework/boot-framework.vdex',
]
pats = [b'com/humaxdigital/carplay', b'com/humaxdigital/androidauto', b'com/humaxdigital/projected',
        b'com/humaxdigital/automotive/phoneprojection', b'IAdmeta', b'CarPlayActivity', b'carplay/activity']
for p in targets:
    data = e.read_file(e.lookup(p))
    print('====', p, len(data))
    for pat in pats:
        n = data.count(pat)
        if n:
            print('   %-45s %d' % (pat.decode(), n))
            # first context
            i = data.find(pat)
            print('      ctx:', data[max(0, i-40):i+80].decode('latin-1'))
