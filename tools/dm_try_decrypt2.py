import hashlib
from Crypto.Cipher import AES
from Crypto.Util import Counter
d = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seed = bytes.fromhex('557eac772b4c70ba6f8a2c9b21422d6d')
region = b'CHN\n'
base = 0x170000
ct = d[base:base + 16384]

keys = {
    'seed': seed,
    'sha16(seed)': hashlib.sha256(seed).digest()[:16],
    'md5(seed)': hashlib.md5(seed).digest(),
    'seed^region': bytes(a ^ b for a, b in zip(seed, region * 4)),
    'seed+CHN': hashlib.sha256(seed + b'CHN').digest()[:16],
    'seed+CHN\\n': hashlib.sha256(seed + region).digest()[:16],
    'zero': b'\0' * 16,
    'aes256 seed32': None,
}
ivs = {'zero': b'\0' * 16, 'seed': seed, 'first16': ct[:16], 'region': (region * 4)}

def score(out):
    h = out[:16]
    tags = []
    if h[:4] == b'\x7fELF': tags.append('ELF')
    if h[:3] == b'dex': tags.append('DEX')
    if h[:4] == b'PK\x03\x04': tags.append('ZIP')
    if h[:4] == b'\x28\xb5\x2f\xfd': tags.append('ZSTD')
    if h[:6] == b'\xfd7zXZ\x00': tags.append('XZ')
    if h[:2] == b'\x1f\x8b': tags.append('GZ')
    if h[:8] == b'ANDROID!': tags.append('BOOT')
    if h[:4] == b'\x3a\xff\x26\xed': tags.append('SPARSE')
    if h[:4] == b'\xed\x26\xff\x3a': tags.append('SPARSE-BE')
    txt = sum(1 for x in out[:4096] if 32 <= x < 127) / 4096
    return tags, txt

hits = []
for kn, k in keys.items():
    if k is None:
        continue
    for mode in ('ECB', 'CBC', 'CTR'):
        for ivn, iv in ([('none', b'\0' * 16)] if mode == 'ECB' else list(ivs.items())):
            if mode == 'ECB':
                out = AES.new(k, AES.MODE_ECB).decrypt(ct)
            elif mode == 'CBC':
                out = AES.new(k, AES.MODE_CBC, iv).decrypt(ct)
            else:
                out = AES.new(k, AES.MODE_CTR, nonce=b'', initial_value=int.from_bytes(iv, 'big')).decrypt(ct)
            tags, txt = score(out)
            if tags:
                print('HIT', kn, mode, ivn, tags, out[:24])
                hits.append((kn, mode, ivn, out))
            elif txt > 0.85:
                print('maybe-text', kn, mode, ivn, round(txt, 2), out[:48])
# AES-256 尝试
for kn, k32 in {'seed*2': seed * 2, 'sha32(seed)': hashlib.sha256(seed).digest(),
                'sha32(seed+region)': hashlib.sha256(seed + region).digest()}.items():
    for mode in ('ECB', 'CBC'):
        for ivn, iv in ([('none', b'\0' * 16)] if mode == 'ECB' else list(ivs.items())):
            out = AES.new(k32, AES.MODE_ECB).decrypt(ct) if mode == 'ECB' else AES.new(k32, AES.MODE_CBC, iv).decrypt(ct)
            tags, txt = score(out)
            if tags:
                print('HIT256', kn, mode, ivn, tags, out[:24])
            elif txt > 0.85:
                print('maybe-text256', kn, mode, ivn, round(txt, 2), out[:48])
print('扫描完成, hits', len(hits))
