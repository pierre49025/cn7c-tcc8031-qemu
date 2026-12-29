import sys, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

e = Ext4(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_custom.img', 0)
libs = ['/lib/libsimfapple.so', '/lib/libsimfplugin.so', '/lib/libsimfsdk.so',
        '/lib/libsimfengine.so', '/lib/libsimfhal.so', '/lib/libsimfmedia.so',
        '/bin/SimfSDKTestDataPort', '/bin/auto_svc']
pats = [b'carplay', b'CarPlay', b'iAP2', b'iap2', b'MFi', b'mfi', b'AirPlay', b'airplay',
        b'i2c-3', b'/dev/i2c', b'AuthenticationCertificate', b'ChallengeResponse', b'SerialNumber',
        b'0x10', b'coproc', b'apple']
for p in libs:
    try:
        d = e.read_file(e.lookup(p))
    except Exception as ex:
        print(p, 'ERR', ex)
        continue
    print('==== %s (%d B)' % (p, len(d)))
    for pat in pats:
        c = d.count(pat)
        if c:
            i = d.find(pat)
            chunk = d[max(0, i - 60):i + 60]
            txt = ' '.join(''.join(ch if 32 <= ord(ch) < 127 else ' ' for ch in chunk.decode('latin-1')).split())
            print('   %-26s %-4d  %s' % (pat.decode(), c, txt[:150]))
