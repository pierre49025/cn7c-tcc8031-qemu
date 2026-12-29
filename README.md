# CN7C 车机（Telechips TCC8031 / Android 9）QEMU 软模拟与固件研究

一套能在普通 PC 上把 **Telechips TCC8031 车机固件**跑起来的 QEMU 机器模型，以及在它上面做的一系列固件结构、投射（CarPlay / AndroidAuto / CarLife）栈分析记录。

研究对象：第七代伊兰特（CN7）车机，版本串 `CN7C.CHN.SOP.T.V1.0.220924`，Android 9，SoC 为 Telechips TCC8031。

> 本仓库**不包含**任何厂商固件镜像、APK 原包、签名私钥、许可证文件或授权绕过工具。复现需要你合法持有的固件。

## 仓库内容（规划）

| 路径 | 内容 |
|---|---|
| `qemu/tcc8031.c` | 自建 `tcc8031` 机器模型（约 95 KB，单文件） |
| `qemu/0001-tcc8031-machine.patch` | 相对 QEMU 11.2.0 的全部改动 |
| `qemu/README-build.md` | 编译与起机方法 |
| `tools/` | 起机、抓帧、ext4 只读解析、QEMU monitor 内存导出、壳层分析脚本 |
| `docs/` | 研究文档（固件结构、投射栈、壳层拆解、方案对比） |
| `dist/` | 预编译 Windows x86-64 `qemu-system-arm.exe`（zip） |

## 机器模型做了什么

- **CPU/内存**：Cortex-A7 ×2（`-smp 2`），3.5 GiB 客机内存，内存基址 `0x20000000`
- **中断**：GIC-400 + 按原厂 DTB 自定义的 PPI/SPI 连线（需要改 `hw/intc/arm_gic.c`）
- **串口**：PL011 `ttyAMA0`（Android `console`）
- **存储**：SDHCI（eMMC），system/vendor/userdata/cache 四个分区由外部镜像按偏移拼成
- **显示**：定时抓客机 framebuffer 成帧流（`TCC8031_FB_PERIOD_MS`），实测 9–10 fps @1920×720
- **I2C**：8 个控制器；`i2c-3` 上挂 **MFi 协处理器从机（0x10）** 模型，对应 `libsimfapple.so` 里硬编码的 `open("/dev/i2c-3")`
- **电源**：`tps254900` 寄存器/GPIO 行为（早期卡死、黑屏的根因之一）

另外补了上游没有的：`target/arm/cpu.c` 的 MIDR 兼容、`target/arm/tcg/psci.c` 的 PSCI 版本、`hw/sd/sdhci.c` 的 version register。

## 主要结论（摘要）

- **投射栈齐全、产品层缺失**：`/vendor/lib/libsimf*.so`（iAP2 栈，`libsimfapple.so` 硬编码 `/dev/i2c-3`）+ `android.humaxdigital.carlife.vdex`（1.5 MB，570 处 `carlife`）都在；但 `/system/app/CarPlay/CarPlay.apk`（37 KB）与 `AndroidAuto.apk`（33 KB）的 `classes.dex` 都是 **156 B 空 dex**。
- **设置页只列百度 CarLife**：CarPlay/AA 没有被当作可用投射源注册，页面还写着三条互斥文案。
- **`/init` 的 26.4 MB 是壳+填充，不是功能载荷**：壳只 `mmap` 670,096 B；其中 1,684 B（第一层）+ 667,916 B（第二层解出的第三层）被解密，其余 25,822,832 B（6,304 个 4 KB 页，全页唯一、字节分布均匀、熵 8.000）从未被映射——是随机填充。把 `e_entry` 改回原厂 `0x9e6d` **绕过整个壳仍能正常开机**（实测 10 fps 出帧）。原厂 init 本体在 stage3 里逐字节未改（0x30–0x1568c0 与 stage1 完全一致）。
- **模拟器稳定性可根治**：卡死/黑屏/掉帧主要来自 I2C 与 `tps254900` 模型不完整；`fps=0` 有时只是息屏（约 10 分钟 `screen_off_timeout`），不是死机。

## 快速开始

```bash
git clone https://gitlab.com/qemu-project/qemu.git && cd qemu && git checkout v11.2.0
git apply /path/to/0001-tcc8031-machine.patch
mkdir build && cd build && ../configure --target-list=arm-softmmu --enable-sdl && ninja
```

```bash
qemu-system-arm -M tcc8031 -m 3584 -smp 2 \
  -kernel boot.img -dtb main_nousb_3584.dtb \
  -drive file=system_emmc.img,format=raw,if=sd -serial stdio
```

`tools/run_stable.py` / `tcc8031_host.py` 是实际使用的启动与帧流封装（含自动选 DTB、`--post-cmd` 客机命令通道）。

## 免责声明

仅用于**自有设备的互操作研究、备份与教学**。不含厂商固件、APK、密钥、授权凭据，也不提供绕过商业授权（含 MFi / CarPlay 认证）的方法或工具。请遵守当地法律与厂商许可协议。

## 许可

代码（`qemu/`、`tools/`）MIT；文档（`docs/`）CC BY 4.0。
