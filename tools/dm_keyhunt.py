import struct, os

# 精确 DER 特征：PKCS#1 RSAPrivateKey = SEQUENCE { INTEGER 0, INTEGER n(257B), INTEGER e, ... }
PRIV = b'\x02\x01\x00\x02\x82\x01\x01'
PUBMOD = b'\x02\x82\x01\x01\x00'
PEM = [b'-----BEGIN RSA PRIVATE KEY-----', b'-----BEGIN PRIVATE KEY-----',
       b'-----BEGIN ENCRYPTED PRIVATE KEY-----', b'-----BEGIN CERTIFICATE-----']

TARGETS = [
    (r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', 'system_custom.img'),
    (r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_custom.img', 'vendor_custom.img'),
    (r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_stage1.img', 'system_stage1.img'),
    (r'C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE\stage-3\bhcn-t3103c_update_custom.suf', 'stage3.suf'),
    (r'C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE\stage-2\bhcn-t3103c_flash_tool.exe', 'flash_tool.exe'),
    (r'C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE\stage-1\bhcn_t3103c_bootloader.suf', 'bootloader.suf'),
    (r'C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE\stage-1\bhcn_t3103c_micom.suf', 'micom.suf'),
]

def scan(path, label):
    if not os.path.exists(path):
        print('  [缺失] %s' % label)
        return
    size = os.path.getsize(path)
    found = {'priv': [], 'pem': [], 'pubmod': 0}
    f = open(path, 'rb')
    off = 0
    CH = 1 << 24
    prev = b''
    while True:
        chunk = f.read(CH)
        if not chunk:
            break
        buf = prev + chunk
        base = off - len(prev)
        st = 0
        while True:
            i = buf.find(PRIV, st)
            if i < 0:
                break
            found['priv'].append(base + i)
            st = i + 1
        for p in PEM:
            st = 0
            while True:
                i = buf.find(p, st)
                if i < 0:
                    break
                found['pem'].append((base + i, p[:28].decode()))
                st = i + 1
        found['pubmod'] += buf.count(PUBMOD)
        prev = buf[-64:]
        off += len(chunk)
    f.close()
    print('== %s (%d B)  私钥特征=%d  PEM=%d  2048位模数=%d' % (label, size, len(found['priv']), len(found['pem']), found['pubmod']))
    for o in found['priv'][:12]:
        print('    PRIV DER @0x%x' % o)
    for o, t in found['pem'][:12]:
        print('    PEM %s @0x%x' % (t, o))

for p, l in TARGETS:
    scan(p, l)
