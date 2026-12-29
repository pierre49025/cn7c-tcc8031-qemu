# DRIVEMODS 定制固件 CarPlay 深度取证报告

- 对象：`HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE`
- 真机：BHCN-T3103C / Telechips TCC8031 / Android 9 / 内核 4.14.65-tcc
- 取证源（全部本地重建，非猜测）：`stage-1\bhcn_t3103c_update.suf` → `system_stage1.img`、`vendor_stage1.img`；`stage-3\bhcn-t3103c_update_custom.suf` → `system_custom.img`、`vendor_custom.img`；以及整盘 dump `system_emmc.img`（经核对与 stage-3 完全一致，即"已刷 DRIVEMODS 的车机"）
- 结论有效期：本轮静态取证（2026-12-29）

---

## 一、结论先行

1. **DRIVEMODS 到底往固件里加了什么，现在已经能逐字节点名**：新增 14 项（4 个 APK + 2 个 4 KB 目录 + `/.cryseed` + `/.region`），删除 9 项（webview 的 oat、5 个 init rc、日志/内存/USB-HUB 片段），改动 97 项（几乎所有 APK 重签名缩水几 KB + **`/init` 从 1,504,308 B 涨到 29,504,564 B**）。
2. **CarPlay / AndroidAuto 的产品层是"空壳 APK"**：`CarPlay.apk` 37,480 B（`classes.dex` 只有 **156 B**）、`AndroidAuto.apk` 33,463 B（同样 156 B）。清单、图标、权限、activity-alias 开关齐全，**一行业务代码都没有**。
3. **真正被藏起来的东西在 `/init` 里**：定制版 `/init` 多出一个 26.4 MB 的可执行段（`PT_LOAD` off `0x170000` → vaddr `0x370000`，filesz `0x1944000`，**flags=7 RWX**），ELF 入口也从 `0x9e6d` 改成了 **`0x370000`**——即开机第一跳就跳进这段。段首是一小截明文 ARM stub（做完 mmap + 内存搬运后接管），其后约 26 MB 是统计上均匀的高熵体，**无 xz/zstd/lz4/zip/cpio/dex/ELF 任何魔数**，常见 xor 与 AES（`/.cryseed` 派生 key，ECB/CBC/CTR）试解全部为负。
4. **另一份 AI 报告里的数字不适用于本包**：所谓"CarPlay 6.26 MB / 4192 类、AndroidAuto 8.29 MB / 6010 类、定制菜单 1.91 MB / 1751 类藏在 /Init 加密载荷"——本包里这三个 APK 的 dex 分别是 **156 B / 156 B / 156 B**，整个 3 GB 系统镜像里 `com/humaxdigital/carplay`、`com.humaxdigital.androidauto` 的 ASCII 引用命中数 **为 0**（只以 UTF-16 形式存在于清单里）。那份报告应属**另一个定制版固件**。但"载荷藏在 /init"这个方向是对的，只是载体形态不同。
5. **投射引擎（原生层）是完整可用的**：`libsimfapple.so` 里是完整的 iAP2 协议栈，CarPlay 认证硬编码打开 **`/dev/i2c-3`**；`libsimfengine.so` 里有 `ADMETA_OPTION_CARPLAY_KEYCHAIN_PATH`、`usb://*?vid=1452`(Apple)、`kIAP2MsgWirelessCarPlayUpdate`；`libsimfhal.so` 会把 `sys.usb.config` 切成 `carplay`。也就是说：**原生底座具备 CarPlay 能力，缺的是解不开的产品层 + 授权门**。

一句话：这台车的 DRIVEMODS 包是"**原生投射栈（原厂自带）+ 空壳壳子（无实现）+ 加密载荷（在 /init 里，需授权解锁）**"的三段式，CarPlay 能不能用取决于那段载荷和许可证，不取决于 APK。

---

## 二、stage-1 → stage-3 的完整差异（这就是"三个固件怎么实现 CarPlay"的答案）

`stage-3` 的 `.suf` 实际是个 ZIP，里面是 `system.new.dat.br` / `vendor.new.dat.br` + transfer.list，没有任何"自有格式"或 `/Init` 条目。用 `sdat2img` 重建后逐树对比：

**system 新增（仅定制版有）**

| 路径 | 大小 | 性质 |
|---|---|---|
| `/.cryseed` | 16 B | `55 7e ac 77 2b 4c 70 ba 6f 8a 2c 9b 21 42 2d 6d`（像 128-bit 种子） |
| `/.region` | 4 B | `CHN\n`（区域选择位） |
| `/system/app/CarPlay/CarPlay.apk` | 37,480 | 空壳（见第四节） |
| `/system/app/AndroidAuto/AndroidAuto.apk` | 33,463 | 空壳 |
| `/system/app/ProjectedDB/ProjectedDB.apk` | 4,590,558 | **有真 dex**（设备表数据库） |
| `/system/app/lxm-app-menu/lxm-app-menu.apk` | 56,283,453 | 空壳 dex，体积来自俄语 vosk 语音模型 |
| `/.Trash-0/*` | — | 打包机残留 |

**system 删除（原厂有、定制版没有）**：`/system/app/webview/oat/{webview.odex,webview.vdex}`、`/system/etc/init/{hmx_log.rc,hmx_mem.rc,logcap_r5a7.rc,logcatd.rc,usbhub.rc}`（日志/内存捕获/USB-HUB 的 init 片段被摘掉）。

**system 尺寸变化（97 项，只列关键）**

| 路径 | 原厂 | 定制 | 变化 |
|---|---|---|---|
| `/init` | 1,504,308 | **29,504,564** | **+28,000,256** |
| `/system/app/webview/webview.apk` | 51,458,869 | 91,400,472 | +39.94 MB（WebView 版本升级，**与 CarPlay 无关**，条目从 475 → 462，是 Chromium 新版） |
| 其余 90 余个 APK | — | — | 普遍 -4 KB ~ -30 KB（**统一重签名**，见第七节推论） |

**vendor 差异**：删除 `CoolTool.apk`（性能悬浮窗开发工具）；25 项变化里只有两个"变大"——`HumaxLauncher.apk` **+165,994 B**、`HumaxSetupCN7c.apk` **+42,251 B**；其余全是重签名缩水。

- `HumaxLauncher.apk` 的 `classes.dex` 两版**同样 3,284,544 B**，且 `carplay / CarPlay / androidauto / AndroidAuto / projected` 命中数**全为 0**；新增的 12 个 zip 条目全是 AppCompat 的 res（`abc_*`、`design_*`）。→ 桌面没被加入任何 CarPlay 逻辑，图标仍是"枚举 LAUNCHER activity"得来，靠清单里的 **activity-alias enabled 位**控制显隐。

---

## 三、`/init` 的 +28 MB 到底长什么样

两版 ELF 头对比（同一份 `e_phoff/e_phentsize` 解析）：

| 字段 | 原厂 init | 定制 init |
|---|---|---|
| 文件大小 | 1,504,308 | 29,504,564 |
| `e_entry` | `0x9e6d` | **`0x370000`** |
| 段数 | 7 | 9 |
| 原代码段 PH0 | off 0 vaddr `0x8000` filesz `0x1568c0` flags=5 | 同（不变） |
| **新增 PH2** | — | **off `0x170000` vaddr `0x370000` filesz `0x1944000` memsz 同 flags=7（RWX）** |
| 新增 PH3 | — | off `0x1ab4000` vaddr `0x3ab4000` filesz `0x1000` flags=4 |

- 节表被整体后移：`.gnu_debugdata`（xz 压缩的 mini-debug 数据，原厂也有，属正常）、`.shstrtab`、`.note.*` 都被搬到文件尾部；新段**不属于任何节**，只有程序头描述它——这是"外挂载荷段"的典型做法。
- 段首 0x44 字节是可读 ARM 代码：`b 0x370008` → `push {ip,lr,pc}; push {r0-r12}; ldr r0,[pc,#-0x14]; …` 是 bionic 的 `__start` thunk 形态，随后 `bl 0x3706d4`；`0x3706d4` 处是 `push {r4-r11,lr} … mov r7,#0xc0` 即 **`mmap2(len=0xa3990, prot=3, flags=0x22)`（可读写匿名 670 KB）**，接着进 `0x370760` 的逐字节搬运循环（`ldrb/strb`）。
- 用 Unicorn 按程序头真实装载后模拟：确实停在 `mmap2(0xA3990)` 成功、然后陷入搬运循环（因为源指针依赖段内立即数，静态环境里取到的是载荷区）。
- 段体统计：每 1 KB 熵 7.78–7.85，每 4 KB 熵 8.000；可打印率 0.37。**无任何已知容器魔数**；对 26 MB 做单字节 XOR(0x00–0xFF) 与 `/.cryseed` 16 字节循环 XOR 扫 `dex\n035 / PK\x03\x04 / \x7fELF` 全为 0 命中；AES-128/256（key = seed、sha256(seed)、md5(seed)、seed^region、seed+region 等，ECB/CBC/CTR，iv = zero/seed/首块）也全为 0 命中。

**判定**：`/init` = 原厂 init 代码 + 一段"自解压/自解密 stub + 约 26 MB 加载体"的 RWX 外挂段，入口被搬过去。静态解不开，但结构、入口、段权限都指向"**开机由 init 自己把产品层解到内存/落盘**"。这和手册里的许可证流程（插 U 盘 → 写 `device-id.bin` → 换回 `device-license.bin` → 自动安装重启 → 右上角白字=激活成功/红字=失败）是配套的：**没有有效 license，载荷不解、CarPlay 不出现**——这也解释了为什么模拟器（未授权）设置页只有百度 CarLife。

旁证：`/data/.custom/.config` 是一个 **16,777,216 B 全零**（预分配）文件，全盘仅此一处 `.custom` 目录；量级与"载荷落盘区"吻合。

---

## 四、产品层三个 APK 的真实状态

**`/system/app/CarPlay/CarPlay.apk`（37,480 B）**
- `AndroidManifest.xml` 12,964 B、`resources.arsc` 5,556 B、`res/xml/carplay_keys.xml` 952 B、`classes.dex` **156 B（空 dex，零个类）**，无 `oat/`。
- package `com.humaxdigital.carplay`，versionCode 44 / versionName 0.44，**sharedUserId=android.uid.system**，min/targetSdk 28。
- 权限：MANAGE_USB、ACCESS_USB、MODIFY_PHONE_STATE、READ_CALL_LOG、CALL_PHONE、LOCAL_MAC_ADDRESS、INTERACT_ACROSS_USERS、BLUETOOTH(_ADMIN)、ACCESS/CHANGE_WIFI_STATE，以及 `com.humaxdigital.projected.database.devicelist.READ_DATABASE|WRITE_DATABASE`（来自 ProjectedDB）。
- 组件：`activity.CarPlayActivity`(LAUNCHER)、两个 activity-alias `ProjectedEnabledActivity`(enabled=0) / `ProjectedDisabledActivity`(enabled=0xFFFFFFFF) 同指该 Activity（**这就是桌面图标的显隐开关**）、`CarPlayFirstConnectDialog`/`CarPlayUnsupportDialog`/`CarPlayRequestConnectDialog`/`CarPlayModalDialog`/`CarPlayIntentReceiver`（均 exported）、`notification.CarPlayNotificationService`、`notification.CarPlayCallConnectionService`、`service.CarPlayService`、`broadcast.CarPlayBroadcastReceiver`（监听 BOOT_COMPLETED / PHONE_STATE / `com.humaxdigital.automotive.mapauto.ROUTED` / ACTION_MODE_CHANGE_PHONEPROJECTION / GLOBAL_BUTTON）。
- `res/xml/carplay_keys.xml`：方向盘键位转发表（HOME 0、上一曲/下一曲 1、VOICE_ASSIST 2、CALL/ENDCALL 3）。

**`/system/app/AndroidAuto/AndroidAuto.apk`（33,463 B）**：package `com.humaxdigital.androidauto`（v23 / 00.00.22），同样 system uid、同样两个 alias 开关；带 `res/xml/usb_device_filter.xml`（0x18D1 Google / 0x04E8 Samsung / 0x22B8 Motorola / 0x0BB4 HTC / 0x0FCE Sony / 0x1004 LG）与 `res/xml/accessory_filter.xml`（AOAP：Android / Android Auto Sink）；权限含 `android.car.permission.CAR_SPEED / CAR_ENERGY / RECEIVE_CAR_AUDIO_DUCKING_EVENTS`、MANAGE_USB、READ_LOGS、RECORD_AUDIO。`classes.dex` 156 B。

**`/system/app/lxm-app-menu/lxm-app-menu.apk`（56,283,453 B）**：`classes.dex` 也是 156 B；体积来自 `lib/armeabi-v7a/libvosk.so` 8,279,808 B + `assets/model-ru-ru/*`（32.9 MB×2、15.9 MB、9.9 MB）——**俄语离线语音识别模型**（LADA/AVTOVAZ 系产品的复用件），不是"定制菜单业务代码"。

对照组：`ProjectedDB.apk` 有真 dex（`classes.dex` 3,524,400 + `classes2.dex` 1,719,532，含 `com.humaxdigital.projected.database.*` 全套：BootCompleteReceiver / LastModeDBHelper / LastModeJobIntentService / LastModeManager / LastModeService）；`vendor/app/HumaxCarlife/HumaxCarlife.apk` 有 3,635,800 B 真 dex。→ **"空壳"是专门针对 CarPlay / AndroidAuto / lxm-app-menu 这三个投射包做的处理，不是普遍去 dex。**

---

## 五、决定性反证：全机不存在 CarPlay 业务类

- 对整个 3 GB `system_emmc.img` 做 ASCII 扫描：`com/humaxdigital/carplay/activity/CarPlayActivity`、`.../service/CarPlayService`、`ProjectedEnabledActivity`、`com/humaxdigital/androidauto` 命中数 **全 0**。
- 定制 system 镜像里扫 `com.humaxdigital.carplay`、`com.humaxdigital.androidauto` 包名 ASCII 引用 **全 0**（这两个名字只以 UTF-16 出现在 AXML 清单里）。
- `/data/dalvik-cache/arm/` 只有 `system@app@ProjectedDB@…`（dex 82,608 / vdex 5,548,988）、`system@app@lxm-app-menu@…`（16,808 / **31**）、`system@app@BaiduAdapterService@…`（94,896 / 5,043,304）、`system@app@CarLensPickerApp@…`、`system@app@CarMapsPlaceholder@…`、`system@app@webview@…`——**没有 CarPlay / AndroidAuto 条目**（空 dex 无可预编译，佐证从未有代码）。
- `/data/app` 空；`/data` 里没有任何 license/device/carplay/payload 落地文件（只有百度 TTS 自带的 `license-etts-codriver.dat` 512 B，无关）。

---

## 六、原生投射引擎：能力齐全（这是好消息）

`vendor` 侧（`/vendor/lib`、`/vendor/bin`）：

| 文件 | 大小 | 关键内容 |
|---|---|---|
| `libsimfapple.so` | 154,152 | 完整 iAP2 栈；`SimfIAP2MessageAuthentication::requestAuthenticationCertificate` **硬编码 `open("/dev/i2c-3")`**，失败串 `Authentication Device Open Fail` / `getCertificate Fail`；`SimfAppleAuth::_i2c_transfer`；`kIAP2MsgWirelessCarPlayUpdate`、`kIAP2MsgDeviceTransportIdentifierNotification`、`kIAP2MsgDeviceUUIDUpdate` |
| `libsimfengine.so` | 205,060 | `ADMETA_OPTION_CARPLAY_KEYCHAIN_PATH=/run/media/rw/carplay/Library/KeyChains`、`ADMETA_OPTION_APPLEAUTH_URL` 默认 `i2c:///dev/i2c-1:16`、`SimfVFS::IsCarPlayDevice`、VFS `usb://*?vid=1452`(Apple 0x05AC)、传输库 `CreateNmeIAPOTGTransport` / `CreateNmeIAPUSBTransport` / `CreateAdmetaIAPBSATransport` |
| `libsimfhal.so` | 62,116 | `sys.usb.config` 切 `host` 与 **`carplay`** |
| `libsimfplugin.so` | 53,088 | JNI 桥（`Java_com_humaxdigital_automotive_phoneprojection_PhoneProjectionJNI_*` 126 个方法），`public.libraries.txt` 只登记它一个 |
| `libsimfsdk.so` | 336,832 | `ISimfAppleAuth::Open/QueryInterface/GetSerialNumber/GetChallengeResponse` |
| `libsimfmedia.so` | 108,924 | 媒体容器基础库 |
| `SimfSDKTestDataPort` / `auto_svc` | 37,072 / 24,052 | 测试与常驻服务 |

Java 侧：`/system/framework/android.humaxdigital.carlife.jar` 只有 200 B 空壳，真代码在 `oat/arm/android.humaxdigital.carlife.vdex`（1,567,980 B，含 19 处 `com/humaxdigital/automotive/phoneprojection`、82 处 `IAdmeta`）→ **JNI 包装类挂在 boot classpath 上，任何 app 都能直接引用**（这是原厂给 CarLife 用的通道，CarPlay 也能复用）。

其它已为 CarPlay 预留的基础设施：

- `HmxVcrm.apk`（classes2.dex）里的音量流名：`carplayBellVol / carplayMediaVol / carplayNaviVol / carplayPhoneVol / carplaySiriVol`（+ `carlifeMediaVol / carlifeNaviVol`）→ 5 路音量/闪避策略就位。
- `bt_setting.apk`（classes3.dex）：`[Carplay] BluetoothSocketThread - socket_init/listen()/run()`、`added carplay uuid test`、`carplay` 状态键 → **无线 CarPlay 的 BT 握手通道已实现**。
- `CarSettingsHumax.apk`（classes5.dex）里的 `projection` 只是 `MediaProjectionManager` 等通用 API，**没有 CarPlay 投影源逻辑**；「手机互联」页只列百度 CarLife，页面那三条互斥文案（禁用 BaiduCarLife 才能用 CarPlay/AA、CarLife 期间蓝牙音频不可用、运营商可能收费）是资源字符串。

---

## 七、把这些串起来：DRIVEMODS 的 CarPlay 是怎么"做出来"的

1. **产品层**：装四个包（CarPlay / AndroidAuto / ProjectedDB / lxm-app-menu），其中前三个是**只带清单和资源的壳**——桌面上因此"看得见图标"，点进去由系统按 `sharedUserId=android.uid.system` 拉起，但没有代码就只剩对话框。
2. **实现体**：不在包内，而是 **`/init` 新段的加载体**（26.4 MB，入口搬迁、RWX、无已知容器、xor/AES 常见组合解不开）。它需要 **`/.cryseed` + `/.region` + 许可证** 三者配合才能落成可用的 dex/jar。
3. **统一签名**：几乎所有 APK、`framework-res.apk`、各种 overlay 都被重签名（普遍 -4~30 KB）。这是为了让**新加的 CarPlay/AA 包能和其它系统应用同签名**，从而合法共享 `android.uid.system` 这个 uid（Android 9 上 sharedUserId 必须签名一致）。
4. **业务开关**：桌面图标靠清单 `activity-alias` 的 enabled 位 + `ProjectedDB` 的设备表 + `carplay_*` 状态键控制；`/data/.custom/.config`（16 MB 预分配）是配套的状态/配置落地区。
5. **原生层不动**：SIMF 栈、i2c-3 MFi 认证、`sys.usb.config=carplay`、BT 握手、5 路音量全是原厂自带，DRIVEMODS 一行没改（vendor 侧只有重签名）。

对照手册三档版本：**FULL**（定制固件 + 原厂 CarPlay + 原厂 AA + 全屏 CarLife）/ **ECO**（原厂固件 + CarPlay/AA + 全屏 CarLife）/ **APPS**（定制固件 + 全屏 CarLife）。本包是 FULL 的固件部分；CarPlay/AA 的"实现体"正是要靠 license 解锁的那段载荷。

---

## 八、对你目标（在模拟器/真车上真正跑起 CarPlay）的含义

- **模拟器里绝不可能点亮 CarPlay**：壳无代码、载荷要 license、MFi 认证要 i2c-3 上的真协处理器（我们只挂了个 607 B 证书的 stub，客机里也没人 `open("/dev/i2c-3")`）。
- **真车上想验证"到底能不能用"，最省事的一步是走官方许可流程**：插 U 盘拿 `device-id.bin` → 换 `device-license.bin` → 重启 → 看右上角白字；同时抓 `/data/.custom/` 与 `/data/dalvik-cache/arm/` 的变化（会出现 `system@app@CarPlay@…vdex` 之类条目）。**这一步能直接证实/否证"载荷在开机被解开"的判定**。
- **想静态拿下载荷**，下一步应该做的不是继续猜密码，而是**在 QEMU 里给 init 打桩**：hook `mmap2` 返回值 + 在搬运循环结束后 dump 那块 670 KB（以及后续所有 `write`/`mmap`），把"解出来的明文"直接抓在内存里。这比爆破密钥可靠得多。
- 之前那条"USB 以太网卡 + 同局域网 + DiPlay existing-LAN 模式"的路线仍然成立，且**与这套授权完全解耦**——不碰系统分区、不需要 license、不需要 MFi 芯片。

---

## 九、与另一份 AI 报告逐条对照

| 它的说法 | 本包实测 | 判定 |
|---|---|---|
| CarPlay 业务 dex 6.26 MB / 4192 类 | `CarPlay.apk` 的 `classes.dex` = **156 B**，全机 0 处 CarPlay 类引用 | ✗ 不适用本包 |
| AndroidAuto 8.29 MB / 6010 类 | 同上，`classes.dex` = **156 B** | ✗ |
| 定制菜单 1.91 MB / 1751 类 | `lxm-app-menu` 的 `classes.dex` = **156 B**，56 MB 是俄语 vosk 模型 | ✗ |
| 真业务 DEX 藏在 `/Init` 加密载荷 | `/init` 确实多出 26.4 MB RWX 段、入口搬到 `0x370000`、段体高熵无魔数 | ⚠ **方向对，形态不同**（载体是 `/init` 的 PT_LOAD 新段，不是"ZIP 里的 /Init 条目"） |

---

## 十、证据落盘位置

- 镜像：`qemu_work\dm\system_stage1.img`、`vendor_stage1.img`、`system_custom.img`、`vendor_custom.img`；整盘 `qemu_work\system_emmc.img`
- 抽出的包：`qemu_work\dm\{CarPlay,AndroidAuto,ProjectedDB,uSTAR,BaiduAdapterService}.apk`、`webview_s1.apk` / `webview_c3.apk`、`launcher_s1.apk` / `launcher_c3.apk`
- init：`qemu_work\dm\init_stage1.bin`、`init_stage3.bin`（29,504,564 B）、`initblob_00_ELF.bin`（`.gnu_debugdata` 解出的 mini-debug ELF，属原厂特性）
- 落盘区：`qemu_work\dm\data_custom_config.bin`（`/data/.custom/.config` 的 16 MB 全零样本）
- 索引：`qemu_work\dm_tree.tsv`、`dm\vendor_tree.tsv`、`dm\stage1_tree.tsv`、`dm\vendor_stage1_tree.tsv`
- 脚本：`dm_init_cmp.py`、`dm_init_diff2.py`、`dm_init_hdr.py`、`dm_dis_stub.py`、`dm_emu_init2.py`（Unicorn 打桩）、`dm_xor_scan.py`、`dm_try_decrypt2.py`、`dm_diff_focus.py`、`dm_vendor_diff.py`、`dm_launcher2.py`、`dm_webview.py`、`dm_udata3.py`
