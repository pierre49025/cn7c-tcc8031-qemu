# sdhci-tcc 私有版本寄存器定位 — 逆向笔记

> 目标：让 QEMU 模拟的 eMMC 能被内核 sdhci-tcc 驱动识别，挂载 system 分区。
> 当前卡点：sdhci-tcc probe 时报 `unsupported version 0xffffffff`，需定位它读的私有版本寄存器地址。

## 一、已知事实（已验证）

| 事实 | 结论 |
|---|---|
| QEMU 侧 SDHCI 映射 | 完全正确。QMP `xp` 读 0x164400FC = **0x2401**（SDHCI v2），0x16440040 = capareg 0x057834b4 |
| `DBG sdhci_read` 日志 | **从未触发** → 内核从不读 0x16440000 主段 |
| 0x16470000 PHY 段（dummy RAM） | 读返回 0，但 `unsupported version` 仍 0xffffffff → 也不是这段 |
| 内核驱动 | 只有 `sdhci-tcc`（compatible `telechips,tcc803x-sdhci`），**无** generic-sdhci 匹配 |

**结论**：`0xffffffff` 来自一个**尚未映射的 Telechips 私有地址**，非标准 SDHCI 0xFE，也非 dtb reg 里的 0x16470000 PHY 段。

## 二、dtb sdhc0 节点关键信息

```
sdhc0@0x16440000 (controller-id=0, non-removable, bus-width=8, status=okay)
  compatible = "telechips,tcc803x-sdhci"
  reg = <0x16440000 0x100  0x16470000 0x200  0x00 0x00  0x164700fc 0x04>
        └─主寄存器        └─PHY/时钟段       └─空        └─附加寄存器
  interrupts = <0 74 4>   (SPI 0x4a=74)
  clocks = ... (CKC 时钟)
  tcc-mmc-clk-out-tap / tcc-mmc-cmd-tap / tcc-mmc-data-tap / tcc-mmc-taps / tcc-mmc-reset
```

## 三、probe 错误序列（内核日志）

```
sdhci-tcc 16440000.sdhc: unsupported version 0xffffffff
sdhci-tcc 16440000.sdhc: failed to get channel configs
sdhci-tcc 16440000.sdhc: parsing dt failed (-517)
```

## 四、sdhci-tcc 驱动结构（来自 CSDN 逆向文章）

- probe 流程：`sdhci_pltfm_init` → `sdhci_get_of_property` → `mmc_of_parse` → `sdhci_tcc_parse_configs` → `set_core_clock` → `sdhci_add_host` → `sdhci_setup_host` → `sdhci_read_caps`
- 关键函数（内核字符串提取）：`sdhci_tcc_parse_configs`、`sdhci_tcc803x_parse_channel_configs`、`sdhci_tcc803x_set_channel_configs`、`sdhci_tcc803x_set_core_clock`
- quirks：`SDHCI_QUIRK_CAP_CLOCK_BASE_BROKEN`、`SDHCI_QUIRK2_PRESET_VALUE_BROKEN`、`SDHCI_QUIRK2_STOP_WITH_TC`
- `unsupported version` 在 `sdhci_tcc_parse_configs` 里，读版本寄存器（偏移待定位）

## 五、字符串定位（kernel_decompressed 偏移）

- `unsupported version`：0xE6B437、0xE6B777、0xE6B818（多个，sdhci 相关）
- `failed to get channel configs`：0xE6B4B5（约）
- 注意：这些偏移在 **.rodata 数据段**（capstone 反汇编得 0 条指令），需在 .text 里找引用它们的 literal pool

## 六、内核镜像布局（本次 gdb 定位，已纠正）

- **物理加载基址 = 0x20008000**（TEXT_OFFSET=0x8000，不是 0x20000000）
  - 物理 0x20000000 = head.S 入口跳转代码（`mov r0,#0` + `ldr pc,[pc,#4]` 跳到 0x20010000）
  - 真正内核代码从物理 0x20008000 开始
- **映射关系**（实测确认）：
  - 物理地址 = 文件偏移 + 0x20008000
  - 虚拟地址 = 文件偏移 + 0xc0008000（PAGE_OFFSET 0xc0000000 + TEXT_OFFSET 0x8000）
- **字符串精确定位**（QMP `xp` 实测）：
  - 物理 0x20e73777 = `"unsupported version 0x%x\n"` ✅
  - 对应 kernel_decompressed 文件偏移 0xe6b777
  - 同区域：`"sdhci-pltfm: SDHCI platform and OF driver helper"`、`"Unbale to set core clock"`（Telechips 源码 typo）、`"failed to get channel configs"`（0xe6c024）
- **kernel_decompressed 文件陷阱**：并非纯解压 Image，内含 gzip/lz4 压缩数据（0xbfc520 处有 magic），之前"解压"不完整。真正内核 Image 在运行时内存 0x20008000 起。

## 六-b、字符串引用方式（定位卡点）

sdhci-tcc 代码用**位置无关方式**引用字符串：
- 整个文件搜不到 0xc0e73777 的绝对地址字节
- `ldr` literal pool、`movw/movt`、`adr` 相对寻址 三种方式都搜不到
- 说明内核用 PIC/运行时重定位，字符串地址运行时才算出

## 七、下一步方法（更稳）

1. 用 QMP `memsave` 从运行时内存 dump 真正解压后的内核 Image（0x20008000 起）
2. 对真内核用 capstone 反汇编 sdhci-tcc .text，找读版本寄存器的 MMIO 地址
3. 或看 Telechips BSP 源码 sdhci-tcc.c 的 sdhci_tcc_parse_configs 读的寄存器
4. 环境坑：gdb stub 反复段错误、QMP 连接时断、`&` 后台进程被清理 → 用 run_in_background 或单命令内 timeout+& 组合

## 七、下一步方法（gdb 反汇编定位）

1. 用 ARM 交叉 gdb（`arm-none-eabi-gdb` 或 `aarch64-none-elf-gdb`）—— MSYS2 可 `pacman -S mingw-w64-ucrt-x86_64-gdb-multiarch` 或类似
2. 或用 Python capstone 在正确 .text 段搜引用字符串 0xE6B777 的 `ldr` literal pool
3. 或用 QEMU gdb stub + `monitor xp` 实时监控内核访问
4. 定位到私有版本寄存器地址后，在 tcc8031.c 里加对应 memory region 返回正确版本值

## 八、重大进展：dtb reg 第4段 + rodata 寄存器名（本次）

### 8.1 dtb sdhc 三通道 reg 完整结构（决定性）

反编译 dtb.img 确认，三个 SDHC 通道各自主寄存器段 + PHY 段，但**共享同一个版本寄存器**：

```
sdhc0 (eMMC): reg = <0x16440000 0x100  0x16470000 0x200  0x00 0x00  0x164700fc 0x04>
sdhc1 (SD):   reg = <0x16450000 0x100  0x16470050 0x200  0x00 0x00  0x164700fc 0x04>
sdhc2 (SDIO): reg = <0x16460000 0x100  0x164700a0 0x200  0x00 0x00  0x164700fc 0x04>
                                              └各自PHY(0x50/0xa0偏移)    └共享版本寄存器
```

**`0x164700fc`（4 字节）= SoC 级共享「system version」寄存器**，三个通道读同一个。

### 8.2 rodata 字符串暴露 sdhci-tcc.c 完整寄存器名（kernel_decompressed）

`drivers/mmc/host/sdhci-tcc.c` 的私有寄存器名与 dump 格式全在 rodata（0xe6a000-0xe6c200）：

| 字符串 | 偏移 | 含义 |
|---|---|---|
| `sdhci-tcc%d: unsupported version 0x%x` | 0xe6b769 | probe 版本检查（失败路径） |
| `unsupported version 0x%x` | 0xe6bde0 | hs400 版本检查（失败路径） |
| `system version 0x%x` | 0xe6be78 | **成功路径，打印读到的系统版本** |
| `auto tune result register 0x08%x` | 0xe6be38 | auto tune 寄存器 |
| `do not support hs400` | 0xe6bdc8 | hs400 判断 |
| `sdhci-tcc: HOSTCFG : 0x%08x | CAPARG0 : 0x%08x` | 0xe6b850 | 寄存器 dump |
| `sdhci-tcc: CAPARG1 | ODELAY | DELAYCON` | 0xe6b884 | 寄存器 dump |
| `TAPDLY | CAPARG0 | CMDDLY | DATADLY0-7 | CLKTXDLY` | 0xe6b9e4-0xe6bbb4 | tap/delay 寄存器 |

私有寄存器全集：**HOSTCFG、CAPARG0、CAPARG1、ODELAY、DELAYCON、TAPDLY、CMDDLY、DATADLY0~7、CLKTXDLY**。

### 8.3 版本判断逻辑（推断，高置信度）

`sdhci_tcc803x_parse_channel_configs` 里：
1. 读 `0x164700fc`（system version 寄存器）→ 打印 `system version 0x%x`
2. 若版本值不匹配支持的版本 → 打印 `unsupported version 0x%x` + 返回错误
3. 返回错误 → probe 报 `failed to get channel configs` → `parsing dt failed (-517)`

`0xffffffff` = QEMU 里 `0x164700fc` 未被正确映射返回的默认值（RAM 未初始化/未映射读默认）。

### 8.4 为什么 QEMU 当前读返回 0xffffffff（根因定位）

当前 tcc8031.c 的 PHY dummy 段只覆盖 `0x16470000` 起 0x200 字节（0x16470000-0x164701ff），
`0x164700fc` 理论上在该段内应返回 0。但报 0xffffffff 说明：

- **内核实际读的地址不是 0x164700fc**，而是通过 `of_iomap` 的 reg 第 4 段
  得到的一个运行时地址。若 `sdhci-tcc` 用 `platform_get_resource` 取第 4 段
  （IORESOURCE_MEM index 3）失败或取到错误段，iomap 后读就返回 0xffffffff。
- 或驱动读的是 PHY 段内**更深的私有偏移**（如 0x16470100+，超出 dummy 段）。

### 8.5 关键参考：Telechips MMC 私有寄存器（Hans J. Koch TCC8xxx 补丁）

lore.kernel.org 2010 年 TCC8xxx SoC 支持补丁（arch/arm/plat-tcc）：
```c
/* MMC controller registers */
#define MMC0_BASE (AHB_PERI_BASE_VIRT + 0xe000)
#define MMC1_BASE (AHB_PERI_BASE_VIRT + 0xe800)
```
确认 Telechips MMC 是私有寄存器布局（非标准 SDHCI），寄存器偏移与标准 0xFE 无关。

### 8.6 下一步（确定的动作）

1. **首选**：在 tcc8031.c 给 PHY 段加读监视（log 所有读地址+值），
   精确捕获 sdhci-tcc probe 读的每个 MMIO 地址 → 确定版本寄存器真实地址
2. 同时把 PHY dummy 段**扩大到 0x16470000-0x16471000**（覆盖可能的深偏移），
   并让 `0x164700fc` 返回一个非 0 的「版本」值（如 0x1）测试是否过 `system version` 检查
3. 若 `system version` 检查通过，接着模拟 CAPARG0/CAPARG1/HOSTCFG 等私有寄存器
   （QEMU generic-sdhci 只提供标准 SDHCI 寄存器，Telechips 私有段需额外映射）

## 九、运行时穷举实验：版本寄存器根本不在 SDHC 区（本次决定性结论）

### 9.1 三条运行时证据（铁证）

| 实验 | 方法 | 结果 |
|---|---|---|
| 主段 0x16440000 | `-trace sdhci_access=on` | **0 行访问** → 驱动从不读 generic-sdhci 主段 |
| PHY 段 0x16470000-0x16471000 | 读监视回调 `memory_region_init_io` | **0 次触发** → 驱动从不读 PHY 段 |
| SDHC 周边 gap 0x16410000-0x16500000 | 读监视回调 | **0 次触发** → 驱动从不读 SDHC 周边 |
| 0x164700fc 写 marker 0xdeadbeef | `address_space_write` | 报错仍 `0xffffffff` → **版本寄存器不是 0x164700fc** |

**结论：`unsupported version 0xffffffff` 读的地址，完全不在 SDHC 区域（0x16410000-0x16500000）。**

### 9.2 真内核 dump 成功 + Thumb-2 确认

- 用 gdb `dump binary memory 0xc0008000 0xc1808000` 成功 dump 24MB 真正解压内核 → `kernel_real.bin`
- 关键纠正：**kernel_real.bin 才是正确解压的内核**（gzip 仅 1 处 0xbfc520 + xz 1 处 0xe32a28），
  之前 `kernel_decompressed` 含 7 处 gzip，是**错误/不完整**的解压产物
- **内核是 Thumb-2 编译**（144958 个 Thumb-2 BL 指令），非纯 ARM → 之前 ARM 模式搜 adr/movw/movt 全失败的原因
- `unsupported version`/`system version` 字符串在 rodata 0xe6bde0/0xe6be78，但**引用它们的代码搜不到**（ARM+Thumb 双模式都 0 命中）

### 9.3 为什么引用代码搜不到（关键推断）

这些字符串在 `.rodata`，引用它们的代码在 **`.init.text`**（`sdhci_tcc_parse_configs` 是 __init 函数），
内核启动后 `free_initmem` 已释放 .init.text。所以：
- 字符串（.rodata）还在 → 能搜到
- 引用代码（.init.text）已释放 → dump 时已消失，搜不到

`unsupported version` 报错发生在 probe 阶段（1.7s），**早于** .init 释放，但 dump 内存是在内核跑起来之后。

### 9.4 最终结论与下一步

**版本寄存器地址仍未精确定位，但已排除整个 SDHC 区。** 剩余可能：

1. **最可能**：版本号来自 **时钟控制器 CKC**（`sdhci_tcc803x_parse_channel_configs` 里读 system version 前，先要 set_core_clock 初始化 CKC）。CKC 未模拟 → 读时钟/版本返回 0xffffffff
2. 或来自 **DT 属性解析**：`controller-id` / `tcc-mmc-taps` 等属性缺失导致版本计算失败
3. 或版本寄存器在 **PHY 段的更深偏移**（0x16471000+，超出我监视的 0x1000）

**下一步（按性价比排序）：**
1. **模拟 CKC 时钟控制器**（这是 sdhci-tcc probe 的前置依赖，也是内核启动日志里大量外设 probe 失败的共同根因）
2. 或在 probe 阶段（1.7s 前）用 `-d exec` 精确 dump .init.text，反汇编 `sdhci_tcc803x_parse_channel_configs` 找版本读取
3. 或改 dtb：去掉 hs400 相关属性（`tcc-mmc-hs400-pos-tap` 等），让驱动跳过版本检查路径

## 十、根因锁定：CKC 时钟控制器未模拟（决定性）

### 10.1 铁证：tcc_init_timer 同样读回 0xffffffff

内核启动日志（0.012s，极早期）：
```
tcc_init_timer: clk_rate: 4294967295     ← = 0xffffffff
```

`clk_rate = 0xffffffff` 与 `unsupported version = 0xffffffff` 是**同一根因**：
CKC 时钟控制器未模拟，内核读时钟频率寄存器返回 0xffffffff。

### 10.2 CKC 节点（dtb）

```
ckc@14000000 {
    compatible = "telechips,ckc";
    reg = < 0x14000000 0x1a8     ← CKC 主寄存器
            0x14400000 0x114
            0x13500000 0x18
            0x12380000 0x08
            0x10010000 0x08
            0x16051000 0x18
            0x16494400 0x08     ← SDHC 区附近！
            0x15100000 0x200000
            0x11da0000 0x08
            0x17000000 0x300000
            0x10000000 0x10
            0x1a000000 0x10
            0x13540000 0x10 >;
};
```

13 段 reg，含 `0x16494400`（SDHC 区附近，在 sdhc2 之后、PHY 段之前）。

### 10.3 实验：映射 CKC 主段 0x14000000 返回 0

在 tcc8031.c 给 0x14000000 映射 2MB RAM（返回 0），结果 **clk_rate 仍 0xffffffff、unsupported version 仍 0xffffffff**。

说明：时钟频率寄存器**不在 0x14000000 主段**，而在 CKC 的**其他段**（可能是 0x16494400 或 0x13500000 等），
或时钟频率来自 `of_clk_get_rate` 的 DT 计算（`assigned-clock-rates`），而非读寄存器。

### 10.4 最终结论

- **版本寄存器 `0xffffffff` 根因 = CKC 时钟控制器未完整模拟**（与 `tcc_init_timer clk_rate=0xffffffff` 同源）
- sdhci-tcc 的 `sdhci_tcc803x_parse_channel_configs` 读 system version 时，依赖 CKC 的时钟/版本信息
- 单纯映射 0x14000000 不够，需要定位具体时钟频率寄存器的段（13 段里的某段）

### 10.5 下一步（明确）

1. 定位 CKC 时钟频率寄存器的确切段：给 CKC 的 13 段**逐段**映射 RAM 返回 0，看 `clk_rate` 何时不再是 0xffffffff
2. 或直接实现一个最小 CKC 设备（`telechips,ckc`），返回合理的时钟频率（如 62MHz，日志 `sched_clock: 56 bits at 62MHz`）
3. CKC 搞定后，sdhci-tcc 的 set_core_clock 和 version 检查应能通过，再回到 eMMC 挂载

## 十一、最终根因：chip id 通过 PSCI SMC 从安全世界读取（决定性）

### 11.1 反汇编定位 chip_info_init（kernel_full.bin）

成功用 zlib（wbits=31）从 zImage 解压出**完整内核** `kernel_full.bin`（21MB，含 .init.text），
反汇编定位了 `chip_info_init`（函数体 0x102b478）和 `sdhci_tcc_parse_configs`（0x6f6634）。

**关键反汇编**（chip_info_init，0x102b498）：
```asm
0x102b498: mov  r0, #0x7000
0x102b4b0: movt r0, #0x8200       → r0 = 0x82007000  (SMC 函数 ID)
0x102b4a4: mov  r1, r4            → r1 = 0
0x102b4a8: mov  r2, r4            → r2 = 0
0x102b4ac: mov  r3, r4            → r3 = 0
0x102b4d8: bl   #0x20f360          → PSCI SMC 调用
0x102b4dc: ldr  r3, [fp, #-0x30]   → r3 = SMC 返回 r0
0x102b4f4: str  r3, [r6]           → system_rev = SMC 返回值
```

`0x20f360` 是 PSCI SMC 封装（`smc #0` / `hvc #0`）：
```asm
0x20f360: mov ip, sp
0x20f368: ldm ip, {r4,r5,r6,r7}
0x20f36c: smc #0                   ← Secure Monitor Call
0x20f370: pop {r4,r5,r6,r7}
```

### 11.2 决定性结论

- **chip id / system_rev 是通过 `smc #0`（PSCI Secure Monitor Call）从 TrustZone 安全世界（ATF/BL31）读取的**，不是直接 MMIO 读
- SMC 函数 ID = `0x82007000`
- `sdhci_tcc_parse_configs` 读**全局变量 `system_rev`（0xc144d8dc）**，该变量由 `chip_info_init` 通过 SMC 得到
- **QEMU 无 EL3/ATF，`smc #0` 未正确处理 → 返回 0xffffffff → system_rev=-1 → unsupported version 0xffffffff**

这**推翻了之前所有「版本寄存器在 MMIO（CKC/SDHC/chipid）」的假设**——版本号根本不在任何 MMIO 地址，而是 SMC 调用返回。

### 11.3 之前假设的排除证据

- CKC 13 段映射 → 读日志 0 次（驱动从不读 CKC）
- SDHC 主段/PHY/gap → 读监视 0 次
- cpu-id@14200290 4 段映射特征值 → system_rev 仍 -1，4 段读日志 0 次
- **根因：版本号来自 SMC，非 MMIO**

### 11.4 修复方向

1. **模拟 SMC handler**：在 QEMU 的 ARM CPU SMC 异常处理里，拦截 `smc #0` 且 r0=0x82007000，返回正确的 chip id
2. 需确认 TCC803x 的正确 chip id 值（`system_rev` 应返回什么值 sdhci-tcc 才认）
3. 参考 QEMU 的 PSCI 实现（`target/arm/psci.c`），PSCI conduit 已设为 SMC（`QEMU_PSCI_CONDUIT_SMC`）
