import sys, collections, re
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

LIC = r'D:\study\2026-12-25-14-53-34\qemu_work\lic'
def modulus(txt):
    line = open(txt).read().strip()
    hexs = line.split('=', 1)[1]
    return bytes.fromhex(hexs)

mods = {'custom(HUMAX OTA K2)': modulus(LIC + r'\mod_custom.txt'),
        'factory(bhmc.humaxdigital)': modulus(LIC + r'\mod_factory.txt')}
print('模数长度', {k: len(v) for k, v in mods.items()})

pats = [b'device-license', b'device_license', b'devicelicense', b'device-id', b'device_id',
        b'license.bin', b'licenseKey', b'LICENSE', b'License', b'activate', b'Activate',
        b'cert_custom', b'cryseed', b'.cry', b'CustomBuild', b'K2', b'locallicense']
pats = [p for p in pats if len(p) >= 5]

TARGETS = [
    (r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img', r'D:\study\2026-12-25-14-53-34\qemu_work\dm_tree.tsv', 'system'),
    (r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_custom.img', r'D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_tree.tsv', 'vendor'),
]

for img, tsv, tag in TARGETS:
    e = Ext4(img, 0)
    tree = [l.rstrip('\n').split('\t') for l in open(tsv, encoding='utf-8')]
    files = [(p, int(s), int(i)) for p, s, k, i in tree if k == 'f']
    blkmap = {}
    for p, s, ino in files:
        try:
            n, exts = e.blocks(ino)
        except Exception:
            continue
        for eb, ln, start in exts:
            for b in range(start, start + ln):
                blkmap[b] = p
    B = e.blk
    hits = collections.defaultdict(lambda: collections.Counter())
    f = open(img, 'rb')
    off = 0
    while True:
        chunk = f.read(1 << 24)
        if not chunk:
            break
        base_blk = off // B
        for name, pat in [(p.decode('ascii', 'replace'), p) for p in pats] + list(mods.items()):
            st = 0
            while True:
                i = chunk.find(pat, st)
                if i < 0:
                    break
                b = base_blk + (i // B)
                path = blkmap.get(b, '?')
                hits[path][name] += 1
                st = i + 1
        off += len(chunk)
    f.close()
    print('====== %s 命中' % tag)
    for path, cnt in sorted(hits.items(), key=lambda kv: -sum(kv[1].values()))[:40]:
        print('  %-72s %s' % (path, dict(cnt)))
