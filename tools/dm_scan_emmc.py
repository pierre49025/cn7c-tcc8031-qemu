import sys
p = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
pats = [b'com/humaxdigital/carplay/activity/CarPlayActivity',
        b'com/humaxdigital/carplay/service/CarPlayService',
        b'ProjectedEnabledActivity',
        b'com/humaxdigital/androidauto']
f = open(p, 'rb')
off = 0
found = {k: [] for k in pats}
CH = 1 << 24
while True:
    b = f.read(CH)
    if not b:
        break
    for pat in pats:
        st = 0
        while True:
            i = b.find(pat, st)
            if i < 0:
                break
            if len(found[pat]) < 10:
                found[pat].append(off + i)
            st = i + 1
    off += len(b)
print('scanned', off)
for k in pats:
    print('%-52s %d hits %s' % (k.decode(), len(found[k]), [hex(x) for x in found[k][:6]]))
