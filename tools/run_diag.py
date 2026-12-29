#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start the guest with the deterministic Mapauto tile takeover recipe.

Why this exists: the launcher's MapAutoView only calls bindService() after it
receives the Mapauto "navi gps changed" broadcast, and it only hands us the
Surface if mIsStartedNavi / mIsCreated / mIsBindService are all true at the
moment of a SERVICE_CONNECTED or WIDGET_READY event. Toggling
NAVI_IS_READY_TO_START 0->1 fires the ContentObserver that re-issues
WIDGET_READY, which replays onSurfaceCreated to an already-bound service.

Arguments containing spaces get split by Start-Process -ArgumentList on Windows,
so the recipe is baked here instead of passed on the command line.
"""

import os
import runpy
import sys

sys.argv = [
    "run_vm.py",
    "--mem", os.environ.get("DIAG_MEM", "3584"),
    "--smp", "2",
    "--post-cmd", "settings put system android.extension.car.NAVI_IS_READY_TO_START 0",
    "--post-cmd", "sleep 3",
    "--post-cmd", "am broadcast -a com.hkmc.telematics.gis.action.NAVI_GPS_CHANGED",
    "--post-cmd", "sleep 10",
    "--post-cmd", "settings put system android.extension.car.NAVI_IS_READY_TO_START 1",
    "--post-cmd", "sleep 6",
    "--post-cmd", "logcat -d -s MapShim | tail -14",
    "--post-cmd", "ps -A | grep mapauto",
]

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "run_vm.py"), run_name="__main__")
