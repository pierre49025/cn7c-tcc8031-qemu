# 固件 CarPlay 支持分析（DN8C / TCC8031，Android 9）

结论先说：**平台层是"CarPlay 就绪"的，产品层没把它启用**。系统里有一套完整的 CarPlay
接入件（内核 iAP2 gadget、vendor 原生 iAP2/CarPlay 栈、system_server 的挂接状态机、设置里的
投射选择项、桌面的 CarPlay 按钮图），但真正用来跑 CarPlay 的那个客户端应用在这个版本里是**空壳且
根本没有被安装**，同时设备树里没有 MFi 认证芯片节点。所以实物车机上插 iPhone 不会进 CarPlay，
默认走的是百度 CarLife。

## 1. 有的部分（平台能力）

| 层次 | 证据 | 说明 |
| --- | --- | --- |
| 内核 | `drivers/usb/gadget/function/f_iap2.c`、`f_iap2_ext_acc.c`（内核镜像里有对应符号与日志串，共 46 处 `iap2`） | iAP2 / iAP2 扩展配件两个 USB gadget function，加 `iap`（iAP1）驱动 |
| 内核启动脚本 | `/vendor/etc/init/init.tcc803x.usb.rc` | 预建 `iap2`、`iap2_ext_acc`、`ncm`、`uac2` 等 function；有 `sys.usb.config=carplay` 与 `carplay_connect` 两组配置（`ffs.usb0` + `ncm.usb0`）——正是 CarPlay 有线链路所需（iAP2 走 USB，视频走 NCM 以太网） |
| 原生库 | `/vendor/lib/libsimfapple.so` | iAP2 全栈：Identification、EAP 会话、HID、OOB 蓝牙配对、车辆状态、导航指令、语音助手；能力位 `support_carplay`、`eap_app_supports_carplay`、消息 `kIAP2MsgWirelessCarPlayUpdate` |
| 原生库 | `/vendor/lib/libsimfsdk.so` | CarPlay 元数据：`ADMETA_CARPLAY_DISPLAY_EDID`、`CARPLAY_DISPLAYS`、`DISPLAY_HEIGHT_PHYSICAL`、`CARPLAY_AUDIO_*`、`CARPLAY_BLUETOOTH_ID` 等 |
| 原生库 | `/vendor/lib/libsimfengine.so` | `SimfVFS::IsCarPlayDevice()`、`/run/media/rw/carplay/Library/KeyChains`（AirPlay/CarPlay 授权 keychain 落盘路径）、`USB_REMOVE Carplay Device` |
| 原生库 | `/vendor/lib/libsimfplugin.so` | 投射插件层，JNI 类名 `com.humaxdigital.automotive.phoneprojection.PhoneProjectionJNI`（`CreateIAP`/`CreateDataPort`/`CreateVFS`） |
| Framework | `/system/framework/oat/arm/services.vdex` | `android.hardware.usb.action.CARPLAY_DEVICE_ATTACHED/DETACHED`、`entering USB Carplay mode`、`carplay_connect`、`carplay_state`、`carplayAttached/carplayDetached` |
| 设置 | `/vendor/priv-app/HumaxSetupCN7c` | 投射项可选 `CarPlay / AndroidAuto / BaiduCarlife / TingBan`，且有明确文案 **“To use CarPlay and/or AndroidAuto, you must disable BaiduCarlife”** |
| 桌面 | `/vendor/app/HumaxLauncher` | 底栏按钮图 `ho_btn_menu_theme_N_carplay_d/n.png` |
| 工程菜单 | `/system/app/lxm-app-menu` | 开关项 "Fix CarPlay call microphone / call volume"、CarPlay 相关 TTL / IPv6 选项 |

## 2. 缺的部分（产品没启用）

- `/system/app/CarPlay/CarPlay.apk`（`com.humaxdigital.carplay` 0.44）只有 37 KB：`classes.dex` **156 字节**（空 dex），
  **没有 oat/vdex**（对比 `Music` 这类真有代码的应用都有 `oat/arm/*.odex+.vdex`）。清单里还写着 `android:testOnly="true"`。
- 运行时实测（QEMU 客机）：`pm list packages` 共 126 个包，**没有 carplay**；`pm path com.humaxdigital.carplay` 无输出。
  同样地 `AndroidAuto.apk`（`com.google.android.projection.gearhead` 之外的自制壳）也是 156 字节空 dex。
- 全镜像搜索 `com/humaxdigital/carplay`、`com/humaxdigital/automotive/phoneprojection` 的类名：0 命中 ——
  也就是说 `libsimfplugin` 暴露的那套 JNI 没有任何 Java 侧调用者。
- 设备树（`main.dtb`）里没有 MFi 认证芯片节点（`cp2`/`cp3`/`mfi` 全无），只有无关的 `hdmi_hdcp22`。
- 设置里的 CarPlay 选项与桌面按钮图属于"同一套平台代码给多个车型/地区版本复用"，中国版把 CarLife 作为出货投射。

## 3. 想在这台机器上真的跑 CarPlay，缺什么

1. **CarPlay 客户端本体**：含 `com.humaxdigital.automotive.phoneprojection` 的 APK（真正 `System.loadLibrary("simfplugin")`
   并驱动 `libsimfapple` 的那一层），本镜像没有。
2. **Apple 授权物料**：CarPlay/AirPlay 的 keychain 与 MFi 认证（软件授权或板上认证芯片）——本机两者都不存在。
3. **USB 通道**：把 `sys.usb.config` 切到 `carplay` / `carplay_connect`，并且关掉 CarLife（设置里的互斥条件）。
   注意我们现在的 QEMU 用的是 `main_nousb_3584.dtb`（dwc_otg 被 disable），gadget 根本不会起来，
   所以模拟器里连"插入 iPhone"这一步都无法复现，必须在补了 USB gadget 模型的 dtb/机器上验证。

## 4. 复现本结论的取数命令（都在 `qemu_work\` 下）

```powershell
# 全盘文件名清单 + 关键词过滤
python fw_names.py system "(carplay|airplay|iap2?|apple|mfi)"
python fw_names.py vendor "(carplay|airplay|iap2?|apple|mfi|auth|usb|hid)"

# 直接扫二进制里的字符串（不看文件名）
python fw_scan.py vendor "/lib/","/bin/","/etc/" "AirPlay,CarPlay,carplay,iap2,iAP2,Apple"

# 解出单个文件 / 看某个 apk 的清单与字符串
python fw_get.py vendor "/lib/libsimfapple.so" simfapple.so
python apk_dump2.py qemu_work\CarPlay.apk "(carplay)"

# 客机侧（需 VM 已 boot_completed）
pm list packages > /data/local/tmp/pk.txt      # 之后 grep carplay /data/local/tmp/pk.txt
pm path com.humaxdigital.carplay
```
