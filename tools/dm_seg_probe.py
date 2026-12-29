import math, collections
b = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg = b[0x170000:0x1ab4000]
print('segment len %d (0x%x)' % (len(seg), len(seg)))

def ent(x):
    c = collections.Counter(x)
    n = len(x)
    return -sum((v / n) * math.log2(v / n) for v in c.values())

print('--- 前 64KB 每 1KB 熵')
for o in range(0, 0x10000, 1024):
    print('  0x170%03x H=%.2f  %s' % (o // 0x1000 if False else o, ent(seg[o:o + 1024]), seg[o:o + 8].hex(' ')))
SBOX = bytes.fromhex('637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
                     'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
                     '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
                     'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
                     'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
                     'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
                     'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
                     'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16')
idx = seg.find(SBOX)
print('AES S-box 命中:', [hex(i) for i in range(len(seg)) if False])
pos = []
st = 0
while True:
    i = seg.find(SBOX, st)
    if i < 0:
        break
    pos.append(i)
    st = i + 1
print('S-box 位置:', [hex(p) for p in pos[:10]], 'count', len(pos))
T0 = bytes.fromhex('a56363c6')
st = 0
pos2 = []
while True:
    i = seg.find(T0, st)
    if i < 0 or len(pos2) > 8:
        break
    pos2.append(i)
    st = i + 1
print('T-table 首项 a56363c6 位置:', [hex(p) for p in pos2])
