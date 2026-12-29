#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令启动整台"车机虚拟机"。

做的事：
  1) 拉起 QEMU（tcc8031 机器模型，帧写进命名共享内存，串口开在本地 TCP）；
  2) 开一个窗口，实时显示 VIOC/fb0 扫描出来的画面；
  3) 等客机 sys.boot_completed=1 后自动跑 M41 配方：
     清 wrap → am force-stop launcher → am start HomeActivity
     → am force-stop carmainservice（去掉权限对话框）→ 再 am start，
     桌面直接出现在窗口里；
  4) 鼠标左键点击 = 客机 `input tap`（经串口 root shell）；点完如果画面
     被点空（M40 那种"整条窗口栈被带走"），自动重起一次桌面。

用法：
  python run_vm.py                     # 2 GB，自动拉起桌面
  python run_vm.py --mem 3584          # 3.5 GB（自动配 main_3584.dtb，32 位 dtb 的上限）
  python run_vm.py --mem 3072 --dtb ..\.workbuddy\main_3g.dtb
  python run_vm.py --fullscreen        # 全屏（F11 切换）
  python run_vm.py --no-bringup        # 只看启动过程，不自动 am start
  python run_vm.py --shot-first 600    # 第一帧后 600 s 存一张图后退出

快捷键：F11 全屏 / S 存图 / Esc 退出（退出时同时关掉 QEMU）。
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tcc8031_host as host  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser(description="一键启动 TCC8031 车机虚拟机")
    ap.add_argument("--mem", type=int, default=2048, help="客机内存 MB")
    ap.add_argument("--dtb", default="", help="dtb 路径（默认 .workbuddy/main.dtb）")
    ap.add_argument("--fullscreen", action="store_true", help="全屏窗口")
    ap.add_argument("--no-bringup", action="store_true", help="不自动拉起桌面")
    ap.add_argument("--max-fps", type=float, default=60.0)
    ap.add_argument("--shot-first", type=float, default=0.0,
                    help="首帧后 N 秒存一张窗口截图并退出（0 = 一直跑）")
    ap.add_argument("--shot-path", default=os.path.join(HERE, "run_vm_shot.png"))
    ap.add_argument("--post-cmd", action="append", default=[], metavar="CMD",
                    help="桌面起来后额外跑一条客机 shell 命令（可重复）")
    ap.add_argument("--mem-check", action="store_true",
                    help="桌面起来后读 /proc/meminfo（MemTotal/MemAvailable）")
    ap.add_argument("--diag", action="store_true",
                    help="桌面起来后读电源/焦点状态（查黑屏是不是睡屏）")
    ap.add_argument("--proc-check", action="store_true",
                    help="读 launcher 进程/软件UI属性/crash 日志")
    ap.add_argument("--death-check", type=float, default=0.0, metavar="SEC",
                    help="到 SEC 秒时查“桌面为什么没了”：进程/LMK 记录/内存")
    ap.add_argument("--late-cmd", action="append", default=[], metavar="CMD",
                    help="配合 --late-at 的自定义晚查命令")
    ap.add_argument("--auto-tap", default="", metavar="X,Y",
                    help="桌面就绪后自动点一下这个帧坐标（测 input tap 通路）")
    ap.add_argument("--tap-at", type=float, default=0.0, metavar="SEC",
                    help="把 --auto-tap 推迟到 SEC 秒（默认 0 = 首帧后 1 s）")
    ap.add_argument("--smp", type=int, default=1,
                    help="客机 CPU 核数（默认 1；dtb 里有 4 个 cpu 节点）")
    ap.add_argument("--bt-enable", action="store_true",
                    help="起桌面前先 svc bluetooth enable（治 launcher 的蓝牙 NPE）")
    args = ap.parse_args()

    argv = ["tcc8031_host.py", "--launch", "--shm", "tcc8031run",
            "--mem", str(args.mem),
            "--smp", str(args.smp),
            "--max-fps", str(args.max_fps),
            "--serial-log", os.path.join(HERE, "run_vm_serial.txt"),
            "--launch-log", os.path.join(HERE, "run_vm_qemu.log")]
    dtb = args.dtb
    if not dtb and args.smp > 1:
        # 多核必须用关掉 dwc_otg 的 dtb：2 核下 USB 主机 mux 驱动会把 NULL hcd
        # 传进 tcc_mux_hcd_create_pdev，触发厂商 BUG 宏 + for(;;) 自锁，boot 停在 1.8 s。
        _nosmp = {3584: r"..\.workbuddy\main_nousb_3584.dtb"}
        path = os.path.join(HERE, _nosmp.get(args.mem, r"..\.workbuddy\main_nousb.dtb"))
        if os.path.exists(path):
            dtb = path
            print("[run_vm] --smp %d --mem %d -> 自动使用 %s（已禁用 dwc_otg 的 dtb）"
                  % (args.smp, args.mem, os.path.abspath(dtb)))
    if not dtb:
        # 内存和 dtb 必须配套：dtb 里的 memory 节点决定客机能看见多少 RAM
        _auto = {3072: r"..\.workbuddy\main_3g.dtb",
                 3584: r"..\.workbuddy\main_3584.dtb"}
        if args.mem in _auto and os.path.exists(os.path.join(HERE, _auto[args.mem])):
            dtb = _auto[args.mem]
            print("[run_vm] --mem %d -> 自动使用 %s" % (args.mem, dtb))
    if dtb:
        argv += ["--dtb", os.path.abspath(dtb)]
    if args.fullscreen:
        argv.append("--fullscreen")
    if not args.no_bringup:
        argv.append("--bringup")
    if args.shot_first:
        # --screenshot-frames is the legacy "shot after N frames" trigger; push
        # it out of reach so only --shot-at (wall clock) fires.
        argv += ["--shot-at", str(args.shot_first),
                 "--screenshot", args.shot_path,
                 "--screenshot-frames", "100000000",
                 "--wait", "100000000",
                 "--exit-after-shot"]
    for c in args.post_cmd:
        argv += ["--post-cmd", c]
    if args.mem_check:
        argv += ["--post-cmd", "grep MemTotal /proc/meminfo",
                 "--post-cmd", "grep MemAvailable /proc/meminfo"]
    if args.diag:
        argv += ["--post-cmd", "dumpsys power | grep -m2 mWakefulness",
                 "--post-cmd", "dumpsys window windows | grep -m1 mCurrentFocus"]
    if args.proc_check:
        argv += ["--post-cmd", "ps -A | grep dn8cl",
                 "--post-cmd", "getprop ro.kernel.qemu",
                 "--post-cmd", "getprop qemu.gles",
                 "--post-cmd", "logcat -d -b crash | tail -20"]
    if args.auto_tap:
        argv += ["--auto-tap", args.auto_tap]
        if args.tap_at:
            argv += ["--tap-at", str(args.tap_at)]
    if args.bt_enable:
        argv.append("--bt-enable")

    if args.death_check:
        argv += ["--late-at", str(args.death_check),
                 "--late-cmd", "ps -A | grep dn8cl",
                 "--late-cmd", "logcat -d -b crash | grep -i humax | tail -24",
                 "--late-cmd", "logcat -d -b events | grep -E 'am_kill|am_proc_died' | tail -14",
                 "--late-cmd", "dumpsys meminfo | head -12"]
    for c in args.late_cmd:
        argv += ["--late-cmd", c]

    sys.argv = argv
    return host.main()


if __name__ == "__main__":
    sys.exit(main())
