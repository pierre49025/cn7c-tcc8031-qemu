import struct
for tag, p in (('stage1', r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage1.bin'),
               ('stage3', r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin')):
    b = open(p, 'rb').read()
    f = struct.unpack('<HHIIIIIHHHHHH', b[16:52])
    e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags, e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = f
    print('== %s size=%d entry=0x%x phoff=0x%x phnum=%d shoff=0x%x shnum=%d' % (tag, len(b), e_entry, e_phoff, e_phnum, e_shoff, e_shnum))
    for k in range(e_phnum):
        o = e_phoff + k * e_phentsize
        t, off, vaddr, paddr, filesz, memsz, flags, align = struct.unpack('<8I', b[o:o + 32])
        nm = {1: 'LOAD', 2: 'DYNAMIC', 3: 'INTERP', 4: 'NOTE', 5: 'SHLIB', 6: 'PHDR', 7: 'TLS',
              0x6474e550: 'GNU_EH_FRAME', 0x6474e551: 'GNU_STACK', 0x6474e552: 'GNU_RELRO',
              0x6ffffffa: 'GNU_RELRO?', 0x65a3dbe6: '?', 0x6474e553: 'GNU_PROPERTY'}.get(t, str(t))
        print('  PH%d %-15s off=0x%-8x vaddr=0x%-8x filesz=0x%-8x memsz=0x%-8x flags=%d align=0x%x' % (k, nm, off, vaddr, filesz, memsz, flags, align))
    print('  入口处 16 字节:', b[e_entry - 0x8000:e_entry - 0x8000 + 16].hex(' ') if e_entry > 0x8000 else 'n/a')
