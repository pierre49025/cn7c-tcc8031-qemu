import sys, hashlib
from Crypto.Cipher import AES
d = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seed = bytes.fromhex('557eac772b4c70ba6f8a2c9b21422d6d')
region = b'CHN\n'
off = 0x15d000
ct = d[off:off + 8192]

keys = {
    'seed': seed,
    'sha16(seed)': hashlib.sha256(seed).digest()[:16],
    'md5(seed)': hashlib.md5(seed).digest(),
    'seed+region': (seed + region * 8)[:16],
    'sha256(seed+region)': hashlib.sha256(seed + region).digest()[:16],
    'sha16(seed+region)': hashlib.sha256(seed + b'CHN').digest()[:16],
    'seed^0xff': bytes(x ^ 0xff for x in seed),
}
ivs = {'zero': b'\0' * 16, 'seed': seed, 'seedpad': (seed + region * 8)[:16]}

def head_ok(out):
    h = out[:16]
    return (h.startswith(b'dex\n') or h.startswith(b'PK\x03\x04') or h.startswith(b'\x28\xb5\x2f\xfd')
            or h.startswith(b'\xfd7zXZ') or h.startswith(b'\x1f\x8b') or h.startswith(b'ANDROID')
            or b'dex\n035' in out[:4096] or b'PK\x03\x04' in out[:4096])

hits = 0
for kn, k in keys.items():
    for mode in ('ECB', 'CBC', 'CTR'):
        for ivn, iv in ([('none', b'\0' * 16)] if mode == 'ECB' else list(ivs.items())):
            try:
                if mode == 'ECB':
                    out = AES.new(k, AES.MODE_ECB).decrypt(ct)
                elif mode == 'CBC':
                    out = AES.new(k, AES.MODE_CBC, iv).decrypt(ct)
                else:
                    out = AES.new(k, AES.MODE_CTR, nonce=b'', initial_value=int.from_bytes(iv, 'big')).decrypt(ct)
            except Exception as ex:
                print('err', kn, mode, ivn, ex)
                continue
            if head_ok(out):
                hits += 1
                print('HIT', kn, mode, ivn, out[:24])
# 弱情况：异或
x = bytes(a ^ b for a, b in zip(ct[:64], seed * 4))
print('xor(seed) head:', x[:16])

# 反向：载荷是否可能是 zstd/xz 加壳后的首部？看 offset 0x15c861 那个 xz 魔数
print('xz magic ctx:', d[0x15c840:0x15c880].hex(' '))
print('hits', hits)
