# 两张图 × 整个 CN7C 固件：CarPlay 缺口的最终归因

分析对象：CN7C.CHN.SOP.T.V1.0.220924（BHCN-T3103C，TCC8031，Android 9）
取证基准：`stage1_update.suf`、`stage3_custom.suf`、`system_emmc.img`（system @1 MiB / vendor @0x60100000）

---

## 0. 一句话结论

图一证明了"能跑 CarPlay 的那套"来自 **HUMAX 给 AVTOVAZ（LADA EnjoY Pro）做的项目 4008，引擎用的是 Cinemo 的 `wireless_carplay` 库**。
而我们这台 CN7C 里 **一个 Cinemo 库都没有**——它的 CarPlay 引擎是 HUMAX 自研 **SIMF**（6 个库，iAP2 / MFi 调用 / CarPlay 音频参数 / KeyChain / USB gadget 全在）。真正缺的是两样：**产品层 app（现在是 `testOnly` 空壳）** 和 **认证**（`/dev/i2c-3` 上的 MFi 协处理器）。

所以那份"改善版"不是"在原固件上补一层"，而是**把 LADA 的整段引擎搬进一个已 root 的重打包整机固件**。

---

## 1. 图一解读：来源 = 项目 4008 / Cinemo / 无线

| 字段 | 内容 | 能读出什么 |
|---|---|---|
| Customer | HUMAX Automotive | 交付方就是给 CN7C 做主机的那家，同一家公司、不同项目 |
| Project | AVTOVAZ | 客户是拉达 |
| Project Number | **4008** | HUMAX 内部项目号 |
| Version | 2020.10.0 | 比我们这台（2022.09）早两年 |
| Repository | `cinemo-4008-humax-avtovaz.git` | `cinemo-` 前缀 = **Cinemo GmbH** 的商业 SDK 产物，不是 HUMAX 自研 |
| Platform | `androidndk_90_ARM_humax_avtovaz_wireless_carplay` | NDK r9 / **32 位 ARM** / **无线** CarPlay |

三条可直接落地的推论：

1. **引擎供应商不同**。Cinemo 是专门给主机厂供 CarPlay / Android Auto 方案的第三方（商业授权 + 认证体系），和 CN7C 用的 Humax SIMF 是**两套完全独立的实现**。这解释了为什么两边的库名、符号、目录一个都不重合。
2. **`_wireless_carplay` 说明这是按无线编译的**，运行时需要 Wi-Fi 传输层——这一点在我们这台车上直接撞墙（见 §4-B）。
3. **`androidndk_90_ARM` 说明是 32 位 ARM**。TCC8031 是 Cortex-A7 / armv7，架构对得上，这是那 26 个库能被搬进同平台主机的**唯一技术前提**。

图上列的三个车型（Vesta N3000RV、XRAY N3000RX、Granta FL N3000RG）进一步说明：CarPlay 在 HUMAX 内部是按**项目整包交付**的，一个项目一套库。反过来说——**CN7C 这个项目根本没有订这份交付**。

---

## 2. 图二解读：分区表与阶段刷写，逐项对账

| 分区 | 图上 | 我方实测（本包） | 判定 |
|---|---|---|---|
| boot | 30 MiB，原厂占 **7.1 MB** | `stage1:boot.img` = **7,137,280 B** | ✅ 完全吻合 |
| recovery | 30 MiB，"阶段二刷的就是它" | 本包里**没有 recovery.img**；`stage2` 是 `flash_tool.exe` 28,277,760 B（PC 端工具），`stage3` 才是 recovery-OTA（update-binary + updater-script + `recovery_mcuif_svc_static` 292,892 B） | ⚠️ 流程说得通（flash_tool 在下载模式写 recovery，stage-3 再经 recovery 刷），但包内容不直接体现 |
| system | 1.5 GiB（1,610,612,736 B） | `system.img` = **1,610,612,736 B** | ✅ 一字不差 |
| vendor | 512 MiB（536,870,912 B） | `vendor.img` = **536,870,912 B** | ✅ 一字不差 |
| userdata | 剩余 | 我方模拟器自建 768 MiB | — 模拟器值，不可反推真车 |
| cache | 150 MiB | 我方模拟器自建 64 MiB（`build_emmc_gpt.py`） | ⚠️ 自建值，非真车 |
| misc | 1 MiB | 包里没有，无法核 | — |
| uboot-env | 1 MiB | 包里没有，无法核 | — |
| dtb / dtbo | 2 MiB / 8 MiB | `dtb.img` 126,480 / `dtbo.img` 2,285,740 / `a7s_dtb.img` 20,030 | ✅ 远小于分区，放得下 |
| a7s_boot / a7s_root | 7 MiB / **22 MiB** | `a7s_boot.img` 4,517,888（4.3 MiB，放得下）；**`a7s_root.img` 30,670,848（29.25 MiB）** | ❌ 29.25 MiB 塞不进 22 MiB——物理上不可能 |
| splash | 5 MiB | `splash.img` = **5,242,880 B** | ✅ 完全吻合 |

**唯一的硬冲突是 `a7s_root`**。结论：这张分区表是**同平台、同代、但另一个项目/版本的布局**（很可能就是那台 LADA 或改善版机器），不是我们这台的 GPT。所以——

> 判断"我们这台车某个分区多大"，只能以本机 GPT / DTB 为准；图二只能当平台常识参考。

另外图二有两句话必须纠正到我们这台车上：

- "boot 装 Magisk 24.3"、"system 里有 `/system/xbin/su`（hmfw-su 1.2）"——我查了我们这套**原厂镜像：`/system/xbin/su` 不存在**，`/sbin/su` 不存在，`/system/bin/magisk` 不存在，只有 `/system/bin/toybox`（348,320 B）。
- 所以图二描述的是**已经被改造过的那台车**（system-as-root + 塞 su + Magisk），不是 CN7C 出厂态。

**这一条直接解释了"为什么别人能装、我们装不上"：他们刷的是整机重打包固件，不是侧载 APK。**

---

## 3. 三条证据合流：CN7C 到底缺哪一块

### 3.1 Cinemo 在 CN7C 里：0 命中

全盘扫 `cinemo / Cinemo / CINEMO / AVTOVAZ / avtovaz / LADA / Vesta / Granta / XRAY`（system 与 vendor 全部文件，上限 64 MB）：

- **Cinemo / AVTOVAZ / LADA 系列关键词：system、vendor 双双 0 命中。**
- `4008 / enjoy / Granta / Vesta` 有几个命中，逐个看过全是二进制巧合（`boot-bouncycastle.art`、`VeraMonoMCC_16.bdf`、APK 里的英文单词 enjoy 等），与项目号无关。
- `vendor/lib` 63 个 `.so` 中，唯一与 CarPlay 相关的是 `libsimfapple.so`；`system/lib` 436 个 `.so` 中**没有任何 cinemo / airplay / mfi 命名的库**。

→ **结论：CN7C 项目没有采购、也没有交付 Cinemo。**

### 3.2 反过来：CN7C 自带的 SIMF 引擎其实是"齐的"

这是本轮新捞出来的字符串证据（都在 vendor/lib 里）：

| 库 | 大小 | 已证实的 CarPlay 能力 |
|---|---|---|
| `libsimfapple.so` | 154,152 | `SimfAppleAuth::openAuthDevice("/dev/i2c-3")`、`_controlAuthentication(CoProc_Control)`、37 条 `kIAP2Msg*`、**`kIAP2MsgWirelessCarPlayUpdate`**、`ADMETA_METANAME_IAP_SUPPORTS_CARPLAY`、`eap_app_supports_carplay`、`AccessoryWiFiConfigurationInformation` / `RequestWiFiInformation` |
| `libsimfsdk.so` | 336,832 | 整套 `ADMETA_CARPLAY_AUDIO_*`（输入/输出格式、延迟微秒、`STREAMTYPE_MAINAUDIO/ALTAUDIO/ALERT/SCREEN`、`AUDIO_TYPE_*`）、整套 `ADMETA_METANAME_ANDROIDAUTO_*`（client cert、wifi bssid、driver position…）、**`ADMETA_OPTION_CARPLAY_WIFI_TRANSPORT_NAME`** |
| `libsimfengine.so` | 205,060 | `/run/media/rw/carplay/Library/KeyChains`（CarPlay 钥匙串落点）、`ADMETA_METANAME_VFS_USB_CARPLAY_SUPPORTED`、`SimfVFS::IsCarPlayDevice()`、`USB_REMOVE Carplay Device` |
| `libsimfhal.so` | 62,116 | `sys.usb.config set value(carplay)`、`?enable_carplay=0`、`Carplay detected` |
| `libsimfplugin.so` | 53,088 | `Java_com_humaxdigital_automotive_phoneprojection_PhoneProjectionJNI_*`（AdmetaConfig、AdmetaIAPAttributes、AdmetaIAPPowerUpdate…）；是 `/vendor/etc/public.libraries.txt` 的**唯一一行** |
| `libsimfmedia.so` | 108,924 | 媒体/解码通路 |

叠加 `init.tcc803x.usb.rc` 里已经建好的 `accessory.gs2`、`audio_source.gs3`、`midi.gs5`、`iap2.usb0`、`iap2_ext_acc.usb0`、`ncm.usb0`、`uac2.usb0`，以及 `on property:sys.usb.config=carplay` → `iap_ncm` + `carplay_connect` → `ifup ncm0`：

> **iAP2、MFi 认证调用、CarPlay 音频参数、无线 transport 参数位、USB gadget 通路、JNI 桥，全部存在。** 引擎在、壳不在。

### 3.3 壳：`CarPlay.apk` 是空壳，但接口契约是完整的

`/system/app/CarPlay/CarPlay.apk` = 37,480 B，`classes.dex` 只有 156 B，manifest 里 `testOnly="true"`。但把它解出来的 manifest 长得非常"完整"：

- 包名 `com.humaxdigital.carplay`，`sharedUserId="android.uid.system"`，versionCode 44 / 0.44；
- `CarPlayActivity` + `ProjectedEnabledActivity` / `ProjectedDisabledActivity` 两个 alias（用来开关桌面图标）；
- 四个对话框：`CarPlayFirstConnectDialog`、`CarPlayUnsupportDialog`、`CarPlayRequestConnectDialog`、`CarPlayModalDialog`；
- `CarPlayService`（`INTERACT_ACROSS_USERS`）、`CarPlayNotificationService`（通知监听，用于把手机通知投到车机）、`CarPlayCallConnectionService`（`android.telecom.ConnectionService`，车载免提通话）；
- `CarPlayBroadcastReceiver`：`BOOT_COMPLETED`、`PHONE_STATE`、`mapauto.ROUTED`、`ACTION_VR_SHOWED/DISMISS`、`ACTION_MODE_CHANGE_PHONEPROJECTION`、`GLOBAL_BUTTON` + `GLOBAL_KEYS` 元数据资源；
- 自定义权限 `com.humaxdigital.projected.database.devicelist.READ/WRITE_DATABASE`，并声明了 `protected-broadcast ACTION_MODE_CHANGE_PHONEPROJECTION`；
- 权限清单里还有 `ACCESS_WIFI_STATE` / `CHANGE_WIFI_STATE` / `LOCAL_MAC_ADDRESS`（无线 CarPlay 需要的都在）。

同时 Launcher 里预留了 `ho_btn_menu_theme_{1,2,3}_carplay_{n,d}.png`（normal / disabled 两态图标，三套主题）——桌面本来就有 CarPlay 磁贴位，只是常显 disabled。

> 归纳：**CN7C 把 CarPlay 应用该占的坑、该拿的权限、该挂的广播、该有的磁贴全都预留了，只把代码挖空。** 这是"未交付"，不是"不支持"。

---

## 4. 于是补齐有两条路，技术都能成立，性质完全不同

### 路线 A：走 SIMF（原厂同族）

不动引擎，只补产品层 + 认证。

需要三样：

1. **一个真正的 `com.humaxdigital.carplay` app**：调 `PhoneProjectionJNI` 那套接口，开 VirtualDisplay 收视频、走 audio 通路、注入触摸、处理 GLOBAL_KEYS。
2. **认证**：`libsimfapple.so` 的认证路径写死了 `openAuthDevice("/dev/i2c-3")` + `CoProc_Control`——也就是要靠车上那颗 MFi 协处理器。**这颗芯片正是我这两周在补模型的那条 I2C 上的东西**，模拟器里点不开 CarPlay，根子也在这里。
3. **库可见性**：`public.libraries.txt` 已含 `libsimfplugin.so`，app 只要走这个 JNI 桥，就不必动 linker namespace。

优点：与原固件同源，签名、权限、SELinux、UI 风格全都现成。
缺点：**没有那颗 MFi 芯片就跑不通认证**；芯片型号/固件也就成了另一个取证目标。

### 路线 B：搬 Cinemo（LADA 那条）

把 26 个库 + 对应 app/config 塞进去。需要的四件事：

1. **依赖闭包**：`readelf -d` 的 NEEDED、bionic/NDK 版本（r9 相对老，libc++_shared 之类）、以及是否依赖 Cinemo 自己的其它库。
2. **上层 app**：Cinemo 是 SDK，**光有库不会自己上屏**——通常还配一个 HUMAX 侧的 CarPlay app/config（LADA 那台车上一定有，且很可能不叫 `com.humaxdigital.carplay`）。
3. **认证材料**：Cinemo 商业方案一般随 license / 证书走。如果它是**软件认证**，那就不依赖 i2c-3 那颗芯片——这是这条路线唯一的、也是最关键的优势。
4. **系统集成**：库放 `/vendor/lib` 必须进 `public.libraries.txt` 或在同一 namespace，否则 app 加载会被 linker 直接拒；sepolicy 要放行；`sys.usb.config=carplay` / `iap_ncm` 这段我们**本来就有**，反而是最省的一环。

**一个必须提前说的坑**：图一的平台串是 `_wireless_carplay`。而我们这台车 vendor 的 `lib/net/usb/` 里只有 4 个**以太网**驱动（`asix.ko` 529,008、`mcs7830.ko` 205,012、`r8152.ko` 501,056、`ax88179_178a.ko` 273,660），`/system/etc/wifi`、`hostapd` 守护进程、任何 `wlan/cfg80211` 模块**全都没有**。所以：

- 走**无线**：只能外部补（USB 网卡 + 路由器同网段，我之前那份 Korea Projection 笔记里的思路）；
- 走**有线**：库的无线能力用不上，但 USB 通路我们现成——这是更现实的第一目标。

---

## 5. 那张表还顺手回答了另一个老问题：为什么"装 APK"永远不行

- 图二的 system 格写着 `system-as-root`、`/system/xbin/su (hmfw-su 1.2)`；我们原厂镜像里 `su` **不存在**。
- `CarPlay.apk` 要 `android.uid.system`、`testOnly`、自定义 `projected.database` 权限、`protected-broadcast`——**这类 APK 必须是平台签名的系统应用**才拿得到；侧载进 `/data` 即使能装上，签名校验、权限授予、privapp 白名单三关全过不去（我们之前实测 `adb install` 必败就是这条）。

> 结论：任何"补 CarPlay"的动作，本质都是**重打包 system.img（或 system + vendor）**，和"装个 APK"差一个量级。这也和那份改善版带 Magisk / hmfw-su 的形态完全对得上。

---

## 6. 现在能替你推进的四步（按能拿到的材料分岔）

1. **能拿到那 26 个库** → 我做符号级判定：`readelf -d` 依赖闭包、`strings` 里是否有 iAP2 / AirPlay / RAOP / mDNS / `openAuth` / 证书常量、`JNI_OnLoad` 的类名。一次性回答三个问题：**是软件认证还是要芯片？要不要 Wi-Fi？上层 app 是哪个包？**
2. **只有改善版镜像（system.img / vendor.img）** → 我直接 diff 出它比原厂多了/少了哪些文件、加了哪些属性与 rc 行、改了哪些 sepolicy、`su` 塞在哪。这就是一份"改造说明书"，照着能在自己的包上复刻。
3. **只有库、没有 app** → 我先把 SIMF 侧接口摸全（`libsimfplugin.so` 的 JNI 全表 + 参数结构），判断能否"用 SIMF 引擎 + 自己写壳"绕开 Cinemo。
4. **模拟器侧** → 把 `sys.usb.config=carplay` → `iap_ncm` 这条 gadget 通路在当前 QEMU 里跑通（挂一个假 iPhone 描述符），验证"有线接上后系统会不会拉起 CarPlay app"。这一步**不依赖认证芯片**，专门验"壳装没装对"。

---

## 7. 一句红线

Cinemo 是商业 SDK，Apple 的 CarPlay 又要 MFi 认证。把 LADA 车上的库搬到别的主机上，**技术上可行、授权上不成立**。做研究、做形态验证可以；对外交付、量产别走这条路。

---

*取证命令与原始输出：`fw_scan_report.txt`、`lit_hits.txt`、`iap2_msgs.json`；镜像读取用 `ext4read.Ext4('system_emmc.img', offset)`（system 1048576 / vendor 0x60100000）。*
