# USB 网卡无线 CarPlay 落地方案（用现有材料，不依赖 7.5）

> 目标：在这台 CN7C（TCC8031 / Android 9 / 没有 Wi-Fi 芯片、没有 hostapd）上，用 **USB 网卡 + 伊兰特优化版 CarUp** 把无线 CarPlay 跑起来，并保留空调栏共存形态。
> 前提材料：`C:\Users\Aipi\Desktop\new\CarUp7-USB无线互联伊兰特优化版.apk`（6,722,977 B，完整可用）。

---

## 一、为什么这条路成立（三条独立证据）

### 证据 1：这份 APK 自带 USB 局域网传输层（不是 7.5 才有）

我把它的 `classes.dex`（6,321,412 B）里的字符串挖出来，看到一整套"USB LAN"实现：

```
USB LAN: multiple active USB/Ethernet interfaces.
USB LAN: no active USB/Ethernet interface with an IPv4 address.
 (a kernel driver owns the dongle)
#boot: USB keys stored but no dongle
#iphone-and-dongle-on-usb-wired-wins
%(usb|rndis|ncm)[0-9]+|enx[0-9a-f]{12}          ← 接口名识别正则
Lcom/shilapi/xcertplay/transport/EthernetIpv6Codec$Ipv6FrameView;   ← 以太网帧层实现
Lcom/shilapi/xcertplay/orchestration/DongleState;
Lcom/shilapi/xcertplay/orchestration/DongleIdentity;
DONGLE_ABSENT / DONGLE_FOUND / DONGLE_OPEN / DONGLE_UP / DONGLE_ALLOWED / DONGLE_REFUSED / DONGLE_FAILED
```

注意 `#iphone-and-dongle-on-usb-wired-wins` 和 `(a kernel driver owns the dongle)` 这两句注释——**作者明确考虑过"iPhone 和网卡同时插在车上时优先走有线"以及"网卡已被内核驱动接管"这两种情况**。这就是"USB 网卡"路线的原生支持。

### 证据 2：它在 manifest 里声明了 USB 设备过滤器

`res/xml/usb_device_filter.xml`（AXML 解出来的原始值）：

| vendor-id | product-id | 含义 |
|---|---|---|
| `0x1A86` (6790) | `0x5512` (21778) | WCH 的 USB 网卡形态设备 |
| `0x05AC` (1452) | 任意 | **Apple 设备**（iPhone 本身） |

`res/xml/usb_bt_dongle_filter.xml`：

| class | subclass | protocol / vid:pid | 含义 |
|---|---|---|---|
| `0xE0` (224) | `0x01` | `0x01` | 任意 USB 蓝牙适配器 |
| `0x0A12` (2578) | `0x0001` | — | CSR 经典蓝牙棒 |

→ **网络设备 + Apple 设备 + 蓝牙棒** 三类它都主动去接，说明"用 USB 外设把 iPhone 接进来"是这份包的设计目标，不是我们硬凑。

### 证据 3：本固件内核已经把 USB 以太网驱动配齐了

`/vendor/lib/net/usb/` 实测：

| 驱动 | 大小 | 对应芯片 |
|---|---|---|
| `asix.ko` | 529,008 | AX88772 / AX88772A/B |
| `ax88179_178a.ko` | 273,660 | AX88179 / AX88179A（千兆） |
| `r8152.ko` | 501,056 | RTL8152 / **RTL8153**（千兆） |
| `mcs7830.ko` | 205,012 | MCS7830 |

而 Wi-Fi 侧是**彻底空的**：`/system/wifi`、`/vendor/etc/wifi`、`/vendor/bin/hw/wpa_supplicant`、hostapd 全缺。
→ **USB 网卡是这台车唯一"插上就有内核支持"的对外网络接口**，比 8811CU + `WiFi授权.apk` 那条链（要动 /vendor、还要过作者的一机一码激活）干净得多。

---

## 二、硬件怎么接（一张图说明）

```
┌──────────┐  USB-A   ┌──────────────┐  网线   ┌────────────────┐   Wi-Fi   ┌────────┐
│  车机     │ ───────► │ USB 以太网卡  │ ──────► │ 路由器 / 随身WiFi │ ◄──────── │ iPhone │
│ CN7C     │          │ RTL8153 等    │         │ 开 DHCP（192.168.x）│           │        │
└──────────┘          └──────────────┘         └────────────────┘           └────────┘
     车机拿到 eth0 + 192.168.x 地址        ← 同一网段 → mDNS 发现 → AirPlay 连接
```

**买什么**（按内核驱动已支持优先，避免踩坑）：

| 优先级 | 芯片 | 说明 |
|---|---|---|
| ★★★ | **RTL8153**（绿联/倍思的千兆 USB3 网卡常见） | `r8152.ko` 覆盖，最稳 |
| ★★★ | **AX88179A** | `ax88179_178a.ko` 覆盖 |
| ★★ | ASIX **AX88772**（百兆） | `asix.ko` 覆盖，老但兼容性最好 |
| ✗ | 需要厂商自己驱动的杂牌（如某些 0x1A86 型号） | 内核不认识 → 只有 CarUp 的 userspace 路径能碰运气 |

路由器/随身 Wi-Fi 只要能开 **2.4G/5G AP + DHCP** 就行（手机热点也行，但热点常限制客户端互访，建议用真路由器）。

---

## 三、验收流程（六步，每步给期望输出，失败给分支）

> 全部命令都在 PC 上跑（adb 已确认可用：`C:\platform-tools\adb.exe`，1.0.41）。

### 第 1 步：确认车机连上 adb

```powershell
adb devices          # 期望：一串序列号 + device
adb shell getprop ro.product.model        # 期望：BHCN-T3103C
adb shell getprop ro.build.version.sdk    # 期望：28
```
失败分支：显示 `unauthorized` → 车机屏幕点"允许 USB 调试"；显示空 → 换数据线/换 USB 口（本车只有一个调试口，就在中控背面）。

### 第 2 步：装包 + 授权 + 起自检页

```powershell
cd D:\study\2026-12-25-14-53-34\qemu_work
.\Deploy-CarUp.ps1
```
脚本做的事：`pm install -r -d` → 五个运行时权限 `pm grant` → `appops` 放行 `PACKAGE_USAGE_STATS/WRITE_SETTINGS/ACTIVATE_VPN` → 开 `UsbAutoOk` 无障碍服务（**这就是它自动点"允许访问 USB 设备"对话框的机关**）→ 关 captive portal 误报 → doze 白名单 → 起 `HeadUnitCheckActivity` 自检页。

期望：车机屏幕出现 CarUp 的自检/机型选择界面。

### 第 3 步：插网卡，看内核有没有接住

```powershell
adb shell "ls /sys/class/net"            # 期望出现 eth0（或 usb0/enx...）
adb shell "ip -4 addr show eth0"         # 期望 inet 192.168.x.x/24
adb shell "ip route"                     # 期望 default via 192.168.x.1 dev eth0
adb shell "dmesg | tail -30"             # 期望 asix/r8152/ax88179 的 probe 日志
```
- 有 `eth0` 但**没有 IP** → DHCP 没跑起来：`adb shell su -c "ip addr add 192.168.1.50/24 dev eth0; ip route add default via 192.168.1.1"`（需 root）
- 连 `eth0` 都没有 → 芯片不在驱动表里，换第 2 节 ★★★ 那几款

### 第 4 步：拉 CarPlay 首屏

```powershell
adb shell am start -n com.carup.car/com.shilapi.xcertplay.CarPlayHostActivity
adb logcat -d -s xcertplay CarUp AirPlay DiPlay DongleState | Select-Object -Last 80
```
期望：出现 CarPlay 主机界面（沉浸式黑底 + 连接提示）。
关键日志锚点：`DONGLE_FOUND` → `DONGLE_OPEN` → `DONGLE_UP`。

### 第 5 步：iPhone 连接

1. iPhone 连上和车机同一个路由器（同网段）；
2. iPhone 设置 → 通用 → CarPlay → 可用汽车里应出现这台车；
3. 点它 → CarUp 应该收到 AirPlay 连接（日志 `airplay`/`_airplay._tcp`）。

失败分支：列表里没有 → 车机侧 `adb shell "ping -c 2 <iPhone的IP>"` 先验通；通但发现不了 → `CHANGE_WIFI_MULTICAST_STATE` 是否被系统拦（`adb shell dumpsys package com.carup.car | findstr MULTICAST`），或路由器开了"AP 隔离"。

### 第 6 步：拍两张图判形态（这是你要的"空调栏 + 全屏"）

CARPLAY 画面出来后，各截一张：

```powershell
adb exec-out screencap -p > .\shot_1.png
# 退出/切到桌面后再截一张
```
判据（沿用我们之前的经验）：
- **画面是否盖住底部空调栏**；
- **退出键/悬浮球是否落在可见区域内**。

这份包里有 `com.freeauto.v11.AppFullscreen$Api18`（本机 API 28 正好走 Api18 分支），所以形态调整在那个模块里，**不用改包**；若被盖住，先进 `SystemPageActivity`（脚本里的 `-SystemPage` 开关）看它的显示尺寸选项。

---

## 四、这份包比 7.5 差在哪、什么时候换

| 能力 | 伊兰特优化版（现在） | 7.5（待干净包） |
|---|---|---|
| offline-mfi 软件认证 | ✅ `certificate.p7b` + `identity.pk8` | ✅ 同 |
| iAP2/AirPlay/H.264 内核 | ✅ 四库齐全（**与 7.5 的四库尺寸逐一相等**） | ✅ 同 |
| USB 网卡传输 | ✅ 自动检测（`DongleState` 状态机 + 接口正则） | ✅ 升级成有 UI 的 `com.carup.usbnet.UsbNetUi`（**能手动选网卡**） |
| 全屏/沉浸 | ✅ `AppFullscreen(Api18/Api30)` | ✅ 同 + 5 套主题 |
| 仪表/车型适配/客服 | ❌ 无 | ✅ gauges / v11 |
| 一机一码激活+信息上传 | ✅ 无（这是优点） | ✅ 有（7.5 也带 tcloudbase 激活） |

**结论：现在就按这份走，功能上只差"手动选网卡"的 UI，不影响连通；7.5 干净包到手后当作可选升级。**

---

## 五、风险与红线

1. **不要改这份 APK 的任何字节**——`offline-mfi` 证书、签名、`libxcertplay_i2c` 是配套的，改包会直接失去认证能力。
2. **`WRITE_SECURE_SETTINGS` 是 privileged**：普通安装拿不到。若"沉浸/亮度"报权限错，再按 `CarPlay_三层总装方案.md` 里那份 privapp-permissions 模板升 priv-app（仍不需要平台签名）。
3. **USB 口供电**：本车 USB 供电走 `tps254900` 电源开关，网卡电流小（<300 mA）没问题；别插带供电的 USB Hub + 多设备。
4. **iPhone 侧**：首次连接会弹"是否允许 CarPlay"，需要在手机端确认；车机不会自己弹。
5. 本车 **没有品牌授权的 MFi 芯片**（前面已验），所以走的是"软件认证"，Apple 侧看到的是"未认证配件"——**能上屏，但不享受 Apple 官方认证设备的部分行为**（如某些 Siri 语音深度集成可能受限）。这是这条路线的固有代价，不是 bug。
