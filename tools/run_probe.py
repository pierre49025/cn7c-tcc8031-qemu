#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start the guest and take memory / kill forensics at t=500 s.

The panel blackout happens ~618 s after the first published frame and
screen_off_timeout is already 2147483647, so the remaining suspects are memory
pressure (lmkd killing the launcher, which leaves a black screen) and the console
shell dying.  --death-check queues meminfo plus the am_kill event log before the
freeze, while the shell still answers.
"""

import os
import runpy
import sys

sys.argv = [
    "run_vm.py",
    "--mem", os.environ.get("DIAG_MEM", "3584"),
    "--smp", "2",
    "--death-check", "500",
    "--post-cmd", "settings put system screen_off_timeout 2147483647",
]

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "run_vm.py"), run_name="__main__")
