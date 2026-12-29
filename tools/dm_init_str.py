import re

init = open(r'D:\study\2026-12-25-14-53-34\qemu_work\dm\init_stage3.bin', 'rb').read()
seg1 = init[0:0x1570f0]      # 明文第一段（Android init 本体）
payload = init[0x170000:]

KW = [b'carplay', b'Carplay', b'CarPlay', b'license', b'License', b'LICENSE',
      b'cryseed', b'.custom', b'projected', b'Projected', b'androidauto',
      b'AndroidAuto', b'device-id', b'activate', b'Activate', b'hmx', b'Hmx',
      b'humax', b'HUMAX', b'drivemods', b'DRIVEMODS']
for k in KW:
    hits = [m.start() for m in re.finditer(re.escape(k), init)]
    where = []
    for h in hits[:6]:
        where.append(('seg1+0x%x' % h) if h < len(seg1) else ('payload+0x%x' % (h - 0x170000)))
    print('%-14r 命中=%d 位置=%s' % (k, len(hits), where))
