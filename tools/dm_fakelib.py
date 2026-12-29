import sys, zipfile, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 0)

def dump(path, out=None):
    data = e.read_file(e.lookup(path))
    if out:
        open(out, 'wb').write(data)
        print('wrote', out, len(data))
    return data

for p in ['/init.car.rc', '/system/fake-libs/libart.so']:
    d = dump(p)
    if len(d) < 4000:
        print('====', p)
        print(d.decode('utf-8', 'replace'))
    strs = re.findall(rb'[ -~]{6,}', d)
    print('==== strings', p, len(strs))
    for s in strs[:80]:
        print('   ', s.decode())

# lxm-app-menu assets that are not the vosk model
z = zipfile.ZipFile(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\lxm-app-menu.apk') if False else None
