import sys, zipfile, io, struct
sys.path.insert(0, r'D:\study\2026-12-25-14-53-34\qemu_work')
from ext4read import Ext4
out = r'D:\study\2026-12-25-14-53-34\qemu_work\dm'
for img, tag in ((r'%s\system_custom.img' % out, 'c3'), (r'%s\system_stage1.img' % out, 's1')):
    e = Ext4(img, 0)
    data = e.read_file(e.lookup('/system/app/webview/webview.apk'))
    p = r'%s\webview_%s.apk' % (out, tag)
    open(p, 'wb').write(data)
    print('==', tag, 'webview.apk', len(data))
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except Exception as ex:
        print('  zip 解析失败', ex)
        continue
    infos = z.infolist()
    print('  条目数', len(infos))
    for i in sorted(infos, key=lambda i: -i.file_size)[:20]:
        print('   %-60s comp=%9d raw=%9d' % (i.filename, i.compress_size, i.file_size))
    print('  末尾 22 字节 EOCD 之后的尾随数据:')
    eocd = data.rfind(b'PK\x05\x06')
    print('   EOCD at', hex(eocd), 'file size', hex(len(data)), 'trailing', len(data) - (eocd + 22) if eocd > 0 else 'n/a')
