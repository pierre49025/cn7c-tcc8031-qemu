import struct, re, sys, math, collections

p = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_custom'
data = open(p, 'rb').read()
print('file size', len(data))

# ELF32 header
(e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize,
 e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from('<HHIIIIIHHHHHH', data, 16)
print('phnum', e_phnum, '@', hex(e_phoff), 'shnum', e_shnum, '@', hex(e_shoff), 'shstrndx', e_shstrndx)

segs = []
max_end = 0
for i in range(e_phnum):
    o = e_phoff + i * e_phentsize
    p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from('<IIIIIIII', data, o)
    segs.append((p_type, p_offset, p_filesz))
    print('PH%d type=%d off=0x%x filesz=0x%x memsz=0x%x flags=%d' % (i, p_type, p_offset, p_filesz, p_memsz, p_flags))
    if p_type == 1:
        max_end = max(max_end, p_offset + p_filesz)
print('max loadable end', hex(max_end), 'file size', hex(len(data)), 'tail bytes', len(data) - max_end)

# section names
shstr_off = None
secs = []
for i in range(e_shnum):
    o = e_shoff + i * e_shentsize
    name, typ, flags, addr, off, size, link, info, align, entsize = struct.unpack_from('<IIIIIIIIII', data, o)
    secs.append([name, typ, flags, addr, off, size])
if secs and e_shstrndx < len(secs):
    strtab_off = secs[e_shstrndx][4]
    for s in secs:
        end = data.find(b'\0', strtab_off + s[0])
        s.append(data[strtab_off + s[0]:end].decode('utf-8', 'replace'))
big = sorted(secs, key=lambda s: -s[5])[:10]
for s in big:
    print('SEC %-20s type=%d off=0x%-8x size=0x%-8x' % (s[10] if len(s) > 10 else '?', s[1], s[4], s[5]))

# strings around crypto hints
strs = re.findall(rb'[ -~]{5,}', data)
kw = [b'cryseed', b'.cry', b'carplay', b'CarPlay', b'androidauto', b'AndroidAuto', b'payload', b'decrypt', b'AES', b'openssl', b'dex', b'/system/app', b'ProjectedDB', b'init.cry', b'.bin']
seen = set()
for s in strs:
    for k in kw:
        if k in s and s not in seen:
            seen.add(s)
            print('STR', s[:160])
            break
print('total strings', len(strs))
