# CarUp 7.5「USB网卡」静态取证（副本损坏，结论为可读部分的结论）

## 0. 先说文件状态：两个副本都坏了，装不上

| 文件 | 大小 | 问题 |
|---|---|---|
| `Downloads\CarUp-7.5-USB网卡.apk` | 11,270,809 | ZIP 中央目录完好（777 条目），但 **5 段区域被零填充**：0–490,548、512,000–1,002,545、1,024,000–1,252,399、1,536,000–2,048,000、10,758,809–10,911,425。导致 `AndroidManifest.xml`、`classes.dex`（6.34 MB）、`lib/armeabi-v7a/liblegacy_h264.so` 三条无法解压 |
| `Downloads\CarUp-7.5-USB网卡（1）.apk` | 10,911,425 | **连 EOCD 都没有**（`PK\x05\x06` 找不到），2,048,000 字节之后全为 0 → 完全不可用 |

两段零区互为重叠、B 副本没有尾部（中央目录 + 全部 so 都在尾部），**无法互相修补**。SHA256(主副本) = `6DD6403D86CF9ACE93170075C0A67768124633560456FB249CF00303287E957C`。

→ 需要重新下载一份干净副本（浏览器另存，注意别走会分块的加速/预览下载）。

## 1. 可读部分已确认 7.5 的核心增量

### 1.1 新增 `com.carup.usbnet` 包（这就是"USB网卡"）

`classes3.dex`（596,380 B，可读）里的清晰证据：

- 类：`Lcom/carup/usbnet/UsbNetLink;`、`UsbNetLink$1/$2`、`Lcom/carup/usbnet/UsbNetUi;`、`UsbNetUi$1/$2`
- 引入的原生/框架 API：`android/hardware/usb/UsbDeviceConnection`、`android/hardware/usb/UsbRequest`（**USB host 端点直读**）
- 网络绑定 API：`android/net/ConnectivityManager$NetworkCallback`、`NetworkRequest$Builder`、`LinkProperties`、`NetworkCapabilities`、`TransportInfo`（**把投射流量绑到指定网络接口**，而不是默认路由）
- 配套：`Lcom/freeauto/v11/Home$UsbBadge;`（首页 USB 角标）、`Lcom/freeauto/v11/MoreDeviceLink$NetworkMonitor;`（网络监视）、`Lcom/freeauto/v11/UsbReadRecovery;`（USB 读取自愈）
- 提示语：`Hotspot configuration interface or access unavailable`（热点配置接口不可用时的文案）

判断：7.5 把"投射走哪张网卡"做成了用户可选的一等公民——车内 WI-FI 热点做不成时，插 USB 网卡走以太网。**这条路正好绕开本固件最大的短板**：`/vendor/lib/net/usb/` 里 asix(529,008)/mcs7830(205,012)/r8152(501,056)/ax88179_178a(273,660) 四个驱动全在，插上就是 `eth0`，不需要 8811CU 内核驱动，也不需要 hostapd。

### 1.2 新增 `com.freeauto.v11.AppFullscreen`（全屏/沉浸的产品化）

- `AppFullscreen`、`AppFullscreen$Api18`、`AppFullscreen$Api30` 两套实现 → 分别对应 API<30 与 ≥30 的隐藏状态栏/导航栏路径（本机 API 28 走 `Api18`）
- `AutoVideo$DecoderLimits`、`AutoVideo$Probe`、`AutoVideo$State`（解码器能力探测与状态机）
- `CarBluetoothAudio`、`ConnectionSettings`、`Brand`、`About` / `About$Columns`、`CarUpRelease` / `CarUpRelease$Feed`
- 沉浸：`Immersive mode. Swipe to try 5 themes. Tap for CarPlay.`、`immersive/SwipeBar`、`immersive/DriveTrip`、`immersive/Membership`（含 `Membership$Sdk19` 专门分支）

→ "空调栏共存 + 同时全屏" 这件事，7.5 在 `AppFullscreen` 里做成了正式模块（不是 7.0 那种零散处理），比 7.0 更值得试。

### 1.3 原生层没动（这点很关键）

| so | 7.0 | 7.5 |
|---|---|---|
| `liblegacy_compat.so` | 5,032 | 5,032 |
| `liblegacy_h264.so`(armv7) | 1,221,392 | 1,221,392 |
| `liblocal_hotspot_radio.so` | 3,512 | 3,512 |
| `libxcertplay_i2c.so` | 4,608 | 4,608 |
| `lib/arm64-v8a/*` | 无 | **13,960 / 2,252,480 / 6,688 / 6,464 新增** |

四库尺寸与 7.0 逐一相等 → **解码 + iAP2/AirPlay 协议内核零改动，7.5 的增量全在 Java 层**（USB 网卡、全屏、沉浸、仪表、车型适配、会员/客服）。

### 1.4 离线 MFi 仍内置

`assets/offline-mfi/certificate.p7b`（607 B）+ `identity.pk8`（67 B）仍在包内 → 依旧**不依赖 `/dev/i2c-3`**，软件认证路线不变。

### 1.5 资源侧新增（588 个 assets）

`assets/carup/gauges/v1/`：racing / zen / aurora / elegant 四套仪表，各 day/night + dial（最大 356 KB）
`assets/carup/immersive/`：classic / mist_blue / minimal / mountain_haze 各 day/night 壁纸 + `membership.png`
`assets/v11/`：`vehicle-adaptation/mini-program.png`（车型适配）、`update/mini-program.jpg`（升级）、`quick-install/`（快速安装）、`about/customer-service.png` + `public-account.jpg`（客服/公众号）
`assets/car-logos/`：`index.tsv` + 车型 logo 库

## 2. 未能确认的项（因 manifest / classes.dex 损坏）

- 包名是否仍为 `com.carup.car`、versionName/versionCode、minSdk/targetSdk
- 权限清单（`WRITE_SECURE_SETTINGS`、`CHANGE_WIFI_MULTICAST_STATE` 等是否仍在）
- 是否新增 Activity/Service（`UsbNetUi` 是否注册成一个界面）
- 一机一码激活是否仍走 `com.carscan.account` + tcloudbase

拿到干净副本后 3 分钟可补齐：`androguard` 读 manifest + `AndroidManifest` 组件表 + 权限表。

## 3. 待办（拿到干净包之后）

1. 校 SHA256 与本次记录比对（若一致则说明源文件本身就这样，需要作者重新出包）
2. 读 manifest：包名/版本/权限/组件 → 定 `carup_deploy.sh` 是否要加 `UsbNetUi` 启动项
3. 若 `UsbNetUi` 是独立入口：`am start -n com.carup.car/com.carup.usbnet.UsbNetUi` 直接进"选网卡"页面
4. 真机验收顺序改为：**USB 以太网卡 → 车机 `eth0` 起来 → CarUp 里把投射绑到该网络 → iPhone 连同一路由器**（比 WiFi授权 + hostapd 那条链短得多）
