import struct
b = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
(e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize,
 e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx) = struct.unpack('<HHIIIIIHHHHHH', b[16:52])
print('shoff=0x%x shnum=%d shentsize=%d shstrndx=%d filesize=0x%x' % (e_shoff, e_shnum, e_shentsize, e_shstrndx, len(b)))
secs = []
for k in range(e_shnum):
    o = e_shoff + k * e_shentsize
    s = struct.unpack('<10I', b[o:o + 40])
    secs.append(s)
shstr = b[secs[e_shstrndx][4]:secs[e_shstrndx][4] + secs[e_shstrndx][5]]
print('--- sections')
for k, s in enumerate(secs):
    nm = shstr[s[0]:shstr.find(b'\0', s[0])].decode('utf-8', 'replace')
    print('%2d %-24s type=%2d flags=0x%-3x addr=0x%-8x off=0x%-8x size=0x%x' % (k, nm, s[1], s[2], s[3], s[4], s[5]))
# 符号
for k, s in enumerate(secs):
    if s[1] == 2:
        strt = secs[s[6]][4] if s[6] < len(secs) else 0
        strs = b[strt:strt + secs[s[6]][5]] if s[6] < len(secs) else b''
        n = s[5] // 16
        print('--- symtab (%d 项) 关键字过滤' % n)
        for j in range(n):
            o = s[4] + j * 16
            nmo, val, sz, info, oth, shn = struct.unpack('<IIIBBH', b[o:o + 16])
            nm = strs[nmo:strs.find(b'\0', nmo)].decode('utf-8', 'replace') if nmo < len(strs) else ''
            low = nm.lower()
            if any(x in low for x in ('cry', 'decrypt', 'payload', 'seed', 'dex', 'apk', 'blob', 'extract', 'unpack', 'aes')):
                print('  %-60s val=0x%x size=%d' % (nm, val, sz))
