import numpy as np
BIN = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin'
ST1 = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage1.bin'
b = open(BIN, 'rb').read()
s = open(ST1, 'rb').read()
seg = np.frombuffer(b[0x170000:0x1ab4000], dtype=np.uint8)
seed = bytes.fromhex('557eac772b4c70ba6f8a2c9b21422d6d')

def find(hay, needle=b'dex\n035'):
    n = len(needle)
    if len(hay) < n:
        return []
    win = np.lib.stride_tricks.sliding_window_view(hay, n)
    hit = np.all(win == np.frombuffer(needle, dtype=np.uint8), axis=1)
    return np.flatnonzero(hit)[:3].tolist()

targets = [b'dex\n035', b'PK\x03\x04', b'\x7fELF']
print('--- 单字节 XOR 扫描')
found = False
for k in range(256):
    x = seg ^ np.uint8(k)
    for t in targets:
        h = find(x, t)
        if h:
            print('  XOR %02x -> %r at %s' % (k, t, [hex(i) for i in h]))
            found = True
print('  结果:', found)
print('--- .cryseed 16B 循环 XOR 扫描')
ks = np.frombuffer((seed * (len(seg) // 16 + 1))[:len(seg)], dtype=np.uint8)
x = seg ^ ks
for t in targets:
    h = find(x, t)
    if h:
        print('  seedXOR -> %r at %s' % (t, [hex(i) for i in h]))
print('--- 与 stock init 代码段异或后的密钥流周期性检测')
n = min(len(seg), 0x1568c0)
plain = np.frombuffer(s[:n], dtype=np.uint8)
lin = np.frombuffer(b[0x170000:0x170000 + n], dtype=np.uint8)
ks2 = lin ^ plain
print('  keystream head:', ks2[:32].tobytes().hex(' '))
blocks = [ks2[i:i + 16].tobytes() for i in range(0, 4096, 16)]
uniq = len(set(blocks))
print('  前 256 个 16B 块中不同值数量:', uniq)
