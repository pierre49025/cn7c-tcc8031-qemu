"""run_stable.py + one extra post-cmd that dumps the charger driver's own dmesg
lines while they are still in the kernel ring buffer (before later boot spam
evicts them).

Post-cmd output is printed by run_vm.py into its stdout, i.e. run_vm_chg.txt.
"""
import os
import runpy
import sys

sys.argv = [
    "run_vm.py",
    "--mem", os.environ.get("DIAG_MEM", "3584"),
    "--smp", "2",
    "--post-cmd", "settings put system screen_off_timeout 2147483647",
    "--post-cmd", "settings put global stay_on_while_plugged_in 7",
    "--post-cmd", "dmesg | grep tps254900 | tail -25",
    "--post-cmd", "dmesg | grep -c Fault",
]

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "run_vm.py"), run_name="__main__")
