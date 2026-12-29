# 无线投射产品层 + CarPlay 实现体：补齐方案

对象：BHCN-T3103C（TCC8031 / Android 9 / 1920×720 / 底部 90 px 空调栏）
结论先行：**实现体不能自己写，只能"接"。产品层可以自己做，而且必须自己做。** 下面把四层拆开，说清哪层已有、哪层缺、缺的那层从哪来。

---

## 一、四层现状矩阵

| 层 | 内容 | 现状 | 证据 |
|---|---|---|---|
| **L0 硬件/驱动** | USB Wi-Fi 主控驱动、supplicant、HAL | **半有**：HAL 在（`libwifi-hal.so` 写死 `/system/wifi/bcmdhd.ko`），驱动与 supplicant 全缺 | 见 `cn7_wifi_8821cu/README.md`；本次已做成可刷包 |
| **L1 传输** | USB gadget（iAP2 over USB）、Wi-Fi（AirPlay/raop） | **USB 有**：`init.tcc803x.usb.rc` 里 `accessory.gs2 / iap2.usb0 / ncm.usb0 / uac2.usb0` + `on property:sys.usb.config=carplay` → `iap_ncm` + `carplay_connect → ifup ncm0`。**Wi-Fi 无**：无 wlan/cfg80211 模块落地、无 hostapd | 本轮 + 前轮扫描 |
| **L2 引擎（实现体）** | iAP2 会话、MFi 认证、AirPlay 镜像通道、H.264/HEVC 解码、音频/触摸回传 | **CN7C 有 Humax SIMF，但空壳无 UI 调用者；且认证要芯片**。LADA 那套是 Cinemo（26 库，`hugavtovaz_wireless_carplay`），不在本固件内 | `libsimfsdk/simfapple/simfengine/simfhal` 字符串；Cinemo 全盘 0 命中 |
| **L3 产品层** | 投射 app（Activity/Service/对话框）、投射窗口、触摸注入、音频路由、通知/通话桥、开机触发、与 CarLife 互斥、桌面磁贴 | **全缺**（只剩 `CarPlay.apk` 37 KB 的 `testOnly` 空壳 + manifest 契约 + Launcher 的 disabled 图标） | `CarPlay.apk` manifest、`ho_btn_menu_theme_*_carplay_d/n.png` |

一句话：**L0 刚补上、L1 一半现成、L2 有引擎但没接线、L3 只有坑位。**

---

## 二、实现体（L2）三条来源，只有一条现在就能落地

| 路线 | 是什么 | 门槛 | 现在能否落地 |
|---|---|---|---|
| **A. SIMF（原厂同族）** | 用固件里那 6 个 `libsimf*.so`：iAP2、`ADMETA_CARPLAY_AUDIO_*`、`KeyChains`、`sys.usb.config=carplay` 全都在 | ① 要自己写 Java 壳调 `PhoneProjectionJNI`（**全固件没有任何 APK 带这个 Java 类**，签名/参数得靠逆向 libsimfplugin.so）；② **MFi 认证写死 `openAuthDevice("/dev/i2c-3")`**，必须有那颗协处理器 | ❌ 芯片这一关过不去，模拟器/无芯片车都白搭 |
| **B. Cinemo（LADA 移植）** | 26 个库（NDK r9 / arm32 / `wireless_carplay`），可能有软件认证 | ① 库依赖闭包 + 上层 app（光有库不上屏）；② **Cinemo 商业授权**；③ 平台串是 wireless，需要 Wi-Fi | ⚠️ 需你把库/镜像给我做符号判定，且授权上不成立 |
| **C. DiPlay（第三方接收端）** | 装在车机侧的 CarPlay 接收端，自带 iAP2 + AirPlay + H.264/HEVC + **软件 MFi**（用公开固件里提取的实验性配件身份），不依赖 i2c-3，支持有线 + 无线；要求 API 24+、32 位系统需 arm32 包 | 只有一条：**拿得到 APK**（官方是付费/预览制），且它不认我们的 SIMF/厂商 UI，需要产品层适配 | ✅ **本机 API 28 / arm32，恰好符合**；这是唯一"能马上装、马上出画面"的实现体 |

**建议顺序：C 先跑出画面 → 用它反推产品层要什么 → 有芯片的车再考虑 A。**

---

## 三、产品层（L3）要做的事，逐项列清

`CarPlay.apk` 的空 manifest 其实已经把"产品层契约"写好了，照它填即可：

1. **包与身份**
   - 包名建议沿用 `com.humaxdigital.carplay`（Launcher 磁贴、设置页、`ACTION_MODE_CHANGE_PHONEPROJECTION` 都按这个语义走）；或另起包名 + 在 Launcher 里挂钩。
   - `sharedUserId="android.uid.system"` + **平台签名**（否则拿不到 `projected.database` 权限与 protected-broadcast）。
2. **组件清单**（照抄空壳 manifest，只补实现）
   - `CarPlayActivity`（全屏投射宿主）+ `ProjectedEnabled/DisabledActivity` 两 alias（控磁贴显隐）
   - `CarPlayService`（`INTERACT_ACROSS_USERS`）、`CarPlayNotificationService`（通知投屏）、`CarPlayCallConnectionService`（telecom 免提）
   - `CarPlayBroadcastReceiver`：`BOOT_COMPLETED`、`PHONE_STATE`、`mapauto.ROUTED`、`ACTION_VR_SHOWED/DISMISS`、`ACTION_MODE_CHANGE_PHONEPROJECTION`、`GLOBAL_BUTTON`（+ `GLOBAL_KEYS` 资源：方向盘键映射）
3. **窗口与布局**
   - 投射窗口必须落 **1920×(720−90)=1920×630**，底部 90 px 留给空调栏；用 `VirtualDisplay` 直接把解码面挂 Presentation，别用全屏 Activity 盖住空调栏（这正是 CarLife 原厂包 X 轴不满屏、替换包能满屏的分歧点）。
4. **音频路由**
   - 用 SIMF 的 `ADMETA_CARPLAY_AUDIO_STREAMTYPE_MAINAUDIO/ALTAUDIO/ALERT/SCREEN` 语义分四条流：主媒体、导航提示、告警、屏幕声；延迟参数 `ADMETA_CARPLAY_AUDIO_*_LATENCY_MICROS` 直接喂给 AudioFlinger 的 fast track。
5. **权限与白名单**
   - `privapp-permissions`：`MANAGE_USB`、`ACCESS_USB`、`INTERACT_ACROSS_USERS`、`MODIFY_PHONE_STATE`、`LOCAL_MAC_ADDRESS`、`ACCESS/C HANGE_WIFI_STATE`、自定义 `projected.database.READ/WRITE`；
   - 放 `/system/priv-app/`（或 `/vendor/priv-app/`）并在 `/etc/permissions/privapp-permissions-*.xml` 里放行，否则 Android 9 直接拒绝启动。
6. **互斥开关**
   - 设置页那三条文案（"启用 Baidu CarLife → 必须禁用 CarPlay/AA"、"运行 CarLife 时无法使用蓝牙音频"）说明系统只允许一个 active projector。产品层必须接这条状态机（读/写投影模式属性 + 发 `ACTION_MODE_CHANGE_PHONEPROJECTION`），否则两套会抢 USB gadget 与音频焦点。
7. **启动触发**
   - 有线：`sys.usb.config=carplay` 由 SIMF HAL 设，rc 里 `iap_ncm` 起来 → 我们的 app 监听 USB accessory/`uevent` 后起窗口；
   - 无线：Wi-Fi 连上同网段（L0 已解决）→ mDNS 发现 iPhone → 起 AirPlay 会话。
8. **桌面磁贴**
   - Launcher 已有 `ho_btn_menu_theme_{1,2,3}_carplay_{n,d}.png` 三套主题两态图，只要 app 的 `ProjectedEnabledActivity` 存在并 enabled，磁贴就会从 disabled 变亮。

---

## 四、分阶段执行（每阶段都有可验收产物）

| 阶段 | 做什么 | 验收 | 依赖 |
|---|---|---|---|
| **P1** | 刷 `cn7_wifi_8821cu` 包，Wi-Fi STA 连上手机热点 | `iw dev wlan0 info` 有 channel；设置页能扫到 AP | 一只 8811CU/8821CU 网卡（CF-WU810N 是 8188EU，那套只适用 8188EU 驱动） |
| **P2** | 装 DiPlay（arm32），**有线**接 iPhone | 车机出现 CarPlay 画面、触摸可用 | 拿到 DiPlay APK；一根数据线；USB 口在 host/device 可切 |
| **P3** | 无线：车机连手机热点（同网段）→ DiPlay 无线模式 | 无线上屏 | P1 + P2 |
| **P4** | 产品层收编：把 DiPlay 画面塞进 1920×630 + 空调栏共存 + 方向盘键 | 与 CarLife 同等的满屏形态 | P2 成功后再做，避免白做功 |
| **P5**（可选） | 若拿到带 MFi 芯片的车 / LADA 的 26 库 → 走 A 或 B 路线，做成"原厂形态" | 原厂设置页出现 CarPlay 项 | 硬件/授权 |

---

## 五、我现在就能产出、且不需要你再提供东西的部分

1. **L0 可刷包**：已完成（`cn7_wifi_8821cu`，含合并版 install/uninstall/verify）。
2. **L3 产品层骨架**：我可以照空壳 manifest 生成一个可安装的 app 工程骨架（Activity/Service/Receiver + 权限 + privapp xml + 磁贴开关 + 1920×630 的 Presentation 宿主 + 空解码面占位），你只要把 DiPlay/Cinemo 的渲染面接进来即可。
3. **L2 接口逆向**：把 `libsimfplugin.so` 的 JNI 方法全表导出（约 200 个 `Java_com_humaxdigital_*`），生成 Java 类骨架 + 参数类型推断表——这是走 A 路线必须的第一步，纯静态、不依赖硬件。

**需要你给一样东西我才能做 P2/P4：DiPlay 的 APK（或改善版的 system.img/vendor.img）。** 给了之后我能直接出：集成包（priv-app + 权限白名单 + sepolicy + 磁贴 + 窗口参数），并在模拟器里验"能不能装、能不能起窗口"（渲染面本身在模拟器里没有 iPhone 源，只能验壳）。

---

## 六、风险（一句话）

DiPlay 的"软件 MFi"是用公开固件里提取的配件身份做的实验性方案，Cinemo 是商业 SDK；两者在**授权**上都不成立，只适合自己研究/自用验证，不要对外交付或量产。
