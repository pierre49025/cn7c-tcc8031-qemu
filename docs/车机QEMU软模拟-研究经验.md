# 车机 Android 9 固件 QEMU 软模拟 —— 研究经验总结（独立存档）

> 目标系统：Telechips TCC8031（BHCN-T3103C）车机 Android 9 固件
> 目标应用：`com.humaxdigital.automotive.dn8clauncher`（Humax DN8C 车机桌面）
> 最终目标：在纯软件 QEMU 上把整车机系统跑起来，并让桌面**真正上屏**（fb0 / VIOC 扫描出可见画面）
> 本文件是 `qemu_work/EXPERIENCE.md`（逐节逐实验的原始工程日志）之外的**方法论 + 结论提炼版**，两份配合看：
> EXPERIENCE 回答"第 N 次实验到底改了什么、看到什么"，本文件回答"这类问题该怎么查、哪些坑必然踩、结论是什么"。

---

## 0. 最终状态（截至本次整理）

| 项目 | 状态 |
| --- | --- |
| 内核 + Android 9 framework 完整启动 | ✅ `sys.boot_completed=1`（约 220~250 s 客机时间） |
| surfaceflinger 稳定存活 | ✅ 零 SIGSEGV（Mali kbase 建模 + VIOC 中断建模 + 软件 EGL/GLES 替身） |
| launcher 应用层跑通 | ✅（历史某轮）`HomeApplication.onCreate → HomeActivity onCreate/onStart/onResume → 各 widget 建立`，crash buffer 为 0。⚠️ 但这状态不稳定：只要 `bluetooth_manager` 服务缺失，`HomeApplication.onCreate` 就会 NPE 秒死（见 §10.2），2026-12-27 的副本正是这个状态，靠 dex patch 修好 |
| 桌面**上屏**（fb0/VIOC 真有像素） | ✅ M39：`nz=16621`，整屏 100% 非黑、7751 色；M41 拿到 DN8C 桌面本体（底部空调状态条 + 头像 + 时钟 + 顶部 chevron），中文正向可读 |
| 桌面被授权对话框遮挡 | ✅ 已解决：不要用 `input tap`（M40 会把窗口层级一起点没），改 `am force-stop com.humaxdigital.automotive.carmainservice` 再 `am start` 目标 Activity（M41） |
| 桌面中部 widget 区 | ✅ 已解决（2026-12-27）：三块 widget（百度地图汽车版 / FM1 87.5 收音机 / 天气）真的画出来了，见 §10。此前"深色=权限被拒"的判断作废——真因是 launcher 进程被蓝牙 NPE 秒杀 |
| launcher 进程存活 | ✅ 打掉 `HomeApplication.checkAndConnectBluetoothA2DPSink` 的蓝牙 NPE 后，t=600 s `ps` 仍见 `dn8clauncher`（S），无 crash 条目 |
| 底栏归属 | ⚠️ 之前认错：那条空调/头像/时钟状态条属于 `com.humaxdigital.automotive.systemui`（StatusBar），不是 launcher |
| 文本镜像问题 | ✅ 已消失（软件 UI 路径下文本正向），§19.14 的"镜像"结论作废/需重写 |

即：**"能不能真的画出车机界面"这个问题已经回答了"能"**，剩下的是交互（点掉对话框）与工程收尾。

---

## 1. 这套模拟的分层结构（先建立地图，再查问题）

```
宿主 Windows
 ├─ qemu-system-arm（改过的 QEMU，机器模型 hw/arm/tcc8031.c）
 │   ├─ CPU: cortex-a15 单核（-smp 1 唯一稳定）
 │   ├─ Mali kbase 最小寄存器模型（/dev/mali0，骗过 libGLES_mali）
 │   ├─ VIOC 显示模型（0x12000000，RDMA0 = 扫描输出通道 + 帧完成中断 SPI119）
 │   ├─ fb 扫描帧发布：TCC8031_FB_SHM=<name> → 命名共享内存给宿主读
 │   └─ 串口 PL011 → TCP（root shell 控制台，非 adb）
 ├─ 镜像：qemu_work/system_emmc.img（GPT：system / vendor / userdata / cache）
 └─ Python 侧工具链（qemu_work/*.py）：SerialLink / FrameSource / ext4 读写 / 离线取证
```

客机内部（关键因果链）：

```
App（hwui 或 Skia CPU）→ gralloc buffer（/dev/ion，0x40000000 起 5.4 MB 粒度）
   → SurfaceFlinger 合成 → HWC（HWC1.4，经 libhwc2on1adapter 适配）
   → /dev/graphics/fb0（tca_fb，3 页虚拟屏 1920x2160）
   → VIOC RDMA0 BASE（0x40000000 / 0x40546000 / 0x40a8c000）
   → QEMU 读到命名共享内存 → 宿主 PNG
```

排查任何"黑屏/没反应"的问题，都要先问：**这条链断在哪一段**。本项目的绝大多数时间都花在准确回答这个定位问题上。

---

## 2. 方法论：本项目真正有效的研究手法

### 2.1 串口就是控制台，别指望 adb
- 串口是 **root shell**，命令以 `console:/` 提示符判定结束（`SerialLink`）。
- 超长命令行会被行编辑器搞乱（`\x08`/`\r` 混入）→ **只发短命令**，一次一条。
- 判定结果要按行匹配独立 token（`getprop sys.boot_completed` → 只认单独一行 `1`/`0`），不要把命令 echo 当命中（`m32_bluetooth_enable.py` 就踩过这个 bug）。

### 2.2 "在客机里落盘，关机后离线从镜像读"——本项目最重要的效率技巧
串口 115200 传大文件极慢。正确做法：
1. 客机内 `命令 > /data/local/tmp/gfxNN/xxx.txt; sync`；
2. QEMU 退出后，用 `ext4_img.OffExt4('system_emmc.img', E.USERDATA_OFF)` 直接读 ext4 里的文件（`grab_ud2.py cat`）。

一次启动能带走 logcat(1.2 MB)、dumpsys SurfaceFlinger(30 KB)、crash buffer、HWC 调试日志，全部无需串口传输。
**注意路径映射**：userdata 分区的文件系统根就是 `/data`，所以 `/data/local/tmp` 在镜像里写作 `/local/tmp`，`/data/misc` 写作 `/misc`。

### 2.3 抓帧：共享内存扫描输出
- QEMU 侧 `TCC8031_FB_SHM=<name>`：每次帧完成中断后，把 `fb_pa` 指向的客机物理内存按 `w*h*4` 拷进命名共享内存（带 seq 奇偶协议的 seqlock）。
- 宿主 `FrameSource(name).grab(hdr)` 读一帧，`Image.frombytes(...,"BGRA")` 存 PNG。
- `nz`（非黑采样数）是最便宜的量化指标：**先看 nz，再看图**。
- 自检手段：`TCC8031_FB_TESTPATTERN=1` 由 QEMU 注入渐变图，能验证"抓帧+编码"链路本身没坏（否则会把采集 bug 误判成渲染 bug）。

### 2.4 差分实验法（一次只动一个变量）
本项目几乎每个结论都是"两次只差一个变量的启动"比出来的，例如：
- 有 wrap vs 无 wrap（M33/M34）→ 推翻"蓝牙 NPE 是桌面不渲染的根因"；
- 原厂 HWC vs 自写 HWC（M37）→ 证明"全 Client 合成依赖 GL"；
- 加/不加 `ro.kernel.qemu=1 + qemu.gles=0`（M39）→ 证明"应用 buffer 黑"是 hwui 走 GL 造成的。

### 2.5 给子系统加"自证用"的插桩，而不是靠猜
- QEMU 侧：`TCC8031_*` 环境变量门控日志（默认关闭、零影响）。
- HWC 侧：写文件日志 + `__android_log_print`，并且**要能读到**（见坑 5.1）。
- 插桩要打"判决性字段"：`compositionType`、`handle`、`format`、`stride`、`crop/displayFrame`、以及**源 buffer 的非零像素统计**（`SRCSTAT`）——最后这一条直接决定了 M38 的结论。

---

## 3. 关键技术结论（可直接复用的知识库）

### 3.1 Android 9 图形栈：hwui 没有软件管线
- `libhwui.so` 只有 `Skia (OpenGL)` / `Skia (Vulkan)` 两条管线，**没有 SkiaSoftwarePipeline**。
- 想让应用走 CPU（Skia 软件 Canvas）只有一条官方路：
  ```java
  // ThreadedRenderer.isAvailable()
  if (ro.kernel.qemu == 0) return true;
  qemu_gles = SystemProperties.getInt("qemu.gles", -1);
  if (qemu_gles == -1) return false;
  return qemu_gles > 0;
  ```
  → `ro.kernel.qemu=1` + `qemu.gles=0` 时 `ThreadedRenderer.create()` 返回 null，
  `ViewRootImpl.mHardwareAccelerated=false`，`draw()` 走 `Surface.lockCanvas()`，
  **由 Skia 在 CPU 上直接画进普通 gralloc buffer**。这就是模拟器 `-gpu off` 的原理。
- 副作用：SF 也会去走 libEGL 的 emulator 分支，需要配合改 `libEGL.so`（见 3.2），否则 abort。

### 3.2 libEGL 的 emulator 分支（0 字节都别猜，按代码走）
- `setEmulatorGlesValue()`：`ro.kernel.qemu.gles==1` → 写 `qemu.gles=1`；否则若 `/vendor/lib/egl` 存在 → `property_set("qemu.gles","2")`。
- `checkGlesEmulationStatus()` 读 `qemu.gles`：0→`/vendor/lib/egl/libGLES_android.so`（镜像里没有 → SF abort）；1→`lib<kind>_emulation.so`；2→`lib<kind>_swiftshader.so`（也没有）。
- 破解（`patch_libegl_emu2.py`，全是**等长字符串改写**）：
  1. 独立字面量 `qemu.gles`（off `0x1b777`）→ `qemu.glex`：让 `property_set` 写不到真属性（`qemu.gles` 保持 0 → Java 侧软件渲染），而 `checkGlesEmulationStatus()` 读到 `qemu.glex=2` → status 2；
  2. `_swiftshader.so`（off `0x1b922`）→ `_mali.so`：status 2 拼出 `/vendor/lib/egl/libGLES_mali.so`（我们的软件替身）→ SF 的 RenderEngine 正常初始化、不崩。
- `qemu.gles` 字面量在文件里出现 5 次（含日志串、`ro.kernel.qemu.gles`），**只能改那个 NUL 终止的独立字面量**。

### 3.3 软件合成 HWC1.4 的设计要点
自写 HAL（`hwcsw/hwc/hwc_sw2.c`，编译为 `libhwc_sw.so`，装成 `/vendor/lib/hw/hwcomposer.tcc803x.so`）：
- `prepare()`：**把所有带 handle 的 layer 全部 claim 成 `HWC_OVERLAY`**（跳过 `FRAMEBUFFER_TARGET`/`SIDEBAND`/无 handle）。这一步是"绕过 GL 合成"的关键：只要 layer 归 HWC，SF 就不会去 GL 渲染它。
- `set()`：`memset(back,0)` → 对每个 OVERLAY layer 做 CPU `blend_layer()` → `sw_present()` 把 back 拷进 `/dev/graphics/fb0`。
- `blend_layer()` 要处理：
  - mali `private_handle_t`（ver=12 / nfds=2 / nints=57 / magic=0x03141592）字段偏移：fd `0x0C`、w `0x28`、h `0x2C`、fmt `0x30`、stride `0x58`、size `0xA0`、offset `0xE8`；
  - **私有格式 `0x2b`**：按 `size/(stride*h)` 推 bpp，4 bpp 就当 `RGBA_8888`（这是当初"blend 出内容"的关键修复）；
  - crop / displayFrame 缩放（16.16 定点步进）、`HWC_BLENDING_*` 三种混合、planeAlpha。
- `sw_present()` 必须写**当前 yoffset 对应的那一页**（`FBIOGET_VSCREENINFO` → `yoffset*line_length`），否则驱动一旦 pan，写 page 0 就是白写（本次已在 M38 加了这段，实测本机 yoffset 恒为 0）。
- 帧缓冲事实：`fb0` id=`tccfb`、`smem_start=0x40000000`、`smem_len=0x2000000`、`line_length=7680`、`1920x720`、虚拟 `1920x2160`（3 页）。

### 3.4 原厂 HWC 为什么必然黑屏
厂商 `hwcomposer.tcc803x.so` 的合成路径依赖 `/dev/overlay` + `/dev/g2d`；本内核 `vioc-g2d: disabled`、`/dev/g2d` 不存在 → 它把**所有图层判为 Client** → 整屏交给 SF 的 RenderEngine 用 Mali GL 合成 → GL 是替身 → **全黑**（`dumpsys SurfaceFlinger` 里 4 个 layer 全 `Client`，`Client target` 有 buffer 但内容是黑的）。

### 3.5 `setprop wrap.<pkg>` 会毁掉该进程的 framework 资源表（大坑，务必记住）
- 早期为了让 `am start` 不被 10 s attach 超时杀掉，曾用 `setprop wrap.<pkg> logwrapper` 放宽超时。
- 后果：被 wrap 拉起的进程 framework 资源表整体缺失，`Resources.getBoolean(0x011200ea)`（= `android:bool/db_compatibility_wal_supported`）抛 `Resources$NotFoundException`；同一进程 `WrapperInit` 还报 `Array resource ID #0x01070066`（= `android:array/preloaded_drawables`）。
- **这两个 id 在 `framework-res.apk` 里确实存在**（自写 arsc 解析器证明）→ 不是资源缺，是表没挂上。
- 去掉 wrap 后 launcher 全流程正常、无任何蓝牙 NPE。**这直接推翻了"C2 诊断：蓝牙 NPE 导致桌面不渲染"的旧结论。**
- 正确放宽超时的做法：不要用 wrap（本镜像 `/data` 已解锁后 `am start` 实际能起来；必要时改 ActivityManager 超时或直接由 init 拉起）。

### 3.6 镜像自身的资源表被随机化（固件层面的坑）
- 现象：Humax/系统 APK 的 `resources.arsc` 里每个 `RES_TABLE_TYPE` 的 64 字节 `ResTable_config` 全是随机字节（framework-res 3871/3871、SystemUI 625/625、Settings 522/522…），只有第三方预置 APK 正常。
- 后果：stock `libandroidfw.so` 的 `ResTable_config::match()` 必然拒绝这些 config，`FindEntry` 无 fallback → 所有资源查询失败。
- 修复：`/system/lib/libandroidfw.so` 偏移 `0x26f68` 4 字节 `2de9f043` → `01207047`（`movs r0,#1; bx lr`，让 match 恒真）。`patch_libandroidfw.py`，`--revert` 可回滚。

### 3.7 Mali Midgard(kbase) 最小建模要点（让 SF 不崩）
- GPU_ID2 必须是 `0x70001011`（arch7 TNOx r1p1），否则 DDK 判不兼容。
- r16p0 driver 的 JS 寄存器块是**标准布局** `0x1800 + js*0x80`（块内 `COMMAND=0x20`、`STATUS=0x24`、`HEAD_NEXT_LO=0x40`、`COMMAND_NEXT=0x60`），驱动实际用 slot 1。
- 每 slot 有 HEAD + NEXT 两级硬件队列：`nr_done = submitted - head_active - next_busy`，同 slot 第二次 `COMMAND_NEXT=START` 必须排队，否则 done 被合并 → `Spurious interrupt on slot N`。
- 完成延迟默认 20 ms（`JS_SOFT_STOP_TICKS=1` 约 100~130 ms 就会写 SOFT_STOP，延迟过大必被迫停）；`stop` 要按真实语义置 `STOPPED/TERMINATED` 并拉 done。
- IRQ 线必须按 `RAWSTAT & MASK` 驱动，只看 rawstat 会导致 `irq 57: nobody cared` / `Disabling IRQ #57`。

### 3.8 VIOC 显示中断建模（让 `boot_completed` 能置 1）
- `tca_fb_pan_display`：写 `disp+0x50 = 0x3f`（W1C 清 6 位状态）→ 清 `priv+0xd0` → 若 `fb_var+0x54 & 0x10` 则循环等 completion（`priv+0xb8`）。
- ISR（共享 SPI 119）：读 `disp+0x50 & 0x3f`；bit3 帧完成 → 清 0x08，`priv+0xd0==0` 时置 1 + `complete()`。
- 模型：写 `0x50` 的 `0x3f` 后延迟 `TCC8031_VIOC_FRAME_DELAY_MS`（默认 10 ms，2~5 ms 会因宿主抢占出现假超时）置 `0x38` 并拉高中断。
- 结果：`tcc_setup_interrupt timed_out` 归零，125 s bootanim 正常退出，211 s 置 `sys.boot_completed=1`。

---

## 4. 工具链清单（qemu_work/）

| 脚本 | 用途 |
| --- | --- |
| `tcc8031_host.py` | `launch_qemu` / `SerialLink`（串口 shell）/ `FrameSource`（抓帧 shm）/ `wait_boot` |
| `tcc8031_e2e.py` | 一键端到端回归（boot → soak → summary JSON），含 `--fb-out/--testpattern/--soak-minutes` |
| `m33_launcher_render.py` … `m40_desktop_tap.py` | 逐轮（M33~M40）实验脚本，模板相同：boot → 设/清属性 → am start → 定时抓帧 → 落盘 logcat/SF/崩溃 |
| `install_vendor_hwc.py` | 把 `libhwc_sw.so` **等长补零**写进 vendor `lib/hw/hwcomposer.tcc803x.so`（`--check` 判断当前装的是原厂还是自写，`--restore` 回滚） |
| `patch_vendor_swui.py` | vendor `build.prop` 等长替换一行 → `ro.kernel.qemu=1` + `qemu.gles=0`（软件 UI 开关） |
| `patch_libegl_emu2.py` | `libEGL.so` 两处等长字符串改写（`qemu.glex` / `_mali.so`），让 SF 在 emulator 分支仍能初始化 |
| `patch_libandroidfw.py` | `libandroidfw.so` 的 `ResTable_config::match` 打 `movs r0,#1; bx lr` |
| `ext4_img.py` / `ext4read.py` / `read_ext4_file.py` | 镜像内 ext4 读（含分区内偏移 `OffExt4`）、extent→物理偏移映射 |
| `grab_ud.py` / `grab_ud2.py` | 从 userdata 分区直接读文件（离线取证的主力） |
| `arsc_resolve.py` | 自写 `resources.arsc` 解析：`--name` 名→id，`0x…` id→名 |
| `apk_dump_method.py` | androguard 打单个方法的 Dalvik 指令流 |
| `ramdisk_ls.py` | 解析 boot ramdisk（cpio；本镜像被 Magisk 补丁过，文件名 `.cpio.gz` 实为未压缩 cpio） |
| `hwcsw/hwc/hwc_sw2.c` | 软件合成 HWC1.4，NDK 编译：`armv7a-linux-androideabi28-clang.cmd -O2 -fPIC -shared -Iinclude -o out/libhwc_sw.so hwc_sw2.c -llog` |

---

## 5. 踩过的坑 / 死路（含误判纠正）

1. **`setprop wrap.<pkg> logwrapper` 破坏资源表**（见 3.5）——本项目最有价值的"反向教训"。
2. **把 `screencap` 当"SF 有没有画出来"的判据是错的**：screencap 走 SF 的 `captureScreen → RenderEngine(EGL/GL)`，在本机 GL 是替身，**必然全黑**（M36 实测：1920x720 PNG、distinct=1、max=0）。它只能证明 GL 路径黑，不能证明 SF/layer 黑。
3. **HWC 调试日志写 `/data/misc/hwc_sw.log` 曾长期读不到**：原厂 HWC 在跑时该文件根本不会生成（自写 HWC 才写）。看到"日志文件不存在"时，先确认**目标库到底装没装**（`install_vendor_hwc.py --check` 一行就能判）。
4. **`install_vendor_hwc.py --check` 显示 ORIGINAL** 这件事说明：镜像副本里的 vendor HWC 可能早就被还原成原厂，而实验记录里的"自写 HWC 已生效"属于另一份镜像 → **每次实验前先确认基线状态**，不要靠记忆。
5. **`sys.boot_completed` 之前就抓帧**：bootanim 退出后到 launcher 起来之间可能是纯黑，别把"这个时刻黑"当成"永远黑"（M38 就出现过 `started` 有像素、`t10` 又全黑——因为上层换窗口/清屏）。
6. **`FramebufferSurface` 有两个/三个 buffer 被 RDMA 轮流扫出**（0x40000000 / 0x40546000 / 0x40a8c000，差 0x546000），写错页等于黑屏；本机实测 yoffset 恒 0，但代码要按 yoffset 写（已实现）。
7. **`HWC_OVERLAY` 才是绕开 GL 的唯一手段**：只 claim `FRAMEBUFFER_TARGET` 不行（SF 仍需 GL 合成到 target）。
8. **`MIRROR_H` 那条"修复"是误判**：整行水平翻转会把"文字顺序"和"字形方向"绑死，永远不可能同时对。真正的镜像来自渲染侧（软件 Skia 路径下文本是正向的）；本次 M39 截图已证明文本正向可读。
9. **不要用 `-smp 2/4`**：任何组合都不能完整启动，`-smp 1` 唯一稳定。
10. **`am start` 10 s attach 超时**在 TCG 下常见；但别用 wrap 解决（见 1）。
11. **真开蓝牙 = 自杀**：`svc bluetooth enable` 会绑定 AdapterService → cypress HAL HCI 初始化阻塞 → system_server watchdog 打死 → 整机冻结（帧停、binder 报 `target dead` / `no vma`）。车机桌面不需要 BT。
12. **`settings put global bluetooth_on 1` 是空操作**（值本来就是 1）。
13. **镜像里 `services.jar` 只有 183 字节**（dex 已被剥离到 oat/vdex），想读系统服务实现要另找途径。
14. **`/system/framework/framework-res.apk` 41.9 MB、`resources.arsc` 29 MB 且 STORED 存放**：解析时别假设 DEFLATE。
15. **抓帧脚本里的 `nz` 采样会骗人**：`m3x` 脚本按每 291 字节取一个字节算非零，落在 Alpha 通道上时"RGB 全黑但 alpha=255"会报出 `nz=4751`。看内容一律以 PNG（PIL `max/distinct`）为准，或改成年 4 字节对齐的 RGB 判据。
16. **`input tap` 去遮挡有风险**：点"下一层"按钮时会把整个窗口栈带走（M40：`PREP n=1`，只剩 FB target，屏幕全黑但 launcher 进程还在）。要露出桌面优先 `am force-stop <遮挡方>` 再 `am start` 目标 Activity。

---

## 6. 一键复现"桌面真上屏"的最小步骤

```powershell
# 0) 环境：NDK r21e 在 tools/android-ndk-r21e；Python 用 scoop 的 3.x（需 PIL/numpy/capstone/pyelftools/androguard）
cd D:\study\2026-12-25-14-53-34\qemu_work

# 1) 给 launcher 的 classes.dex 打"跳过蓝牙 A2DP"的原地等长补丁（§10，最关键的一步）
python patch_launcher_inplace.py                 # -> HumaxLauncher.inplace.apk（与原件等长）
python install_vendor_launcher.py HumaxLauncher.inplace.apk
python install_vendor_launcher.py --check        # 期望 CUSTOM，diff ≈1.34 MB

# 2) 装自写软件 HWC（等长补零写 vendor）
python install_vendor_hwc.py hwcsw\hwc\out\libhwc_sw.so
python install_vendor_hwc.py --check             # 期望 CUSTOM

# 3) 打开"软件 UI"：ro.kernel.qemu=1 + qemu.gles=0，并让 libEGL 仍能初始化
python patch_vendor_swui.py
python patch_libegl_emu2.py

# 4) 一条命令跑起来（自动 boot → bringup → am start → 按帧验证桌面 → 开窗显示）
python run_vm.py --mem 2048
#    可选：--shot-first 690 --shot-path run_vm.png  定时截图退出
#          --auto-tap 340,240                      自动点一下（测 input tap）
#          --bt-enable                             顺带记录蓝牙侧状态（当前救不了 launcher）

# 5) 若改了 hwc_sw2.c，重新编译
cd hwcsw\hwc
& "D:\study\2026-12-25-14-53-34\tools\android-ndk-r21e\toolchains\llvm\prebuilt\windows-x86_64\bin\armv7a-linux-androideabi28-clang.cmd" `
  -O2 -fPIC -shared -Iinclude -o out\libhwc_sw.so hwc_sw2.c -llog
```

抓帧判读：`frame_richness ≥ 6` 且 PNG 里有 widget 文本 ⇒ 桌面真的在画；`nz=0` / `richness ≤ 2` 且 `SRCSTAT l=… crop=1920x720 nz=0/2688` ⇒ 应用 buffer 本身黑（渲染侧或进程已死）。

---

## 7. 本次收尾新增的经验（M36~M40，逐条对应证据）

| 轮次 | 做了什么 | 结论 |
| --- | --- | --- |
| M36 | 用 `screencap -p` 判别"SF 画没画" | ❌ 判据无效：两帧 PNG 均 1920x720、`distinct=1`、`max=0`。screencap 走 GL，本机 GL 是替身，必黑。**结论：要判 SF 是否产出，必须看 layer buffer 本身，而不是 screencap** |
| M37 | `--check` 发现 vendor HWC 是原厂 → 装自写 HWC 重跑 | 自写 HWC 确实被加载（logcat `hwc_sw: fb0 fix … smem_start=0x40000000 smem_len=0x2000000 line_length=7680`），`PREP/BLEND` 正常（`SRC internal fmt=0x2b bpp=4 -> eff=0x1`，`BLEND l=0 src=1920x720 fd=15 mode=1`），但 `nz` 仍 0 |
| M38 | 给 HWC 加 `PRESENT yoffset` + `SRCSTAT` 插桩（NDK 重编） | `PRESENT yoffset 0 -> 0`（三页缓冲没有 pan，写 page 0 是对的）；**`SRCSTAT l=0 f=0x1 crop=1920x720 nz=0/2688`** ⇒ 应用 layer buffer 内部全黑 ⇒ 应用压根没光栅化（hwui 走了 GL 替身） |
| M39 | 打 `ro.kernel.qemu=1 + qemu.gles=0` + libEGL 补丁 | **`FRAME early nz=16621`：整屏 100% 非黑、7751 色**，画面是车机欢迎页（"欢迎！/驾驶员1/驾驶员2/访客/同意/语言/Language/NO_LICENSE 5.2.2"）；launcher 起来后 `nz=10561`，可见 `carmainservice` 的"系统需要以下权限以提供服务"对话框，**中文正向可读，没有任何镜像** |
| M40 | 在 M39 基础上 `input tap` 点掉授权对话框 | 结果反而整屏无窗口（`PREP n=1` 只剩 FB target），launcher 进程仍活（pid 5586, state S）⇒ **tap 去遮挡不可靠**，会把整个窗口层级带走；另注意 `nz=4751` 是"RGB 全 0、alpha 满"的抽样伪影，别当成有内容 |
| M41 | 改 `am force-stop carmainservice` 硬去遮挡 + 重新 `am start` | ✅ **成功**：`started nz=10229`（对话框 + 桌面底栏同框）→ `nodlg nz=6823` → `restarted nz=2756` → `t10 nz=6823`；画面是 DN8C 桌面本体（底部 `A/C`/车图标/`OFF`/风量 `0`/座椅/除霜、左侧驾驶员头像、时钟 `--:--`、顶部 chevron 收起面板），中部 widget 区深色。`PROPS` 回读 `ro.kernel.qemu=1`、`qemu.gles=0` 确认补丁生效 |

**这一串实验固定下来的两条判据**：
1. **`SRCSTAT nz=0` ⇒ 别在合成/扫描侧浪费时间**，问题在应用渲染（GL 替身 / hwui 管线）。
2. **`ro.kernel.qemu=1 + qemu.gles=0` 是 Android 9 上"让应用用 CPU 画"的唯一开关**，配合自写 HWC 才能出真像素。

M41 的 HWC 侧旁证：`PREP d=0 n=5 overlays=4`（4 个 OVERLAY layer）+ `SRCSTAT l=1 crop=1920x90 nz=336/336`（底部状态/空调条）、`SRCSTAT l=2 crop=332x96 nz=62/75`（widget）——**launcher 的多个 layer 都带着真像素进了合成**。
（M41 的 `logcat`/`dumpsys` 落盘步骤在串口上超时了：软件渲染下单帧 40~80 ms、logcat 落盘极慢，属预期现象；证据以抓帧 PNG + `/data/misc/hwc_sw.log` 为准。）

---

## 8. 未解 / 下一步

- **授权对话框遮挡**（已解决）：`carmainservice` 首启弹权限框，桌面被盖住。结论是 **`am force-stop com.humaxdigital.automotive.carmainservice` + 重新 `am start` 目标 Activity**；`input tap` 不可靠（会把整条窗口栈带走）。
- **桌面中部 widget 区**（已解决，见 §10）：不是权限问题，是 launcher 进程被蓝牙 NPE 秒杀，压根没画到 widget。
- **蓝牙整条链**（未解）：`bluetooth_manager` 系统服务在客机里没有注册（`service check` / `dumpsys` 都是 not found），`BluetoothAdapter.getDefaultAdapter()` 恒 null；`bluelink`/`btsetting`/`btaudio`/天气卡 全部受害。下一步查 SystemServer 的 `Failure starting BluetoothService`，或绕过 Java 层直接让 adapter 非空。
- **`ro.kernel.qemu` 的来源**仍未彻底查清（内核/dtb/ramdisk/各 build.prop 里都没有设置它的地方；本文件里我们主动写了 `ro.kernel.qemu=1`，此前的取值不再重要）。
- **性能**：软件 Skia + CPU 合成，单帧 44~76 ms（`SET … took=44ms`），交互会明显迟滞；要流畅得回到 Mali 建模真渲染（工程量远大于本项目目标）。
- **触摸/交互闭环**：`input tap/swipe` 已可用（`run_vm.py` 鼠标点击 → 串口 `input tap`），坐标按 1920x720 版面换算；仍没有输入设备节点直通宿主窗口（QEMU 侧无 touchscreen chardev，`goodix-ts` probe 直接 bail）。
- **外设全空**：无 `-netdev`/`-audiodev`/USB gadget/adb；`-smp 1`（TCG 单核，boot ≈270 s、≈1 fps）。
- **文本/字形**：软件路径下文本正常；若回到 GL 路径仍需直面 §19.14 的镜像问题。

---

## 9. 一页速查（下次接手先看这张）

- 镜像：`qemu_work/system_emmc.img`；分区 LBA：system 2048、vendor 3147776、userdata 4196352、cache 5769216。
- 抓帧：`TCC8031_FB_SHM=<name>` → `FrameSource`；`nz` 先看，再存 PNG。
- 判"应用有没有画"：HWC `SRCSTAT` 行（或扫 0x40000000 起 5.4 MB 粒度的 buffer）。
- 判"桌面真的在画"：宿主 `frame_richness ≥ 6` **且** PNG 里能读出 widget 文本；只看底栏像素会被 systemui 的 StatusBar 骗（§10.1）。
- 判"HWC 装没装"：`python install_vendor_hwc.py --check`。
- 判"launcher 是不是被打过蓝牙补丁"：`python install_vendor_launcher.py --check` → `CUSTOM`，diff ≈1.34 MB。
- 判"软件 UI 开没开"：vendor `build.prop` 里有 `ro.kernel.qemu=1` / `qemu.gles=0`，且 `libEGL.so` 里有 `qemu.glex`。
- 三条不要碰的红线：不要 `setprop wrap.*`；不要指望 `svc bluetooth enable`；不要 `-smp>1`。

---

## 10. 2026-12-27：桌面完整上屏（含 widget 区）——launcher 蓝牙 NPE 的根治

这一节把前面所有"桌面到底有没有画"的疑问一次性收口，也纠正了两个长期误判。

### 10.1 误判纠正：那条"桌面底栏"不是 launcher 画的

四条独立证据：

1. `service check bluetooth_manager` → `Service bluetooth_manager: not found`；`dumpsys bluetooth_manager` → `Can't find service`。
2. t=600 s `ps -A | grep dn8cl` 无输出（launcher 进程不存在），画面底栏却还在。
3. crash buffer 里反复是 `com.humaxdigital.automotive.systemui.SystemUIService.onCreate` →
   `statusbar.StatusBar.onCreate(StatusBar.java:105)` → `ActivityMonitor.updateTopActivity` NPE。
4. HWC 日志 `PREP d=0 n=2`：`L0 crop=0,0,1920,90 fr=0,630,1920,720` 且 `SRCSTAT l=0 crop=1920x90 nz=336/336`
   （底栏有像素）；`L1 crop=0,0,1920,720` 且 `SRCSTAT l=1 crop=1920x720 nz=0/2688`（launcher 全屏窗口全黑）。

⇒ 底栏（A/C、车、OFF、风量 0、座椅、除霜、头像、时钟）属于 **systemui 的 StatusBar**；
launcher 的窗口自始至终是黑的。**"widget 区深色 = 权限被拒"的结论作废。**

### 10.2 真因：null BluetoothAdapter → HomeApplication 秒崩 → 进程被 AM 反复重拉

```
java.lang.RuntimeException: Unable to create application ...dn8clauncher.HomeApplication:
  NullPointerException: Attempt to invoke virtual method
  'boolean android.bluetooth.BluetoothAdapter.getProfileProxy(...)' on a null object reference
  at HomeApplication.checkAndConnectBluetoothA2DPSink(HomeApplication.java:395)
  at HomeApplication.onCreate(HomeApplication.java:89)
```

- 每 5~7 s 死一次（`am_proc_died`），最后 `am_kill ... -10000 start timeout`；
  Application 创建失败 ⇒ Activity 进不到 onCreate ⇒ 窗口无 buffer ⇒ 桌面永远黑。
- adapter 为 null 的根因：客机里 **`bluetooth_manager` 系统服务没注册**，`getDefaultAdapter()` 只能返回 null。
  同因受害：`bluelink`、`btsetting`、`btaudio`、`car.dialer`（天气卡的"需开通 Blue Link 服务"）。**说明**：本副本里 `system/lib/libbluetooth.so` 的 `hci_timeout_abort` 原本还是 `80 b5`（补丁丢了），
已用 `patch_bluetooth_hci.py` 打回 `70 47`；但实测打不打都不影响 launcher——缺的是 Java 层服务，不是 native HCI 存活。
`svc bluetooth enable`、`settings put global bluetooth_on 1` 均无效。

### 10.3 破解：APK 内原地等长替换 classes.dex（保住原签名）

重打包换签名会让 PackageManager 丢掉 launcher 的组件（历史 m8r 已证），所以只能原地改：

1. **精确补回原 csize（1347579 B）**：`Z_SYNC_FLUSH` 之后字节对齐，可追加任意多个**空 stored block**
   （`00 00 00 ff ff`，5 字节、无输出），最后 `01 00 00 ff ff` 收尾。只改 payload + 本地头 CRC(+14) + 中央目录 CRC(+16)，
   APK 大小、条目 offset、`META-INF/*` 全不动。
   - 坑：带 1 字节载荷的 stored block（6 字节）会多吐 1 个 0x00，解压结果变 `dex + 若干 0`。**只能用空块。**
2. **dex header 校验写入顺序**：`signature = sha1(dex[32:])`，`checksum = adler32(dex[12:])`；
   必须**先写回 signature 再算 checksum**，否则 ART 报 `Failure to verify dex file`。
3. **`code_item.insns_size` 不能改小**：23 → 1 会让该 code_item 少 44 字节，其后所有 code_item 错位，
   ART 报 `ins_size (14d) > registers_size (1d)`。正确做法：**insns_size 保持 23，首条 `return-void`(0x000e)，
   其余 22 个码元填 `nop`(0x0000)**。
   定位方法：`dex_methods.py <dex> 1bc5a8` → `HomeApplication;->checkAndConnectBluetoothA2DPSink()V`。

工具链：`patch_launcher_inplace.py` → `HumaxLauncher.inplace.apk`（9047456 B，与原件等长）
→ `install_vendor_launcher.py HumaxLauncher.inplace.apk`。

### 10.4 结果：完整 DN8C 桌面稳定上屏（2 GB 内存就够）

- `python run_vm.py --mem 2048`：t≈390 s `ensure-desktop attempt 1: richness=106`（一次成功）；
  t=690 s 抓图仍完整（`run_vm_ip4.png`、`probe_ip4.png`，richness 198）。
- 画面：三块 widget ——「百度地图汽车版」入口卡、「FM1 87.5」收音机卡（带实时音频频谱）、
  「天气 · 需开通 Blue Link 服务」；下方页码点；底部空调状态条 + 驾驶员头像 + 时钟 `--:--`。中文正向。
- t=600 s `ps -A | grep dn8cl` → `system 3188 ... S com.humaxdigital.automotive.dn8clauncher`，存活 200 s+，
  且该轮 crash buffer 已无 dn8cl 条目。
- **内存不是瓶颈**：2 GB 下稳定 11 分钟无僵死；先前 2 GB/3 GB 的"launcher 消失 + 纯黑"全是本节 NPE 的假象。
  3 GB（`main_3g.dtb` + `-m 3072`，客机 `MemTotal 2234592 kB`）仍可用但没必要。

### 10.5 现在还差什么（真·"当车机用"）

1. **蓝牙整链**：先让 `bluetooth_manager` 在 SystemServer 里注册（查 `Failure starting BluetoothService` /
   `FEATURE_BLUETOOTH` 判定），再给 HCI 一个假响应；否则 bluelink/btsetting/btaudio/天气卡永远崩或降级。
2. **输入**：只有宿主鼠标 → 串口 `input tap`；QEMU 侧无 touchscreen chardev（`goodix-ts` probe 直接 bail）。
3. **外设**：无 netdev / audiodev / USB gadget / adb；`-smp 1`（TCG 单核，boot ≈270 s、≈1 fps）。
4. **工程化**：5 个等长补丁脚本仍各自为政，建议合成一个幂等 `apply_all_patches.py --check/--apply`。

### 10.6 点击 → `input tap` 转发闭环实测通过（`run_vm_tap2.png`）

- 新增 `--tap-at SEC`（`tcc8031_host.py` / `run_vm.py` 同步），可把 `--auto-tap` 推迟到桌面就绪之后，
  走的是和真实鼠标点击完全相同的 `do_tap()` 路径（pygame `MOUSEBUTTONDOWN` → `cmd_q("tap")` →
  `TouchSender.tap()` + 串口 `input tap gx gy`）。
- 实测：`python run_vm.py --mem 2048 --auto-tap 960,300 --tap-at 470 --shot-first 560
  --shot-path run_vm_tap2.png --death-check 500 --late-cmd "ps -A | grep dn8cl"`。
  t=470 点在收音机卡中心（960,300）→ t=560 抓图：**客机真的进了 FM 收音机详情页**
  （左侧 P1 87.9 / P2 88.1 / P3 98.1 预设表、中间 87.5 MHz 大表盘、`扫描`/`自动选台`、右上 `菜单` 与返回箭头、
  底部空调状态条仍在）。`post-tap frame richness=189`，没有塌成纯色，自愈没有被触发。
- 自愈路径本身早在 `run_vm3g_out.txt` 里真跑过一次：连点 (531,491)(523,480)(474,479) 后
  `post-tap frame richness=2` → 打印 `blank after tap -> restarting desktop` → 发 `am start .../.HomeActivity`
  → `-> ok`。即"点崩了就自己把桌面拉回来"这条链路是通的（那次因 launcher 还在 NPE 崩溃期，画面没回来）。
- **判据**：点完 2.5 s 读最新帧，`richness < 6` 判为栈塌，自动 `am start` 一次（10 s 内不重复自愈）。

### 10.7 一个待解释的观察：帧推送会间歇性停住

- 本次 t=439~500 s 之间 `pushes` 完全不涨（seq 卡在 738），t=501 s 之后又恢复 1 fps。
  期间串口没报错、QEMU 没退出、PNG 里画面正常（`richness=189`）。
- 现象特征：**像是"画面静止不动就不推帧"**，一有串口交互/画面变化才继续推。
  不影响判读（我们判内容一律以 PNG/`richness` 为准），但会让"帧数不动"看起来像死机——
  下一轮若把"帧数不涨"当死机判据会误判。暂记未解。

## 11. 2026-12-27 第二轮：内存提到 3.5 GiB（4 GiB 被 dtb 卡住）+ `-smp 2` 攻坚到「CPU1 已起、卡 IRQ 风暴」

### 11.1 4 GiB 为什么不成立，最后怎么落到 3.5 GiB

- dtb 里 `memory@20000000` 与根节点都是 `#address-cells=1 / #size-cells=1`（32 位单 cell），
  `reg = <0x20000000 0x80000000>`。base 0x20000000 + size 想表达 4 GiB（0x1_0000_0000）
  需要 33 位，单 cell 装不下；32 位物理地址上限决定最大只能 `0xE0000000`，即 3.5 GiB 正好顶到 0xFFFFFFFF。
  真要 4 GiB 得把 root / cpus / memory / reserved-memory 等几十个节点的 cells 全改 2/2、重排 struct block
  并改 fdt header 的 off_struct/off_str/totalsize，且这颗 32 位非 LPAE 内核还有 4 GiB 地址墙 —— 收益近乎为零。
- QEMU 侧原来把 `TCC8031_RAM_SIZE (2*GiB)` 硬编码在三处（mali_guest_read 越界判断、ramdump 循环、dump 边界），
  `-m` 超过 2 GB 时这些判断会静默拒绝访问。已改成 `static uint64_t tcc8031_ram_size`，
  在 `tcc8031_init` 里赋 `machine->ram_size`，三处全部改用该变量（`patch_qemu_ramsize.py`）。
- dtb 生成脚本参数化：`python dtb_3g.py --size-mb 3584 --dst ..\.workbuddy\main_3584.dtb`
  （字节验证：偏移 0x180 处 `20 00 00 00 e0 00 00 00`）。
- 实测：`-m 3584` + `main_3584.dtb` → `MemTotal: 2754272 kB`（≈2.63 GiB）、`MemAvailable: 2059668 kB`，
  `ps` 里 zygote / system_server / webview_zygote / dn8clauncher 全在，`ensure-desktop richness=166`，
  截图 `run_vm_3584b.png` 桌面 widget 真上屏。2 GiB 时 MemTotal≈1.1 GiB，3 GiB 时 2234592 kB，线性对得上。
- **结论口径**：加内存只加容量不加算力，不会让模拟变快（瓶颈是 TCG 单核解释执行，≈1 fps、单帧 44~76 ms）；
  3.5 GiB 是这套 32 位 dtb 的天花板，够跑多开 App，不必再追 4 GiB。
- 待解释：同一 3.5 GiB 配置更早一轮跑出纯黑（`run_vm_3584.png`，richness=2），
  疑为 boot 更慢导致 620 s 时桌面未就绪的偶发，未复现。

### 11.2 `-smp 2` 的三层障碍，前两层已拆开

1. **入口**：`tcc8031_host.py` 增加 `--smp`（`launch_qemu(..., smp=1)` → `-smp N`），`run_vm.py` 透传。
2. **PSCI 把 AArch32 的 secondary 放进了 HYP**：`target\arm\tcg\psci.c` 的 CPU_ON 分支里
   `target_el = arm_feature(env, ARM_FEATURE_EL2) ? 2 : 1`，cortex-a15 有 EL2，于是 CPU1 从 HYP 起步，
   而 ARM32 Linux 的 `secondary_startup` 假定 SVC，结果就是历史上那句 `CPU1: failed to boot: -22`（其实是别的原因才是 -22）
   或起不来。加补丁 `if (!is_a64(env)) { target_el = 1; target_aarch64 = false; }` 后，
   `TCC8031_PSCI_DEBUG=1` 打印变成 `[psci] CPU_ON mpidr=0x1 entry=0x20201940 target_el=1 aa64=0 -> 0`，
   **CPU1 真的被拉起来了**（`0x2/0x3 -> -2` 是 CPU 不存在，属正常噪音）。
3. **仍未通：CPU1 起来后陷进 IRQ 活锁**。`-d int,guest_errors` 的 1.2 MB trace 尾部是对 CPU 1 无限重复的
   `Taking exception 5 [IRQ] on CPU 1 / from EL1 to EL1 / Exception return from AArch32 irq to svc PC 0xc0bfc2a0`，
   客机 boot 停在 guest ≈1.74 s（`ohci-mux startup error -75` 之后），宿主 `frames=0`。

### 11.3 定位手段：给 GIC 加 ACK 打印（本轮最有用的一招）

- 在 `hw/intc/arm_gic.c::gic_acknowledge_irq` 里加 `getenv("TCC8031_GIC_DEBUG")` 门控打印
  `[gic] ACK cpu=<n> irq=<intid>`（前 200 条），重编译后跑 `-smp 2`：
  得到 `[gic] ACK cpu=1 irq=2` / `irq=1023` / `irq=30` 交替重复。
- 解读：**INTID 30 = 非安全物理定时器 PPI（ARCH_TIMER_NS_EL1_IRQ）**，**2 = SGI 2（Linux IPI）**，
  **1023 = spurious**。"ACK 真中断 → 立刻 ACK 1023"交替，说明 CPU1 的 IRQ 线一直高但 GIC 报无 pending，
  CPU1 在「读 IAR → 返回 → 再被打断」的空转里出不来，中断处理程序吞掉了被中断的那条指令。
- 交叉验证：用 `TCC8031_NO_TIMER_PPI1=1`（`tcc8031_connect_ppis` 里对 `i>0` 跳过 4 个 generic timer PPI 的接线）
  再跑，**INTID 30 消失、风暴转移到 SGI 2** —— 证明 30 确实是 CPU1 的定时器 PPI，
  但风暴不是定时器独有的，CPU1 侧的中断投递/EOI 通路本身有问题。
- 已核对过的地方（都正确，不必再查）：GIC 用 `num-irq = 256 + 32` 创建；PPI 扁平线号布局是
  `[0..255] SPI / [256..287] CPU0 PPI / [288..319] CPU1 PPI`，`intidbase = 256 + i*32` 与之一致；
  `sysbus_connect_irq(gicbusdev, i / i+smp / i+2*smp / i+3*smp)` 的 IRQ/FIQ/VIRQ/VFIQ 分组顺序也对。
- 下一个怀疑点（未验证）：CPU1 访问 GICC 时的 `MemTxAttrs.requester_id` 归属，若被当成 CPU0，
  就会出现"ACK 到的是别人的中断 / 自己的 IAR 永远 spurious"。验证办法是在 ACK 打印里同时输出
  `attrs.requester_id`，两者不一致即坐实。

### 11.4 方法论沉淀（可复用）

- **改 QEMU 行为必须先搞清 build 的 source 指向**：`D:\study\...\qemu-src\build` 的 meson 里 source 写的是
  `C:\Users\Aipi\WorkBuddy\2026-12-25-14-53-34\qemu-src`，所以**改 C:\ 那棵树再编译，然后把 exe 拷回 D:\**，
  改 D:\ 的源码不会进二进制（本轮第一次就差点被这个骗过去）。
- **ninja 必须带 MSYS2 PATH**：`$env:PATH="C:\msys64\ucrt64\bin;C:\msys64\usr\bin;"+$env:PATH`，
  否则 `FAILED: [code=1]` 且无任何诊断输出（cc.EXE 缺 DLL）。增量一改一编约 1 分钟。
- **`Start-Process -ArgumentList` 会拆坏含空格的 `-append`**（报 `rootwait: Could not open`），
  要用 `.bat` + `cmd /c` 跑 QEMU（`run_smp2_dbg.bat`、`run_smp2_notimer.bat`）。
- **运行中的 exe 被锁**：`Copy-Item` 覆盖前先杀 `qemu-system-arm.exe`，否则"正由另一进程使用"。
- **源码补丁一律走脚本**（`patch_qemu_ramsize.py` / `patch_psci_debug.py` / `patch_psci_el1.py` /
  `patch_gic_debug.py` / `patch_no_timer_ppi1.py`）：字节级 diff + 命中数断言，重跑可复现，
  避免手改两棵树漂移。副作用是这些调试打印默认关闭（env 门控），不影响正常跑。

### 11.5 `-smp 2` 追到真正的卡点：双核停在同一处自旋（推翻"IRQ 风暴"的说法）

- **先纠正一个观察偏差**：`-d int` 全量 trace 会把客机拖慢 30~40 倍，所以"卡在 guest 1.7 s"有一半是量测假象。
  但去掉 trace 直跑 240 s，串口仍停在 `1.837 s`，且 **`CPU1: Booted secondary processor` 从未打印** —— 死锁是真的。
- **PSCI 已彻底修好**：`-cpu cortex-a15` 与 `-cpu cortex-a7` 都打印
  `[psci] CPU_ON mpidr=0x1 entry=0x20201940 target_el=1 aa64=0 -> 0`，与 EL2/HYP 那层修补无关了（a7 没有 EL2 也一样起）。
- **GIC 三处取证（ACK / SET / IAR）** 分布：`ACK(0,1023)=158`、`ACK(0,2)=109`、`ACK(0,30)=52`、
  `ACK(1,1023)=40`、`ACK(1,30)=34`、`ACK(1,2)=5`。CPU1 真的在读 IAR、真的在 ACK timer PPI 30 与 IPI SGI 2，
  **CPU 归属是对的**——之前怀疑的 `attrs.requester_id` 是红鲱鱼（这版 QEMU 的 CPU MMIO 访问不填 requester_id，
  GIC 回落到 current_cpu，所以打印里 requester 恒为 0 但 cpu=1 依然正确）。
- **"IRQ 风暴"也是误判**：`-smp 1` 基线 trace 里同一段 boot，CPU0 有 **343,029 次 IRQ 异常**、串口一路走到 74 s，
  说明这颗内核中断密度本来就高（TCG 下更明显），不是 SMP 特有故障。
- **真正的卡点（关键证据）**：在 `target/arm/cpu.c::arm_cpu_set_irq` 里加"IRQ 线升高时打印 CPU 与 PC"（`TCC8031_IRQLINE_DEBUG`）：
  - CPU1 被打断时的 PC：`0xc021cbc8`(37 次)、`0xc027ffc0`、`0xc0280100`、`0xc02014c4`、`0xc0bfc910`；
  - CPU0 的主 PC：`0xc021cbc8`(**40 次**) —— 两个核都堆在同一个地址。
  即 CPU1 起来后执行了一段内核代码，随后与 CPU0 **卡在同一处自旋/等锁**，串口停住、`Brought up 2 CPUs` 永不到来。
- **下一步（明确、可执行）**：工程里没有 `vmlinux`/`System.map`，需要从 `.workbuddy\main_zImage` 解压出内核映像并解析内嵌
  kallsyms，把 `0xc021cbc8` 翻成符号（大概率是某个 spinlock/wait 的 `cpu_relax` 循环），再决定是补 QEMU 侧的
  L2/SCU/errata 行为还是换 dtb 的 `enable-method`。
- 取证脚本：`run_smp2_dbg.bat`（带 `-d int`）、`run_smp2_plain.bat`（无 trace 长时间跑）、`run_smp1_dbg.bat`（基线）、
  `run_smp2_a7.bat`（换 CPU 型号）、`ana_gic.py` / `ana_smp2.py`（统计 ACK 与异常分布）。
  三个调试开关全默认关闭：`TCC8031_PSCI_DEBUG`、`TCC8031_GIC_DEBUG`、`TCC8031_IRQLINE_DEBUG`。

### 11.6 真因坐实（推翻 11.5 的"双核死锁"）：`-smp 2` 下 USB mux 驱动 `hcd == NULL` 自锁

11.5 的结论**是错的**，错在"两个核都卡在同一处自旋"。用 QEMU monitor 抓双核现场后看到的是两件完全不同的事：

- **CPU1 根本没死锁，它已经起来了并在 idle**：`0xc021cbc0` 的字节是 `dsb; wfi; bx lr`（就是 `arch/arm/mm/proc-v7.S`
  的 `cpu_v7_do_idle`），采样 PC 落在 `0xc021cbc8`（`bx lr`）只是因为 WFI 被立刻唤醒、马上返回调用者。
  之前把它当"自旋点"是因为 `arm_cpu_set_irq` 里打印的是**IRQ 线升高那一刻的 PC**，而 idle 里的 WFI 最容易被 IRQ 打断。
- **CPU0 停在一个 `b .` 自死循环**：`0xc07aa030: b #0xc07aa030`，紧邻的前一条是 `bl`（打印），
  `r0` 指向 `\x1b[1;31m[%s:%d](%s)` 这个红字格式串，字面量里是函数名 `tcc_mux_hcd_create_pdev`、行号 `0x3ab`(=939)。
- **拿到原话**：`-monitor tcp:...` + `pmemsave 0x20000000 0x8000000` 导出 128 MB 物理内存，本地 grep 内核 printk
  环形缓冲，直接读到客机自己打的三行：
  ```
  ohci-platform ohci-mux.0: USB bus 1 deregistered
  ohci-platform: probe of ohci-mux.0 failed with error -75
  [tcc_mux_hcd_create_pdev:939](hcd == NULL)      ← 厂商 BUG 宏，打印后 for(;;)
  ```
  这是 Telechips USB 主机 mux 代码在 2 核下把 **NULL 的 hcd** 传进 `tcc_mux_hcd_create_pdev` 后触发自家断言自锁，
  **和 PSCI / GIC / 时钟 / 自旋锁都无关**。
- **为什么 `-smp 1` 不炸**：`-smp 1` 日志里连 `ohci-mux.0` 都不出现，唯一相关的一行是
  `dwc_otg 11980000.dwc_otg: failed to set the irq affinity irq 86 cpu 1 err -22`（CPU1 不存在→设亲和失败→走另一条路）。
  2 核时亲和设置成功，驱动顺着往下走，把这条 mux 建 pdev 的路径踩出来了。

**解法（已实测通过）**：把这个 USB 主机链从设备树里摘掉，其余一概不动。

```
dtc -I dtb -O dts -o qemu_work\main.dts .workbuddy\main.dtb
# 在 dwc_otg@11980000 节点里把 status = "okay" 改成 status = "disabled"
dtc -I dts -O dtb -o .workbuddy\main_nousb.dtb qemu_work\main.dts
python run_vm.py --mem 2048 --smp 2 --dtb D:\study\2026-12-25-14-53-34\.workbuddy\main_nousb.dtb
```

- 结果：`-smp 2` 串口一路走到 guest 530 s+（不再停在 1.83 s），CPU1 采样到 `psr=...0030`（**user 模式**）的 PC，
  说明 CPU1 真的在跑用户进程、参与调度（SMP 成立）。
- 代价：USB 主机功能没了（本来也是坏的：`tcc-ehci ... -110`、`tcc-ohci ... -75`），桌面/launcher 不受影响。
- 注意 `dtc` 的 dts→dtb 往返会让文件差几个字节（126480 → 126477），所以**改完必须重新按内存大小生成 dtb**，
  别混用旧的 `main_3g.dtb` / `main_3584.dtb`；`--dtb` 要传**绝对路径**（run_vm 里 QEMU 的工作目录不是 qemu_work，
  相对路径会报 `Couldn't open dtb file`）。

### 11.7 无符号也能定位：QEMU monitor 取证三件套（本轮最有用的一招）

`/proc/kallsyms` 因为 `kptr_restrict=2` + 无 su + SELinux 全是 0，镜像里 kallsyms 表结构的四种锚点
（`num_syms`、token_table、offsets、markers）启发式扫描 0 命中 —— 这条路性价比极低，**别再重复**。
真正好用、快到 10 倍的是让 QEMU 自己交代：

1. **开 monitor**：`-monitor tcp:127.0.0.1:4444,server,nowait`（可和 `-display none` 共存），
   Python 用 socket 发命令、`info registers -a` 抓每核 R0-R15/PSR 做 PC 直方图 —— 一眼看出谁在动、谁在自旋。
2. **读客机内存**：`x /32wx 0xc021cb80` 读的是**虚拟**地址（按当前 CPU 的 MMU 走）；
   `xp` 是**物理**地址，用错会得到 `Cannot access memory`。这版 QEMU 没编 ARM 反汇编器，`x/Ni` 只会回
   `Asm output not supported on this arch` —— 反汇编交给离线 capstone（base `0xc0008000`）。
3. **导物理内存读 kmsg**：`pmemsave 0x20000000 0x8000000 "D:/.../ram128.bin"`，128 MB 约 1 秒内写完，
   然后 grep 内核日志环形缓冲。panic/BUG 的**明文**就在里面（本轮就是靠这招拿到 `[tcc_mux_hcd_create_pdev:939](hcd == NULL)`）。
   但环形缓冲会滚动：开机早期的 `smp: Brought up ...` 在跑了几百秒后已经被挤出，别指望翻旧账。

配套小脚本：`mon_probe.py`（发任意 monitor 命令）、`mon_hist.py`（双核 PC 直方图）、
`mon_pmemsave.py`（导物理内存）、`mon_panic.py`（抓 CPU 寄存器并 dump 其指向的字符串）、`ks_dis.py`（离线反汇编 + 找函数序言）。

### 11.8 双核长跑后整机冻住：monitor 单客户端陷阱 + 常驻取证守护

**现象**：`-smp 2`（2 GiB + 关 `dwc_otg`）能正常开机进桌面、客机自报 2 核，但跑十几到四十分钟后整机停摆：
窗口停在最后一帧、点击没反应、QEMU 进程还活着但 CPU 增量 0.00 s / 5 s，`frames/seq` 不再增长。

**先排掉的两个误判**：

1. **"点击没反应"不是点击转发坏了**。日志里有成串 `[host] tap frame ...`，画面上也出现过点击后
   `richness 166→198` 的变化 —— 主机侧收到并转发了，是客机整体不再消费输入。
2. **"两个 vCPU 都停在 `0xc021cbc8`"不等于冻结**。实测**健康空闲**的双核实例，40 次采样里 36 次都是
   `0:c021cbc8 1:c021cbc8`（`0xc021cbc0 = dsb; wfi; bx lr`，即 `cpu_v7_do_idle`，采样落在 `bx lr` 上）。
   判冻结必须同时看：帧序号是否推进（`frames/seq` 卡住）+ QEMU 进程 CPU 时间是否还在涨。
   只看 WFI 会把正常空闲当成死机。

**monitor 的坑（本轮踩到，代价是第二次冻结的现场全丢）**：`-monitor tcp:...,server,nowait` **只服务第一个客户端**。
客户端一断开，端口就不再接受新连接（再连直接 `ConnectionRefusedError`），现场再也捞不回来。
第一次冻结时抓现场用的 `mon_hist.py` 连上一次就关了，等第二次要抓时已经连不进去。

**解法：常驻守护 `mon_daemon.py`**，开机就接上并一直握着这条 socket：

```bat
set TCC8031_MONITOR_PORT=4448
:: 起 QEMU 后 20~30 s 再起守护
python mon_daemon.py 4448 mon_cmd4.txt mon_out4.txt mon_trace4.txt D:\...\qemu_work\ram_freeze4.bin
```

- 每 4 s 采一次 `info registers -a`，把双核 PC 写成 `时间戳 0:xxxx 1:xxxx` 追加到 trace，冻没冻一眼可判；
- 连续 12 次 PC 完全相同就自动 dump 全寄存器 + `pmemsave 128 MB`（`dumped` 标志只做一次）；
- **外部投命令**：往 `mon_cmd4.txt` 写 monitor 命令，守护下一轮取走执行，输出追加进 `mon_out4.txt`，
  这样不用重连也能临时 `x/`、`pmemsave`、`info mtree`。

**冻结证据与推断**：两次冻结的串口末行都恰好停在 **I2C 从设备驱动**里 ——
第一次是 `tps254900_charger ... Fault Check timer`（充电器），第二次是
`goodix-ts 2-005d: Guitar reset gpio 1`（触摸；此前它已在不停 `IC working abnormally! Reset IC`）。
同时客机 launcher 进程采样从 `S` 变 `D`（不可中断睡眠）。三者拼起来指向同一条链：
**某次 I2C 传输的完成中断没来 → 客户端驱动线程卡在 `D` 态 → 全系统没有可运行线程（两个核都 WFI、QEMU CPU 增量 0）**。
注意这只解释"为什么冻"，还没证明是哪一侧（TCC I2C 控制器模型 / 中断路由 / 双核竞争寄存器）漏了中断，需要等常驻守护抓到冻结现场再定。

**关触摸实验（已做，不采信）**：`dtb_variant.py --no-touch` 把 `ga657x@5d`（`compatible = "goodix,ga657x"`、
`reg = <0x5d>`）的 `status` 改成 `disabled`，生成 `.workbuddy\main_smp2_nt.dtb`。效果：客机侧 goodix 刷屏彻底消失
（对照：上一跑同期已有两万多行），但这次开机 `sys.boot_completed` 迟迟不为 1、画面持续全黑
（`probe_frame.py` richness=1，帧序号仍在 1 fps 涨）、双核 90% 采样都在 WFI ——
说明"摘掉触摸"既没验证到冻结是否消失，还引入了新变量（多半是触摸节点里挂的 `lcd_enable`/`lcd_bl_en` 等面板 GPIO 随之没人拉高）。
结论：**保留触摸节点，冻结走取证路线**；`dtb_variant.py` 留作后续做设备树开关实验的通用工具（`--no-touch`、`--size-mb`）。

**`dtb_variant.py` 做的事**：从 `main.dts` 派生 dtb —— 改 memory 节点 `reg` 的 size cell（上限 `0xE0000000` = 3.5 GiB），
按 `compatible` 字符串定位节点并改 `status`（没有 `status` 就插在 `reg` 后面），最后走 `dtc -I dts -O dtb` 重编。
写成"改 dts 文本再重编"而不是 dtb 二进制补丁，是因为 dts↔dtb 往返会差 3 字节、并且直接改 size cell 容易出现对齐坑。

### 11.9 冻结根因坐实：`pl011` 阻塞写占着 BQL 自锁（gdb 抓栈一击命中）

前面 11.8 还只是"疑似 I2C 驱动卡死"，这一轮用 **gdb 附加到卡住的 QEMU 进程** 直接读到了全部线程栈，
根因和 I2C 无关：

```
Thread "CPU 0/TCG":  SleepEx
  ← qemu_chr_write_buffer(write_all=true)      ../chardev/char.c:161
  ← qemu_chr_fe_write_all                      ../chardev/char-fe.c:52
  ← pl011_write_txdata                          ../hw/char/pl011.c:257
  ← pl011_write → memory_region_write_accessor  ← 客机一次 MMIO 写
Thread "main":  qemu_mutex_lock_impl(bql)  ← os_host_main_loop_wait  main-loop.c:563
Thread "CPU 1/TCG":  qemu_mutex_lock_impl(bql)  ← cpsr_write_eret
```

链条：**vCPU0 在串口 TX 里死等"后端能收下这个字节"，而它正握着 BQL；能排空 chardev 缓冲的主循环
（iothread）又在等 BQL** —— 教科书式的自锁。表现就是：窗口只剩最后一帧、点击全无反应、
`frames/seq` 不动、QEMU 进程 CPU 增量 0、monitor 发命令毫无回显（主循环拿不到 BQL）。
`pl011.c` 里 QEMU 官方就留了注释 `XXX this blocks entire thread`，我们这版一直没改。

**修法（已编译并部署）**：把 `hw/char/pl011.c` 的 TX 改成非阻塞、拿不下就丢字符：

```c
if (qemu_chr_fe_write(&s->chr, &data, 1) != 1) {
    /* backend busy/disconnected: drop the character */
}
```

控制台输出本来就是 best-effort，丢几个字符远好于整机锁死。改的是
`C:\Users\Aipi\WorkBuddy\2026-12-25-14-53-34\qemu-src`（meson 的 source 目录），
`ninja qemu-system-arm.exe` 只重编 pl011.c + 链接，几秒完成，再拷回 `D:\study\...\qemu-src\build\`。

**配套的主机侧修（同样重要）**：`SerialLink.send()` 原来用 `sendall()` 发 `input tap`，
而 socket 是 non-blocking 的 —— 一旦发不全就抛 `BlockingIOError`（`OSError` 子类），被 `except OSError`
顺手 `self.sock = None`，命令**静默丢掉**。这就是"点了没反应"的另一半：某次冻结前的串口日志里
`input tap` 出现 **0 次**，说明主机发出去的点击一条都没进客机。现在改为按 1 s 截止时间重试、
失败打印 `serial send timeout/failed`，并在 `pump()` 里检测到客机回显 `input tap` 就打印
`[host] tap echoed by guest`，点击到底有没有进客机一眼可辨。

**怎么取证（可复用的命令）**：

```powershell
& "C:\msys64\ucrt64\bin\gdb.exe" -p <qemu_pid> -batch -ex "set pagination off" `
   -ex "thread apply all bt" 2>&1 | Out-File gdb_bt.txt
```

前提是 exe 带符号（我们这版是 debugoptimized，`bt` 直接给出函数名+行号）。
注意 `Get-Process qemu-system-arm` 有时查不到进程（老问题），用
`Get-CimInstance Win32_Process -Filter "Name like '%qemu%'"` 拿 pid。

## 12. 2026-12-28：充电器故障循环的根治（tps254900 是 GPIO 设备，不是 I2C）

**症状**：客机 dmesg 里 charger detect fault Condition. 后每 100 ms 一条 Fault Check timer %dms elapsed.，
满 5000 ms 打 Clear timer & Power On 并把 VBUS 重新拉高，然后循环；QEMU 侧能看到 gpma pin8（power_ctrl）
每 ~1.2 s 一次 off→on 的寄存器写。桌面因此长期被这类无谓的驱动轮询和重协商拖累。

**关键认知修正**：/tps254900 节点（compatible charger,tps254900）**没有任何 I2C 属性**，只有四个 GPIO
（ault_status_gpio=<&gpe 12>、charging_status_gpio=<&gpe 13>、power_ctrl_gpio=<&gpma 8>、ctrl1/2）。
之前把它当 I2C 从设备补模型，方向就是错的（I2C 模型本身没坏，也不是卡顿根因）。

**驱动判据（从 kernel_full.elf 反汇编读到）**：线程  xc0806d44 每 100 ms 读一次 FAULT#，cmp r3,#0; beq
→ **FAULT# 是 active-low，读到 0 就判定故障**。而 pinctrl 的 gpiod_get_value 实现是
(base[0] >> pin) & 1，gpe 区的 base 就是 offset 0x100 —— 一片"读回 0"的寄存器等于永久谎报充电器故障。

**修法（已编译部署，写死在模型里）**：hw/arm/tcc8031.c 的 pinctrl 段：
- gpe 区 offset 0x100 默认返回  x3000（pin12 FAULT# 去断言、pin13 STAT 高）；
- gpma 区（0x240..0x260）补真寄存器：+0x04 整值写、+0x08 置位、+0x0c 清零，读 +0x00/+0x04 回读锁存值，
  这样 power_ctrl 的 read-modify-write 不再是读空洞。
- 开关：TCC8031_GPIO_NO_CHARGER=1 回到旧的"全 0"，TCC8031_GPIO_IN_OFF/_VAL 可覆盖注入值，
  TCC8031_GPIO_LOG=<path> 仍可出访问 trace。

**验证（不带任何环境变量重启一次）**：cat /proc/charger/fault_status → NORMAL，
charging_status → SDP；dmesg 里 Fault 0 条、ault 10 条全是 default/failed 之类的无关行；
桌面 9.9 fps 稳定，窗口正常。
## 13. 2026-12-28：设置页打不开的根治（VcrmService 的 StatFs 崩溃）——改 /init.rc 补目录

现象：点桌面「设置」图标（或 `am start` setup HomeActivity）→ 界面闪一下退回桌面/黑屏。
根因（`logcat -b crash -d`）：`com.humaxdigital.cn7c.setup` 起 `VcrmService` 时
`initStorageInformation(VcrmService.java:1022)` 对 `/mnt/media_rw/sdcard1` 做 `StatFs`，
路径不存在 → `IllegalArgumentException: Invalid path` / `statvfs failed: ENOENT` → 进程 FATAL。
真车有 SD 卡槽，vold 会建出这个目录；模拟器只有一路 SDHCI（挂 eMMC），不会生成。

死路（不要再试）：`am start` 非 exported 的 PhoneProjectionActivity（uid 2000 被拒）；
`su`（本镜像无 su）；`pm disable-user`（缺 CHANGE_COMPONENT_ENABLED_STATE）；
shell `mkdir /mnt/media_rw/*`（父目录 0750 root:media_rw，DAC 拒绝）；靠 `dumpsys`/`pidof` 判活（本 VM 常 timeout）。

根治做法（不动文件系统元数据，只做同长度字节替换，同 patch_init_rc.py 的思路）：
`patch_sdcard1_dir.py` 把 /init.rc 里一行纯注释（`# will vary across devices in unpredictable ways...`）
原地换成 `    mkdir /mnt/media_rw/sdcard1`（尾部补空格凑等长），写回 system.img 与
system_emmc.img（system 分区 @ LB 0x800，即 1 MiB 偏移）。`--revert` 可回退（备份在 init_rc_sdcard1_backup.bin）。
（依据：/init.rc 本来就 `mkdir /mnt/media_rw 0750 root media_rw`，且该目录存在、mtime 为 1970，
说明 init 阶段 root 可写；挂载参数里 `rootwait rw`。）

验证：重启后 `/mnt/media_rw` 链接数 3（多出一个子目录）；`am start -n com.humaxdigital.cn7c.setup/
com.humaxdigital.automotive.setup.home.HomeActivity` → `ps -A | grep setup` 有常驻进程（不再崩），
设置界面正常上屏；点「连接」→「手机互联」页出现（百度CarLife / CarPlay / AndroidAuto / TingBan 互斥配置、
背景图就是那个悬浮手机）。

导航用的坐标（1920x720，`input tap`）：设置首页第二行第 4 列 ≈ (1111, 412) 是「连接」；
(893, 412) 落在「屏保画面」（会进 ScreenSaverActivity，注意别误点，它之后容易连带 VM 卡住）。

教训：这套 VM 仍会间歇冻结（fps=0、frames 不动），与 tps254900/I2C 无关；
`uiautomator dump` 偶发 `ERROR: null root node`，重试一次通常成功；
命令通道的输出捕获在大输出/繁忙时会丢，改用「写到 /data/local/tmp 小文件再 tail -c」。