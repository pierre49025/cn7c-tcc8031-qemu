import re, struct
p = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\initblob_00_ELF.bin'
b = open(p, 'rb').read()
print('size', len(b))
# ELF 头
(ei_magic, ei_class, ei_data) = b[:4], b[4], b[5]
(e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize,
 e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx) = struct.unpack('<HHIIIIIHHHHHH', b[16:52])
print('type=%d machine=%d entry=0x%x phoff=0x%x phnum=%d shoff=0x%x shnum=%d shstrndx=%d'
      % (e_type, e_machine, e_entry, e_phoff, e_phnum, e_shoff, e_shnum, e_shstrndx))
for k in range(e_phnum):
    o = e_phoff + k * e_phentsize
    (ptype, poff, pvaddr, ppaddr, pfilesz, pmemsz, pflags, palign) = struct.unpack('<8I', b[o:o + 32])
    if ptype != 1:
        print('  PH%d type=%d filesz=0x%x memsz=0x%x flags=%d off=0x%x vaddr=0x%x' % (k, ptype, pfilesz, pmemsz, pflags, poff, pvaddr))
# 节名
print('--- sections')
if e_shnum:
    shstr = struct.unpack('<10I', b[e_shoff + e_shstrndx * 40:e_shoff + e_shstrndx * 40 + 40])
    stoff, stsize = shstr[4], shstr[5]
    tab = b[stoff:stoff + stsize]
    for k in range(e_shnum):
        s = struct.unpack('<10I', b[e_shoff + k * 40:e_shoff + k * 40 + 40])
        nm = tab[s[0]:tab.find(b'\0', s[0])].decode('utf-8', 'replace')
        print('  %-20s type=%2d addr=0x%-8x off=0x%-8x size=0x%x' % (nm, s[1], s[3], s[4], s[5]))
# 字符串
print('--- strings (len>=5)')
seen = set()
for m in re.finditer(rb'[ -~]{5,}', b):
    s = m.group().decode('ascii')
    if s in seen:
        continue
    seen.add(s)
    print('  0x%06x %s' % (m.start(), s))
