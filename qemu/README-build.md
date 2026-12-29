# 编译与启动

## 环境

- 源码：QEMU **11.2.0**（`git clone https://gitlab.com/qemu-project/qemu.git && git checkout v11.2.0`）
- 构建：Windows 用 MSYS2（`mingw-w64-x86_64` 工具链）或 Linux 原生编译，两种都验证过；本仓库的预编译包是 Windows x86-64。
- 只编 `arm-softmmu` 一个目标，产物即 `qemu-system-arm(.exe)`。

## 打补丁

```bash
git checkout v11.2.0
git apply 0001-tcc8031-machine.patch
```

补丁包含：

| 文件 | 改动 |
|---|---|
| `hw/arm/tcc8031.c` | **新增**，机器模型本体（Cortex-A7 ×2、GIC-400、PL011、SDHCI、I2C×8 + MFi 从机、framebuffer 抓帧、tps254900 电源模型） |
| `hw/arm/Kconfig` / `hw/arm/meson.build` | 注册 `CONFIG_TCC8031` 与 `tcc8031.c` |
| `hw/intc/arm_gic.c` | 允许按原厂 DTB 的方式挂自定义 PPI / SPI 连线 |
| `hw/sd/sdhci.c` | 补 version register 等 Android 驱动会读的能力位 |
| `target/arm/cpu.c` | CPU id / MIDR 兼容 |
| `target/arm/tcg/psci.c` | PSCI 版本与调用约定对齐 Android 9 期望 |

## 编译

```bash
mkdir build && cd build
../configure --target-list=arm-softmmu --enable-sdl   # 无图形时可去掉 --enable-sdl
ninja
```

## 起机

```bash
qemu-system-arm -M tcc8031 -m 3584 -smp 2 \
  -kernel boot.img \
  -dtb main_nousb_3584.dtb \
  -drive file=system_emmc.img,format=raw,if=sd \
  -serial stdio \
  -display sdl
```

说明：

- `-m 3584`（3.5 GiB）+ `-smp 2` 是实测能稳定跑 Android 9 的配置；换内存大小要配对应的 DTB（本次研究里 `main_nousb_3584.dtb` 关掉了 `dwc_otg`，因为 USB OTG 模型还不完整会拖慢启动）。
- `system_emmc.img` 是把原机 eMMC 的四个分区（system / vendor / userdata / cache）按原始偏移拼出来的单文件；`tools/ext4read.py` 可以直接按 `base` 偏移只读解析里面的 ext4，不需要挂载、不需要 root。
- 环境变量：`TCC8031_FB_PERIOD_MS`（抓帧间隔，默认 200 ms，100 ms 约等于 10 fps）、`TCC8031_NO_KILL=1`（客机 panic 时不要杀掉进程，方便事后 dump 内存）、`TCC8031_MONITOR_PORT`（额外开一个 HMP monitor 端口）。

## 常用调试手法（都在 `tools/`）

| 需求 | 脚本 |
|---|---|
| 起机 + 帧流日志 | `run_stable.py` → `tcc8031_host.py`（`[host] t=..s frames=.. fps=.. seq=..`） |
| 截当前窗口 | `grab_vmwin.py`（输出 `vm_window_clean.png`） |
| 只用 HMP 导客机物理内存 | `mon_pmemsave.py <port> <addr> <size> <path>`（路径必须用正斜杠） |
| 只读看 ext4 里的文件 | `ext4read.py`：`Ext4(img, base).lookup()/.inode()/.read_file()` |

### 两个坑

1. **HMP 交互通道不可靠**：monitor 的 prompt 是逐字符回显且带 ANSI，用 pty 匹配容易超时；`--post-cmd`（预先写进启动流程的客机命令）比交互式发送可靠得多。
2. **`fps=0` 不一定是死机**：Android 的 `screen_off_timeout` 约 10 分钟息屏，息屏后就没有新帧了（约 6100 帧）。判断死活要看进程和 `[host]` 心跳，不是看 fps。
