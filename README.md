# CN7C 车机（Telechips TCC8031 / Android 9）QEMU 软模拟与固件研究

一套可以在普通 PC 上把 **Telechips TCC8031 车机固件** 跑起来的 QEMU 机器模型，以及在它上面做的一系列固件结构、投射（CarPlay / AndroidAuto / CarLife）栈的逆向分析记录。

研究对象是一台第七代伊兰特（CN7）车机的 DRIVEMODS 定制固件（`BHCN-T3103C`，版本串 `CN7C.CHN.SOP.T.V1.0.220924`，Android 9）。目标是：

1. 在不需要真车的情况下，用软件模拟复现车机行为（开机、Launcher、设置页、投射页）；
2. 搞清楚这套固件里 CarPlay / AndroidAuto 的**实现体在哪、为什么设置页不显示、缺什么**；
3. 记录所有走过的弯路，让别人不必重走。

> 本仓库**不包含**任何厂商固件镜像、APK 原包、签名私钥、许可证文件或授权绕过工具。仓库内容是可独立分发的机器模型代码、分析脚本和分析文档；复现需要你自己合法持有的固件。

## 目录

| 路径 | 内容 |
|---|---|
| `qemu/tcc8031.c` | 自建的 `tcc8031` 机器模型（单一文件，约 95 KB） |
| `qemu/0001-tcc8031-machine.patch` | 相对上游 QEMU 的全部改动（含 GIC / SDHCI / CPU / PSCI 的小补丁） |
| `qemu/README-build.md` | 编译与启动方法 |
| `tools/` | 本次研究用到的脚本：起机、抓帧、ext4 只读解析、QEMU monitor 内存导出、壳层静态/动态分析 |
| `docs/` | 17 篇研究文档（固件结构、投射栈、壳层拆解、方案对比等） |
| `dist/` | 预编译的 Windows x86-64 `qemu-system-arm.exe`（zip，由上面同一份源码构建） |

## 机器模型做了什么

TCC8031 是车机里那颗 SoC，公版 QEMU 没有它的板级模型，所以从零写了一个 `hw/arm/tcc8031.c`：

- **CPU / 内存**：Cortex-A7 双核（`-smp 2`），3.5 GiB 客机内存，内存基址 `0x20000000`；
- **中断**：GIC-400 + 自定义 PPI 连线（原厂 DTB 里的中断映射和公版不一致，补丁在 `hw/intc/arm_gic.c`）；
- **串口**：PL011，`ttyAMA0`，Android 的 `console` 走它；
- **存储**：SDHCI（eMMC），四个分区（system / vendor / userdata / cache）由外部镜像文件按偏移拼出来；
- **显示**：把客机 framebuffer 定时抓成 PNG / 窗口帧流（`TCC8031_FB_PERIOD_MS` 控制抓帧间隔），实测稳定 9–10 fps @1920×720；
- **I2C**：8 个控制器；其中 `i2c-3` 上挂了一个 **MFi 协处理器从机（地址 0x10）** 模型，用来对应原厂 `libsimfapple.so` 里硬编码的 `open("/dev/i2c-3")`，这样 CarPlay 认证链路在模拟器里不会因为「找不到协处理器」直接失败；
- **电源/充电**：`tps254900` 相关的寄存器与 GPIO 行为（早期模拟器卡死、黑屏的根因之一就是这里不完整导致充电器故障检测反复触发）。

另外为了跑 Android 9 的 bootimage，补了几个上游没有的行为：`target/arm/cpu.c` 的 CPU id / MIDR 兼容、`target/arm/tcg/psci.c` 的 PSCI 版本、`hw/sd/sdhci.c` 的 version register（Android 的 sdhci 驱动会读它做能力判断）。

## 主要结论（摘要，细节见 `docs/`）

- **投射栈是齐的，产品层是空的**：`/vendor/lib` 下 iAP2 栈完整（`libsimfapple.so` / `libsimfengine.so` / `libsimfhal.so` / `libsimfplugin.so` / `libsimfsdk.so` / `libsimfmedia.so`），Java 侧真代码在 `android.humaxdigital.carlife.vdex`（1.5 MB，含 `PhoneProjectionJNI` 的 126 个方法与大量 `IAdmeta` 引用）。但 `/system/app/CarPlay/CarPlay.apk`（37 KB）与 `AndroidAuto.apk`（33 KB）里的 `classes.dex` 都是 **156 字节的空 dex** —— 也就是说「能连」的底层在，但「给用户看的那个界面」不在这两个包里。
- **设置页只列百度 CarLife 的原因**：CarPlay / AndroidAuto 没有被当作可用投射源注册。是否注册与 `/.cryseed`（16 B）、`/.region`（`CHN`）以及 license 相关分支有关，页面上还写着三条互斥文案（启用 CarLife 必须禁用 CarPlay/AA 等）。
- **`/init` 那 26.4 MB 是壳，不是功能**：DRIVEMODS 的 `/init` 从原厂 1.5 MB 膨胀到 29.5 MB，前面挂了自解密壳（两层，CFB 型，常数硬编码在指令里）。实测结论：整段载荷**只有最初 1684 字节被解密执行**，其余 6468 个 4 KB 页熵稳定在 7.95–7.98（密文）；把 `e_entry` 改回原厂入口 `0x9e6d` **绕过整个壳，系统照样正常启动到桌面**。所以它更像混淆/校验层，而不是承载 CarPlay 的加载体（另一份定制包报告称载荷里有 6 MB CarPlay 类，与本包实测不符，见 `docs/DRIVEMODS_CarPlay深挖报告.md`）。
- **模拟器的稳定性问题是可以根治的**：卡死、黑屏、掉帧主要来自 I2C 控制器与 `tps254900` 模型不完整，补齐后可以长时间稳定出帧；`fps=0` 有时只是 `screen_off_timeout` 息屏，不是死机。

## 快速开始

见 [`qemu/README-build.md`](qemu/README-build.md)。最简版本：

```powershell
# 1. 取 QEMU 源码（8.x），打补丁
git clone https://gitlab.com/qemu-project/qemu.git
cd qemu
git apply /path/to/0001-tcc8031-machine.patch

# 2. 编译（Windows / MSYS2 或 Linux 交叉编译均可）
./configure --target-list=arm-softmmu --enable-sdl
ninja -C build

# 3. 用你自己的固件镜像起机
build/qemu-system-arm.exe -M tcc8031 -m 3584 -smp 2 \
  -kernel boot.img -dtb main_nousb_3584.dtb \
  -drive file=system_emmc.img,format=raw,if=sd \
  -serial stdio
```

`tools/run_vm.py` / `tools/run_stable.py` / `tools/tcc8031_host.py` 是本次研究实际使用的启动与帧流封装，含自动选 DTB、帧抓取、`--post-cmd` 客机命令通道等。

## 免责声明

本项目仅用于**自有设备的互操作研究、备份与教学**。仓库内不含任何厂商固件、APK、密钥或授权凭据，也不提供任何绕过商业授权（含 MFi / CarPlay 认证）的方法或工具。请遵守你所在地区的法律与设备厂商的许可协议；因使用本仓库内容造成的设备损坏、保修失效或法律风险由使用者自负。

## 许可

代码（`qemu/`、`tools/`）MIT；文档（`docs/`）CC BY 4.0。
