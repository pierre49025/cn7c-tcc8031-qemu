import zipfile, sys

src = open(r'D:\study\2026-12-25-14-53-34\qemu_work\axml_parse.py', encoding='utf-8').read()
ns = {}
exec(src.split("for n in [")[0], ns)
parse_axml = ns['parse_axml']

for apk in sys.argv[1:]:
    z = zipfile.ZipFile(apk)
    print('=' * 20, apk)
    tree = parse_axml(z.read('AndroidManifest.xml'))
    for tag, attrs in tree:
        d = {k: v for k, t, v in attrs}
        t = tag.strip()
        keep = {k: v for k, v in d.items() if k in (
            'package', 'versionName', 'versionCode', 'minSdkVersion', 'targetSdkVersion',
            'sharedUserId', 'sharedUserLabel', 'name', 'exported', 'enabled', 'permission',
            'process', 'authorities', 'type', 'resource', 'scheme', 'host', 'targetActivity',
            'protectionLevel', 'pkgFlags')}
        if t in ('manifest', 'uses-sdk', 'application', 'activity', 'activity-alias', 'service',
                 'receiver', 'provider', 'uses-library', 'uses-permission', 'meta-data',
                 'intent-filter', 'action', 'category', 'data'):
            print('  %-16s %s' % (t, keep))
    print('  --- dex/libtells:')
    for i in z.infolist():
        if i.filename.startswith(('lib/', 'assets/')) or i.filename.endswith('.dex'):
            print('     %9d %s' % (i.file_size, i.filename))
