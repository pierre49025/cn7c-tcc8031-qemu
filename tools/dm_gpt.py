import struct

p = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
f = open(p, 'rb')
f.seek(512)
hdr = f.read(92)
sig, rev, hsize, crc, _, cur, bak, first, last, guid = struct.unpack('<8sIIIIQQQQ16s', hdr)
print('sig', sig, 'entries lba', cur, 'count', 'hsize', hsize)
f.seek(cur * 512)
ents = f.read(128 * 32)
for i in range(32):
    e = ents[i*128:(i+1)*128]
    if len(e) < 128:
        break
    tguid = e[:16]
    if tguid == b'\0' * 16:
        continue
    first_lba, last_lba, attrs = struct.unpack_from('<QQQ', e, 32)
    name = e[56:128].decode('utf-16-le').rstrip('\0')
    print('%-24s first=%-10d last=%-10d size=%d MB' % (name, first_lba, last_lba, (last_lba-first_lba+1)*512//(1024*1024)))
