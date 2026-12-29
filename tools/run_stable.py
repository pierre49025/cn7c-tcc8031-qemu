#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start the guest and force the panel to stay awake.

The black screen after ~10 minutes is Android's default screen timeout, not a
guest crash: publishing stops after ~6187 frames, and publishing runs on a 100 ms
timer, so 6187 frames is almost exactly ten minutes.  `svc power stayon true`
only holds while a charger is reported, and the emulated tps254900 charger always
reports unplugged, so screen_off_timeout is set directly instead.

Arguments with spaces get split by Start-Process -ArgumentList on Windows, so the
recipe is baked here.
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
    "--post-cmd", "settings get system screen_off_timeout",
]

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "run_vm.py"), run_name="__main__")
