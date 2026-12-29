# 怎么调用车机原生的 CarPlay 能力

先说结论：**原生的"能力"分三段，只有中间那段是能调的，两头都是死的**——

- 头（应用层）：`/system/app/CarPlay/CarPlay.apk` 是**空壳**，`classes.dex` 只有 156 字节，一个类都没有 → 调不动。
- 中（中间件层）：`libsimfplugin.so` 是 Humax **Admeta** 宿主的 JNI 绑定，126 个导出函数，**而且在 `/vendor/etc/public.libraries.txt` 白名单里（全文 17 字节，就一行）** → **任何 /data 应用都能 `System.loadLibrary("simfplugin")`**，这是唯一的正门。
- 尾（硬件层）：`libsimfapple.so` 要打开 `/dev/i2c-3` 上的 **Apple MFi 认证协处理器**才能认证 → **这颗芯片在不在，决定原生路线生死**。

下面逐条给证据和可执行步骤。

---

## 一、原生能力到底由什么构成（本次全部从镜像里取的原件核对）

| 层 | 文件 / 位置 | 实测 | 缺不缺 |
|---|---|---|---|
| 中间件宿主（JNI 门） | `/vendor/lib/libsimfplugin.so` | 53,088 B，SONAME `libsimfplugin.so`，**126 个 `Java_com_humaxdigital_automotive_phoneprojection_PhoneProjectionJNI_*` 导出**（SWIG 生成，字符串里还有 `initialize(J)V`） | ✅ 在 |
| 依赖 | `DT_NEEDED` | `libsimfmedia.so`、`libsimfengine.so`、`libsimfsdk.so`、**`libusb.so`**、liblog/libc++/libc/libm/libdl —— 其中 `libusb.so` 实测在 `/vendor/lib/libusb.so`（74,152 B），同命名空间，可解析 | ✅ 齐 |
| SDK / 引擎 / HAL | libsimfsdk.so 336,832、libsimfengine.so 205,060、libsimfhal.so 62,116 | 有 `ADMETA_CARPLAY_*` 全套（audio formats/latency/streamtype）、`ADMETA_OPTION_CARPLAY_WIFI_TRANSPORT_NAME`、`ADMETA_METANAME_*` | ✅ 在 |
| 认证（Apple） | `/vendor/lib/libsimfapple.so` 154,152 | 字符串：`AuthDevice`、`AuthenticationCertificate`、`AuthenticationChallengeResponse`、`AuthenticationSerialNumber`、`AuthenticationStatus`、`CertificateEPvjPj`；路径 `/dev/i2c`（运行时拼成 `/dev/i2c-3`） | ✅ 代码在，**芯片待判** |
| 公共库基础 | `/vendor/lib/libsimfmedia.so` 108,924 | 只有 `SimfMedia::Config/Dictionary/Array/String` 这类基础工具，**不是 H.264 解码器** | ⚠️ 解码/渲染在原厂 app 里 |
| 传输（USB） | `/vendor/etc/init/init.tcc803x.usb.rc` | `on property:sys.usb.config=carplay` → `iap_ncm`（`iap2.usb0`+`ncm.usb0`）+ UDC `11980000.dwc_otg`；`carplay_connect` → `ifup ncm0` | ✅ 在 |
| 应用层 | `/system/app/CarPlay/CarPlay.apk` 37,480 / `classes.dex` 156 | `sharedUserId=android.uid.system`、`testOnly=true`、min/target 28；`CarPlayActivity` 带 LAUNCHER（无 `exported` 属性，targetSdk 28 下默认 **true**）、`ProjectedDisabledActivity`(enabled=true)/`ProjectedEnabledActivity`(enabled=false) 两个 alias、4 个 `exported` 对话框 Activity、`CarPlayService`(exported, `INTERACT_ACROSS_USERS`)、通知监听 + telecom 连接服务、`CarPlayBroadcastReceiver`(BOOT_COMPLETED / GLOBAL_BUTTON / `ACTION_MODE_CHANGE_PHONEPROJECTION` / `mapauto.ROUTED`) | ❌ **契约在、字节码没了** |
| 属性 | `/vendor/build.prop` | 没有任何 carplay/mfi/projection 开关（只有 `persist.vendor.humax.*`） | — 投影状态是运行时由 app 驱动的 |

另外一个关键旁证：`libsimfplugin.so` 里那串常量包含 `com.baidu.lbs.CarLife`、`AdmetaUSBComponent`、`AdmetaHIDRemote`、`BHDN_T3002C`、`DN8c`、`HYUNDAI`、`MAHINDRA`、`REV1.0`。
→ **Admeta 是个通用插件宿主**：同一个 `libsimfplugin` 既能挂百度 CarLife 插件，也能挂 Apple CarPlay 插件，插件目录靠 `IAdmetaConfig_SetPluginDirectory` 指定。这就是"原生能力"真正的形态。

---

## 二、五条"调用"路子，逐条判死刑或判活

| # | 路子 | 具体做法 | 判定 |
|---|---|---|---|
| 1 | **`am start` 唤醒空壳** | `am start -n com.humaxdigital.carplay/com.humaxdigital.carplay.activity.CarPlayActivity`（它是 exported，且带 LAUNCHER） | ❌ **必崩**。activity 类根本不存在（dex 156 B 无类），系统会 `ClassNotFoundException`。这条只是把招牌挂在那儿 |
| 2 | **只掰系统属性** | `setprop sys.usb.config carplay` | ⚠️ 只拉起 gadget（iap2.usb0+ncm.usb0）。**没有协议栈应答 iAP2 识别**，iPhone 侧会判定"设备不响应"→ 退回充电。属性是必要条件，不是调用手段 |
| 3 | **改投影状态广播/数据库** | 发 `ACTION_MODE_CHANGE_PHONEPROJECTION`、写 `projected.database`（`projected.database.READ/WRITE_DATABASE`）、把 `ProjectedEnabledActivity` 变 enabled | ⚠️ 只能让设置页/桌面认为"CarPlay 可用"，画面依旧出不来 |
| 4 | **走 JNI 门，自写壳** | `/data` 或 priv-app 里 `System.loadLibrary("simfplugin")`，建同名同包 Java 类 `com.humaxdigital.automotive.phoneprojection.PhoneProjectionJNI`，按 126 个方法名声明 native，驱动 Admeta 生命周期 | ✅ **唯一可行**，但有三个硬条件（见第三节） |
| 5 | **抽取参数打包 APK 自实现** | — | ❌ 之前已论证过：签名/权限/芯片/库可见性四层，装不上也跑不通 |

第 4 条之所以可行，是因为 **`/vendor/etc/public.libraries.txt` 只有 `libsimfplugin.so` 这一行** —— Android 8+ 的 vendor public library 白名单，意味着 linker namespace 限制对**普通应用**也放行这个库（它的 `DT_NEEDED` 兄弟库在同一个 namespace 里，会一并解析）。

---

## 三、要写"壳"，链条长这样（每步都有验证点）

```
你的壳 APK（priv-app 或 /data 探针）
   │  System.loadLibrary("simfplugin")
   ▼
libsimfplugin.so  (SWIG JNI → Admeta C++ API)
   │  CreateConfig → IAdmetaConfig_SetPluginDirectory(/run/media/rw/simf 或 /vendor/lib)
   │  CreateMetapool / CreateVFS / CreateUTF8 / CreateEventQueue
   │  CreateIAP → IAdmetaIAP_Open(path) → RequestAppLaunch / StartPowerUpdates
   ▼
libsimfsdk.so  +  libsimfengine.so  +  libsimfhal.so
   │   读 ADMETA_METANAME_* / ADMETA_CARPLAY_* 元数据；sys.usb.config=carplay 走 iap2.usb0/ncm.usb0
   ▼
libsimfapple.so  ──  openAuthDevice("/dev/i2c-3")  ──►  【Apple MFi 协处理器】
   │              AuthenticationCertificate / AuthenticationChallengeResponse / AuthenticationSerialNumber
   ▼
iPhone 认证通过 → H.264 视频流 / 音频 / 触摸回传
   ▼
   ✗ 这一段原本由被挖空的 CarPlay.apk 负责：MediaCodec 解码 + Surface/窗口 + 音频路由 + 触摸上报
     （libsimfmedia.so 只提供 Config/Dictionary 这类基础类，不含解码器）
```

### 126 个 native 方法按前缀分组（完整清单见 `carplay_jni_names.txt`）

| 前缀 | 数量 | 用途 |
|---|---|---|
| `IAdmetaMetapool_*` | 25 | 元数据池（`AddItem`/`GetItem`/`GetText`/`GetUint32`/`Read`）——**CarPlay 的参数全从这里喂进去** |
| `AdmetaIAPPowerUpdate_*` | 18 | iAP2 充电/电量上报（valid/value 成对） |
| `IAdmetaVFS_*` | 9 | 虚拟文件系统（`Open`/`Watch`/`Close`/`Enable`） |
| `IAdmetaConfig_*` | 8 | `GetVersion`/`SetLogLevel`/`SetLog`/`SetPluginDirectory`/`GetDefaultFolders`/`native_SetAssetManager` |
| `IAdmetaDataPort_*` | 8 | 数据口 `Open/Read/Write/Cancel/Enable/Close` —— 真的搬音视频流的地方 |
| `IAdmetaIAP_*` | 8 | `Open`/`RequestAppLaunch`/`StartPowerUpdates`/`StopPowerUpdates` |
| `AdmetaMetaAttributes_*` / `AdmetaIAPConfig_*` / `AdmetaIAPAttributes_*` | 17 | 属性读写（`iap2_file_transfer_session_version`、`transport_options`、`identify_config`） |
| `Create*` | 7 | `CreateConfig/DataPort/EventQueue/IAP/Metapool/UTF8/VFS` 七个工厂 |
| `new`/`delete` | 12 | SWIG 包装的构造/析构 |
| `AdmetaVersion_*` / `ErrorToString` / `IAdmetaUnknown` | 6 | 版本与错误串 |

### 动手时的两个坑（务必先知道）

1. **签名必须对**。SWIG 的 JNI 是按**方法名 + 参数类型**取参的，Java 侧声明成 `int f(long)` 而 native 里按 `jint` 读，会静默错位或 SIGSEGV。126 个函数的签名得靠反汇编 SWIG wrapper（每个函数开头那几条 `GetLongField`/`GetObjectClass`/`NewStringUTF` 就是参数类型指纹）逐个还原——这是这条路线最大的体力活。
2. **要系统权限**。原厂 app 是 `sharedUserId=android.uid.system` + `MANAGE_USB` + `INTERACT_ACROSS_USERS`。`sharedUserId=system` 需要**平台签名**，本固件 `release-keys`（不是 test-keys），我们拿不到私钥 → **不能做 uid.system**。可行的替代是 **priv-app**（拿 `MANAGE_USB` 这类 `signature|privileged` 权限），`INTERACT_ACROSS_USERS` 只有单用户场景才不需要。

---

## 四、决定生死的那一颗芯片：i2c-3 上的 MFi 协处理器

- 代码侧铁证：`libsimfapple.so` 里 `openAuthDevice` 打开 `/dev/i2c-3`，走 `AuthenticationCertificate` / `AuthenticationChallengeResponse` / `AuthenticationSerialNumber` —— 这是 **Apple MFi 2.0C 协处理器**的指令集（通常 I2C 地址 0x10/0x11）。**证书私钥烧在芯片里，不可导出、Apple 不给第三方签** → 没有芯片，认证 100% 失败，且**没有软件替代方案**。
- DTB 侧（`main_rt.dtb`，698 节点）：`/i2c@16330000` 就是 **bus 3**，`status=okay`、`clock-frequency=100 kHz`，**但没有任何子节点**；对比 bus 2 上有 `ga657x@5d`（触摸）和 `serializer@0c`。
- 但注意：`libsimfapple` 用的是**裸 i2c-dev**（`/dev/i2c-3` + ioctl），**不需要 DT 节点**也能访问芯片。所以 **DT 没节点 ≠ 没芯片**，必须实测。
- 我的强疑点：中国版 `CN7C.CHN`，设置页只列百度 CarLife、`CarPlay.apk` 被抽成空壳、`ProjectedEnabledActivity` 默认 `enabled=false` —— 典型"软件留着、硬件/授权砍掉"的形态。**若真装了芯片，原厂没必要把 APK 挖空**。

**30 秒判定法（真车，需 root）**

```sh
ls -l /dev/i2c-3                     # 存在即可访问
# 二选一：
i2cdetect -y 3                       # 看 0x10 / 0x11 有没有回应（无工具时见下）
dmesg | grep -i -E 'mfi|auth|coprocessor'
```

固件里我查过：`/vendor/bin` 只有 `lsusb`，**没有 i2c-tools**，也没有任何 mfi/apple 驱动（因为走 i2c-dev，本来就不需要驱动）。
→ 要么推一个 `i2cdetect` 进去，要么走下面的探针 APK。

---

## 五、建议的验证顺序（先花 30 分钟，别先写壳）

**G0 探针（0 风险）**：装一个只做 `System.loadLibrary("simfplugin")` 的 APK（工程已给：`carplay_probe/`）。
- 加载成功 → 说明 public.libraries 这扇门真的开着，原生路线有戏；
- `UnsatisfiedLinkError`（缺 libusb / namespace 拒绝 / JNI_OnLoad 失败）→ 原生路线当场死，直接转 CarUp。

**G1 芯片（决定性）**：`i2cdetect -y 3` 看 0x10/0x11。
- 有回应 → 继续写壳，值得投入（目标是"用 Apple 真证书、身份合法、能进原厂 UI 集成"）；
- 无回应 → 原生路线终结，**CarUp（offline-mfi 软件认证）是唯一现实解**，这也是我们上一轮已经拼好的链。

**G2 才写壳**：按 `CreateConfig → Metapool → VFS → CreateIAP → Open` 的顺序搭，每步用 `ErrorToString` 打日志。

---

## 六、如果只是想"在模拟器里把原生链路跑通"（研究用）

可以在 QEMU 侧给 i2c-3 加一个 **MFi 协处理器模型**：

- 挂 `i2c@16330000` 的从机 0x10，实现 `GetCertificate` / `ChallengeResponse` / `GetSerialNumber` / `GetStatus` 四条命令（协议是公开的 MFi 2.0C）；
- 证书直接拿 CarUp 包里的 `assets/offline-mfi/certificate.p7b` + `identity.pk8` 顶上，让它"看起来像一颗真芯片"；
- 这样 `libsimfapple` 的认证链就能在模拟器里走通，配合空的 `sys.usb.config=carplay` gadget，可以验证 Admeta 壳的调用顺序是否正确。

**注意**：这只证明"我们的壳写对了"，对真车毫无帮助 —— 真车没芯片就是没芯片，模拟器里造出来的芯片不能搬到车上。

---

## 七、结论一句话

**原生 CarPlay 的"门"是 `libsimfplugin.so`（白名单里的 Admeta JNI），"钥匙"是 i2c-3 上的 MFi 芯片，"房子里的家具"（解码/窗口/音频/触摸）原厂已经把家具搬空了、得自己买。**
先做 G0+G1 两个探针；芯片不在，就别在原生这条路上耗，CarUp 那条链才是能上屏的。

---

*本文所有数据均为本次从 `system_emmc.img`（system 偏移 1048576 / vendor 偏移 0x60100000）与 `main_rt.dtb` 直接读取，脚本：`fw_get.py`、`elf_needed.py`、`ls_simf_libs.py`、`dtb_i2c_all.py`、`carplay_jni_names.txt`。*
