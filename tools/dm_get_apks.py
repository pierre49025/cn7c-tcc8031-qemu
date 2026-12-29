import sys, os
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

e = Ext4(r'D:\study\2026-12-25-14-53-34\.workbuddy\tmp-sysimg\system_rebuilt.img', 0)
out = r'D:\study\2026-12-25-14-53-34\qemu_work\dm'
os.makedirs(out, exist_ok=True)
items = {
    '/system/app/CarPlay/CarPlay.apk': 'CarPlay.apk',
    '/system/app/AndroidAuto/AndroidAuto.apk': 'AndroidAuto.apk',
    '/system/app/ProjectedDB/ProjectedDB.apk': 'ProjectedDB.apk',
    '/system/app/uSTAR/uSTAR.apk': 'uSTAR.apk',
    '/system/app/BaiduAdapterService/BaiduAdapterService.apk': 'BaiduAdapterService.apk',
}
for p, name in items.items():
    ino = e.lookup(p)
    data = e.read_file(ino)
    with open(os.path.join(out, name), 'wb') as f:
        f.write(data)
    print('wrote', name, len(data))
