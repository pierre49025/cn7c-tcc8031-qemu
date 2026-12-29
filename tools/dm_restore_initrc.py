import sys
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4

IMG = r'D:\study\2026-12-25-14-53-34\qemu_work\system_emmc.img'
BASE = 1048576
PRISTINE = r'D:\study\2026-12-25-14-53-34\qemu_work\dm\system_custom.img'

p = Ext4(PRISTINE, 0)
good = p.read_file(p.lookup('/init.rc'))
print('pristine /init.rc', len(good), 'hash', hash(good))

e = Ext4(IMG, BASE)
ino = e.lookup('/init.rc')
n, exts = e.blocks(ino)
print('emmc /init.rc extents', exts, 'size', n['size'])
# 恢复：按 extent 顺序整体回写原始内容（补齐到 extent 容量）
buf = bytearray(good)
cap = sum(ln for eb, ln, st in exts) * e.blk
buf += b'\x00' * (cap - len(buf))
with open(IMG, 'r+b') as f:
    for eb, ln, st in exts:
        pass
    # 单 extent 情况：直接从 st 起写
    if len(exts) == 1:
        eb, ln, st = exts[0]
        f.seek(BASE + st * e.blk)
        f.write(bytes(buf))
        print('已回写 1 个 extent: %d 块 @ %d' % (ln, st))
    else:
        # 逐 extent 按逻辑块切片
        for eb, ln, st in exts:
            f.seek(BASE + st * e.blk)
            f.write(bytes(buf[eb * e.blk:(eb + ln) * e.blk]))
        print('已按 %d 个 extent 回写' % len(exts))

e2 = Ext4(IMG, BASE)
d = e2.read_file(e2.lookup('/init.rc'))
print('回写后一致:', d == good)
# 精确定位 console 服务的 user 行
pos = d.find(b'user shell')
print('console 行 "user shell" 逻辑偏移 0x%x' % pos)
# 映射到物理
blkidx, rel = divmod(pos, e.blk)
for eb, ln, st in exts:
    if eb <= blkidx < eb + ln:
        foff = BASE + (st + blkidx - eb) * e.blk + rel
        print(' -> 物理 fileoff 0x%x' % foff)
        with open(IMG, 'r+b') as f:
            f.seek(foff)
            f.write(b'user root ')
        break
e3 = Ext4(IMG, BASE)
d3 = e3.read_file(e3.lookup('/init.rc'))
ok = d3 == good[:pos] + b'user root ' + good[pos + 10:]
print('补丁精确生效:', ok)
t = d3.decode('utf-8', 'replace').split('\n')
for k in range(745, 760):
    print('%4d|%s' % (k, t[k]))
