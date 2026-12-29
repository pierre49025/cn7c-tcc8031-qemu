"""起机 + 自动截图 + 检查投射包是否被 PackageManager 收编。

Start-Process 会把带空格的参数拆散，所以把 argv 固定在这里。
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHOT = os.path.join(HERE, "newpkg", "mix_launcher.png")

sys.argv = [
    "run_vm.py", "--mem", "3584", "--smp", "2",
    "--post-cmd", "settings put system screen_off_timeout 2147483647",
    "--post-cmd", "pm list packages | grep -iE 'carplay|androidauto|projected'",
    "--post-cmd", "logcat -d | grep -i carplay | tail -15",
    "--post-cmd", "logcat -d -b crash | tail -10",
    "--shot-at", "560",
    "--screenshot", SHOT,
    "--exit-after-shot",
]

runpy.run_path(os.path.join(HERE, "run_vm.py"), run_name="__main__")

