# CarPlay 三层总装：实现体和产品层其实你已经有了

一句话结论：**你手里那个 `CarUp7-USB无线互联伊兰特优化版.apk` 就是缺失的"CarPlay 实现体 + 产品层"**，`WiFi授权.apk` 就是缺失的"无线传输层"。两者拼上，这条链就闭环了——不需要再去移植 Cinemo、也不需要等 DiPlay。

---

## 一、先纠正一个误判：`WiFi授权.apk` 不是"产品层"，它是 L0/L1

拆包看得很清楚，它是一个**自带完整 WiFi 栈 + 授权校验的部署器**（不是投屏）：

| 内容 | 大小 | 作用 |
|---|---|---|
| `assets/vendor/lib/modules/8821cu.ko` | 2,961,128 | RTL8811CU/8821CU 驱动（另一份 3.4 MB 的构建） |
| `assets/vendor/bin/hw/hostapd` | 511,140 | **热点守护进程——这是"无线投射"真正缺的那块** |
| `assets/vendor/bin/hw/wpa_supplicant` | 1,489,364 | supplicant（与 8188EU 那份 3.96 MB 不同版） |
| `android.hardware.wifi.supplicant@1.0.so` / `hostapd@1.0.so` / `android.system.wifi.keystore@1.0.so` | 1.31 MB / 84 KB / 84 KB | HIDL 服务实现（原厂没交付） |
| `lib/libwifi-hal.so`（8,476 B）+ `libwifi-hal-orig.so`（114,276 B） | — | **把"写死 /system/wifi/bcmdhd.ko"的原厂 HAL 换成薄 shim**，改走 `/vendor/lib/modules/8821cu.ko` |
| `bin/wifi-init.sh` + `wifi_lic` + `hmx_native_wifi` + `HmxSystemUI_native.apk` | — | 开机引导、授权校验、系统 UI 侧入口 |
| `deploy_on_device.sh` | 5.5 KB | 把上面全部写进 `/vendor`，并写 `/vendor/bin/license_off` + `/data/vendor/wifi/my_activation.txt` |

它的授权是**一机一码**：`设备码 = SHA256("CN7WIFI|serialNo")[:16]`、`激活码 = SHA256("CN7AUTH:<secret>:设备码")[:16]`，校验在 `wifi-init.sh` 里做，失败就 `svc wifi disable`。这是包作者的收费机制，我不做绕过。

**对我们的价值**：它一次性补齐了 L0（驱动 + supplicant + HAL shim）**和 AP 能力（hostapd）**——这正是我上一轮说的"热点做不了"的唯一缺口。有了 hostapd，车机可以自己开热点，iPhone 直接连车机，无线 CarPlay 的组网问题就没了。

---

## 二、CarUp 7.0 的静态取证：它是一个完整的 CarPlay 接收端

我按 androguard 拆了 manifest + dex + assets，关键结论：

| 项 | 实测 |
|---|---|
| 包名 / 版本 | `com.carup.car`，versionName **7.0**，versionCode 155 |
| minSdk / targetSdk | **14 / 36**（API 28 设备可跑，但按新目标编译） |
| sharedUserId | **无** → 普通应用，`pm install` 就能装，**不需要平台签名** |
| ABI | 只有 `armeabi-v7a` → 与本机 armv7 **完全对得上** |
| uses-feature | `android.hardware.usb.host`（本固件已声明该 feature ✓） |
| 原生库 | `liblegacy_h264.so`（1.22 MB，H.264 解码）、`liblegacy_compat.so`、`liblocal_hotspot_radio.so`（本机热点）、`libxcertplay_i2c.so`（4.6 KB，走 i2c 的 MFi 备用通道） |
| **离线 MFi 材料** | `assets/offline-mfi/certificate.p7b`（607 B）+ `identity.pk8`（67 B）→ **软件认证，不依赖 `/dev/i2c-3` 那颗芯片** |
| dex 关键词 | `CarPlay` 448、`AirPlay` 337、`iAP2` 170、`jmdns` 203、`_airplay._tcp` 5、`1920x720`、`630`、`DisplaySize` |
| 组件 | `CarPlayHostActivity`、`CarPlayVideoActivity`、`DiPlayActivity`、`SystemPageActivity`、`WheelKeysActivity`；`DiPlaySessionService`、`CarPlayVpnService`、`UsbAutoOk`；`BootReceiver`、`WheelGlobalKeyReceiver`、`WheelMediaButtonReceiver` |
| 权限（31 个，关键） | `RECORD_AUDIO`、`MODIFY_AUDIO_SETTINGS`、`CHANGE_WIFI_MULTICAST_STATE`（mDNS 必需）、`WRITE_SECURE_SETTINGS`、`PACKAGE_USAGE_STATS`、`REQUEST_INSTALL_PACKAGES` |

几个直接可用的判断：

1. **它就是 xcertplay 系**（类名前缀 `com.shilapi.xcertplay`），和我们之前研究的 DiPlay 同宗；但这一版**自带 offline-mfi 证书与私钥**，等于把"实现体"里最难的那关（MFi 认证）直接内置了。
2. **它自己就管无线**：`liblocal_hotspot_radio.so` + `CarPlayVpnService` + `CHANGE_WIFI_MULTICAST_STATE`，说明"车机开热点、iPhone 连进来"这条路它是原生支持的，正好接上 `WiFi授权.apk` 带来的 hostapd。
3. **它自带分辨率处理**：dex 里同时有 `1920x720` 和 `630`、`DisplaySize` —— 也就是说"底部留 90 px 空调栏"这件事它有自己的算法，**不用我们去改包**，实测为准。
4. **7.0 有一机一码激活 + 车机信息上传**（那份 6.0 vs 7.0 差异报告写得很清楚）；`CarUp_6.0.apk` 是同样的投屏内核、**没有激活、没有上传**，只缺沉浸桌面/仪表桥接。只要投屏，6.0 更干净。

---

## 三、总装顺序（四步，每步都有验收）

| 步 | 做什么 | 验收 |
|---|---|---|
| **1** | 装 `WiFi授权.apk`，按它自己的流程部署 + 激活；重启 | `ls /vendor/lib/modules/8821cu.ko`、`getprop init.svc.wpa_supplicant`、设置里能扫到热点 |
| **2** | `adb install CarUp7.apk`（或 6.0），跑 `carup_deploy.sh` 给权限 | `pm list packages \| grep com.carup.car`；首屏 `CarPlayHostActivity` 能起 |
| **3** | 桌面露出：本机 launcher 不列第三方应用，用你已有的 `HmxAnyApp-LSPosed-module-1.14.apk`（或 launcher 白名单）把 CarUp 加进菜单 | 桌面出现图标，点开就是 CarUp 首屏 |
| **4** | 连手机：USB 先试（`UsbAutoOk` 会自动点授权框）；再试无线（车机开热点 → iPhone 连 → CarUp 里选无线） | 出画面 = 成；不出画面看 `logcat -s xcertplay CarUp AirPlay` |

`carup_deploy.sh` 已经写好随包给你，做的事：装包 → `pm grant` 五个运行时权限 → `appops` 放行 `PACKAGE_USAGE_STATS / WRITE_SETTINGS / REQUEST_INSTALL_PACKAGES` → 关 captive portal 误报 → 加 doze 白名单 → 起首屏 → 打自检三行。

**唯一要注意的权限**：`WRITE_SECURE_SETTINGS` 是 `signature|privileged`，普通安装拿不到。若"沉浸模式/亮度/系统设置写入"报权限错，就把它升成 priv-app：放 `/system/priv-app/CarUpCar/`，加一份

```xml
<!-- /system/etc/permissions/privapp-permissions-com.carup.car.xml -->
<permissions>
  <privapp-permissions package="com.carup.car">
    <permission name="android.permission.WRITE_SECURE_SETTINGS"/>
    <permission name="android.permission.PACKAGE_USAGE_STATS"/>
    <permission name="android.permission.GET_TASKS"/>
  </privapp-permissions>
</permissions>
```

（priv-app + 白名单即可，**不需要平台签名**；因为这三个都是 `privileged` 级。）

---

## 四、关于"空调栏共存 + 同时全屏"

这台车的矛盾点从来不是"能不能全屏"，而是"投射面该占 1920×720 还是 1920×630"。CarUp 里同时存在 `1920x720` 与 `630`、`DisplaySize` 三组符号，说明它**自己会按屏幕尺寸算内容区**，并且 `CarPlayVideoActivity` 是独立于 `CarPlayHostActivity` 的第二个窗口——这是它能做到"画面满宽 + 底栏不被盖"的结构基础（CarLife 原厂包做不到，是因为它把内容直接铺在 720 高上）。

所以第 4 步实测时，重点拍两张图对比：① CarUp 画面是否盖住底部空调栏；② 退出键/悬浮球位置是否落在画面内。若盖住了，优先在 CarUp 的设置页找"显示尺寸/沉浸"选项（7.0 的沉浸模式就在那儿），而不是改包——改包会破坏 offline-mfi 与签名。

---

## 五、三份材料的分工（最终归属）

| 层 | 由谁提供 | 状态 |
|---|---|---|
| L0 驱动 + supplicant + HAL shim | `WiFi授权.apk`（8821cu.ko + hostapd + shim） 或我那份 `CN7_USBWiFi_8821CU.zip`（只有 STA，无热点） | ✅ 两套互为备份 |
| L1 传输 | USB：固件自带 `sys.usb.config=carplay`/`iap_ncm`；无线：WiFi授权 的 hostapd | ✅ 齐了 |
| **L2 实现体** | **CarUp 的 `liblegacy_h264.so` + dex 里的 iAP2/AirPlay/jmDNS + `offline-mfi` 证书** | ✅ 不用再找 DiPlay/Cinemo |
| **L3 产品层** | **CarUp 的 Activity/Service/Receiver + 沉浸模式 + 仪表桥接 + 方向盘键** | ✅ 自带；桌面露出靠 HmxAnyApp |
| 桌面露出 | `HmxAnyApp-LSPosed-module-1.14.apk` | ✅ 你已有 |

**结论：不需要再"写"任何东西，需要的是按上面的顺序装、给权限、验收。** 如果哪一步卡住，把 `logcat -s xcertplay AirPlay CarUp UsbAutoOk` 的片段发我，我按日志定位。

---

*取证：`qemu_work\wifiauth\`（WiFi授权包全量解包）、`QEMU_work` 里对 CarUp7 的 androguard 静态分析；6.0/7.0 差异引用 `Desktop\new\CarUp6.0_vs_CarUp7_代码差异比对报告.md`。*
