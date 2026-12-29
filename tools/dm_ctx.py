import sys, zipfile, io, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

cust = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)

def apk(path):
    return zipfile.ZipFile(io.BytesIO(cust.read_file(cust.lookup(path))))

def ctx(data, pat, span=90, limit=6):
    out = []
    st = 0
    while len(out) < limit:
        i = data.find(pat, st)
        if i < 0:
            break
        chunk = data[max(0, i - span):i + span * 2]
        txt = ''.join(ch if 32 <= ord(ch) < 127 else ' ' for ch in chunk.decode('latin-1'))
        out.append(' '.join(txt.split()))
        st = i + 1
    return out

for path in ['/system/app/lxm-app-menu/lxm-app-menu.apk',
             '/system/app/ProjectedDB/ProjectedDB.apk',
             '/system/priv-app/HmxVcrm/HmxVcrm.apk',
             '/system/app/bt_setting/bt_setting.apk',
             '/system/priv-app/CarMainService/CarMainService.apk']:
    z = apk(path)
    print('=' * 10, path)
    for n in z.namelist():
        if not n.endswith('.dex'):
            continue
        d = z.read(n)
        for pat in (b'carplay', b'CarPlay', b'ProjectedEnabled', b'ProjectedDisabled', b'AndroidAuto', b'projected'):
            for c in ctx(d, pat):
                print('  [%s/%s] %s' % (n, pat.decode(), c[:260]))
