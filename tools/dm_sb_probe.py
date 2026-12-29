import sys, struct
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
BASE = 1048576
with open(IMG, 'rb') as f:
    f.seek(BASE + 1024)
    sb = f.read(1024)
incompat, ro_compat, compat = struct.unpack_from('<III', sb, 0x60)
print('compat=0x%08x incompat=0x%08x ro_compat=0x%08x' % (compat, incompat, ro_compat))
print('  metadata_csum(0x400)=', bool(incompat & 0x400), ' extents(0x40)=', bool(incompat & 0x40), ' 64bit(0x80)=', bool(incompat & 0x80))
inode_size, = struct.unpack_from('<H', sb, 0x58)
inodes_count, = struct.unpack_from('<I', sb, 0x00)
first_data_block, = struct.unpack_from('<I', sb, 0x14)
blocks_per_group, = struct.unpack_from('<I', sb, 0x20)
inodes_per_group, = struct.unpack_from('<I', sb, 0x28)
print('block_size=%d inode_size=%d inodes=%d ipg=%d bpg=%d first_data_block=%d' % (
    1024 << struct.unpack_from('<I', sb, 0x18)[0], inode_size, inodes_count, inodes_per_group, blocks_per_group, first_data_block))
# 组描述符表位置：块 1（块大小 4096 时）
bgdt_blk = first_data_block + 1
f_ok = None
with open(IMG, 'rb') as f:
    f.seek(BASE + bgdt_blk * 4096)
    gd = f.read(64)
print('组描述符 inode_table=', struct.unpack_from('<I', gd, 8)[0])

e = Ext4(IMG, BASE)
d = e.read_file(e.lookup('/init.rc'))
print('文件尾 120 字节:', repr(d[-120:]))
print('ext4read 报告的 extents:', e.blocks(16))
