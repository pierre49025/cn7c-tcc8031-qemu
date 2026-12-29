"""给 system 镜像注入一条 init.rc 探针，把客机内部状态写到 kernel log（串口）。

用途：模拟器的显示通路当前是黑的（连原样全功能包也黑），没法靠截图验收
"四个包是否被 PackageManager 装上"，所以改成让客机自己在 sys.boot_completed
之后把 `pm list packages` 的结果用 <0> 级别写进 /dev/kmsg —— 那会直接出现在
串口日志里，无需 adb、无需截图。

usage: python dm_probe.py [src_system.img] [out_system.img]
"""
import os
import shutil
import sys
import time

W = r"D:\study\2026-12-25-14-53-34\qemu_work"
sys.path.insert(0, W)
from ext4write import Ext4RW  # noqa: E402

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(W, "newpkg", "system_mix.img")
DST = sys.argv[2] if len(sys.argv) > 2 else os.path.join(W, "newpkg", "system_probe.img")

RC = """# injected by dm_probe.py -- research only, remove for production build
on init
    write /dev/kmsg "<0>PROBE_INIT_RC_PARSED"

on late-init
    write /dev/kmsg "<0>PROBE_LATE_INIT"

on boot
    write /dev/kmsg "<0>PROBE_ON_BOOT"
    start console
    exec - root root -- /system/bin/sh -c "echo PROBE_EXEC_OK > /dev/kmsg"

on property:init.svc.logd=running
    write /dev/kmsg "<0>PROBE_LOGD_RUNNING"
    start console
    exec - root root -- /system/bin/sh -c "sh /system/etc/probe.sh > /dev/null 2>&1 &"

on property:sys.boot_completed=1
    write /dev/kmsg "<0>PROBE_BOOT_COMPLETED"
"""

SH = """#!/system/bin/sh
echo "<0>PROBE_SH_START pid=$$" > /dev/kmsg
i=0
while [ $i -lt 60 ]; do
  b=`getprop sys.boot_completed`
  z=`getprop init.svc.zygote`
  echo "<0>PROBE_TICK $i boot_completed=[$b] zygote=[$z]" > /dev/kmsg
  [ "$b" = "1" ] && break
  i=$((i+1))
  sleep 5
done
echo "<0>PROBE_PKGS_BEGIN" > /dev/kmsg
pm list packages -f 2>&1 | grep -iE "carplay|carlife|androidauto|projected|lxm|humax" > /dev/kmsg 2>&1
echo "<0>PROBE_PKGS_END" > /dev/kmsg
echo "<0>PROBE_PM_PATH_BEGIN" > /dev/kmsg
pm path com.humaxdigital.carlife 2>&1 > /dev/kmsg
cmd package list packages 2>&1 | wc -l > /dev/kmsg
echo "<0>PROBE_LAUNCHER_BEGIN" > /dev/kmsg
dumpsys window windows 2>&1 | grep -E "mCurrentFocus|mFocusedApp|Window #" | head -8 > /dev/kmsg 2>&1
echo "<0>PROBE_SF_BEGIN" > /dev/kmsg
dumpsys SurfaceFlinger --list 2>&1 | head -12 > /dev/kmsg 2>&1
echo "<0>PROBE_DONE" > /dev/kmsg
"""


def main():
    t0 = time.time()
    print("copy %s -> %s" % (SRC, DST))
    shutil.copyfile(SRC, DST)
    fs = Ext4RW(DST)
    dino = fs.lookup("/system/etc/init")
    if dino is None:
        sys.exit("no /system/etc/init in image")
    fs.write_file(dino, "zz_probe.rc", RC.encode())
    print("wrote /system/etc/init/zz_probe.rc %d B" % len(RC))
    eino = fs.lookup("/system/etc")
    fs.write_file(eino, "probe.sh", SH.encode(), mode=0o100755)
    print("wrote /system/etc/probe.sh %d B (0755)" % len(SH))
    print("counts", fs.fix_counts())
    fs.close()

    # 逐字节回读确认
    from ext4read import Ext4
    r = Ext4(DST, 0)
    for p, want in (("/system/etc/init/zz_probe.rc", RC.encode()),
                    ("/system/etc/probe.sh", SH.encode())):
        got = r.read_file(r.lookup(p))
        print("verify %-32s %s (%d B)" % (p, "OK" if got == want else "MISMATCH", len(got)))
    print("done in %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
