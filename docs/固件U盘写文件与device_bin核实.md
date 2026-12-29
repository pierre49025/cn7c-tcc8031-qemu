# 核实：刷完 stage-3 首次开机插 U 盘会写 `device.bin`？

- 核实对象：`D:\study\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE.zip`
- 核实方式：离线字节级扫描（不依赖模拟器），四层全覆盖
- 结论：**这份 RELEASE 包里不存在“往 U 盘写 device.bin”的代码**。这台车确实有“插 U 盘读/写文件”的能力，但文件名和用途不是传闻说的那样。

## 1. 扫描范围与结果（命中数）

| 层 | 内容 | 扫的对象 | `device*.bin/dat/txt/csv/json` 命中 |
|---|---|---|---|
| stage-1 | `bhcn_t3103c_micom.suf`（6.3 MB，HIUF 容器） | 原始字节 + 串流跨块 | 0 |
| stage-1 | `bhcn_t3103c_bootloader.suf`（1.4 MB，HIUF 容器） | 同上 | 0 |
| stage-1 | `bhcn_t3103c_update.suf`（854 MB，base OTA ZIP） | system 476.8 MB + vendor 246.8 MB 全量解包后逐文件、逐 APK 内 dex | 0 |
| stage-2 | `bhcn-t3103c_flash_tool.exe`（27 MB） | 原始字节 + 串流跨块 | 0 |
| stage-3 | `bhcn-t3103c_update_custom.suf`（1005 MB，定制 OTA ZIP） | system 685.3 MB + vendor 323.0 MB 全量（2584 个文件） | 0 |

补充佐证：固件里出现的 `.bin` 字面量合计 **83 个**，全部是固件/模型/统计类文件（`ble_fw.bin`、`telit_modem_fw.bin`、`camera_fw.bin`、`modemfw.bin`、`a7s_log.bin`、`r5_log.bin`、`netstats*.bin`、`batterystats.bin`、Mapauto/输入法模型 `cfg.bin` 等），**没有任何 `device.bin`**。

## 2. 这台车实际会“碰 U 盘”的三处真实逻辑

### (1) `/system/bin/copy_log.sh` —— 诊断日志导出（最接近传闻）
```
LOGDIR=/storage/emulated/0/copy_log
USBUUID=`blkid -t TYPE=vfat -sUUID -ovalue`
USBIDRSA=/storage/${USBUUID}/CCS_DB_PROV/id_dropbear.txt
```
- 用 `blkid` 取 FAT32 U 盘的 UUID，按 UUID 定位挂载点；
- `capmem` 抓内存转成 `a7s_log.bin`（0x94900000，128 KB）、`r5_log.bin`（0x74240000，2 MB）；
- `svmtool` 抓图 `cam_capture_org.jpg` / `cam_capture_scr.jpg`；
- 若 U 盘上存在 `CCS_DB_PROV/id_dropbear.txt`（SSH 私钥），则 `dbscp` 到 `root@192.168.0.2` 拉 `modem_var_logs/`、`modem_stor_files_backup/`；
- 末尾写 `/sys/devices/platform/lcd/dump_serdes_reg`（串解串器寄存器 dump）。

→ 会往 U 盘/共享目录落 **`*_log.bin` + jpg + modem 日志**，不是 `device.bin`。

### (2) `/system/app/TelechipsSystemUpdater` —— U 盘升级（只读不写）
vdex 中字面量：`From External USB Storage`、`/usb/update.zip`。即扫描外接 U 盘的 `/usb/update.zip` 做整包升级，不产出文件。

### (3) `/system/priv-app/Diagnosis`（9.7 MB）—— 工厂/诊断模式
字面量含 `DTCUsbStorageTest`、`FactoryUSBTest`、`DIAG_USB_FAULT`、`DIAG_ROUTINE_START_USB/COMPLETE_USB`、`ACTION_USB_UPDATE_STARTED/STOPPED/REBOOT`、`FACTORY_TMD_USB`。
→ 工厂流程会做 U 盘存储自检与“U 盘升级”广播，仍没有 `device.bin` 这个名字。

## 3. 值得注意的一条真设计：`CCS_DB_PROV`
`CCS_DB_PROV` 在整个固件里只出现在 2 个地方：
- `copy_log.sh`（读 `id_dropbear.txt`）；
- `vendor/app/HumaxBluelink/HumaxBluelink.apk` 的 dex：`CCS_DB_PROVISION_VALUE_SET`、`CCS_DB_PROVISION_VALUE_CHANGED`、`CCS_DB_APN_MODEM_SET`、`CCS_DB_SERVICE_STATUS_*`、`CCS_DB_PROVISIONING_VALUE_CHANGED` 等一整套通知常量。

说明：该固件确实设计了“用 U 盘目录做 CCS（车联网/远程车控）设备绑定与授权”的通道（`CCS_DB_PROV` 目录 + dropbear 私钥），属于蓝铃/远程服务侧；**与 CarPlay / AndroidAuto 无关**，也**没有 `device.bin` 字面量**。

## 4. 与 CarPlay 结论的关系
`/system/app/CarPlay/CarPlay.apk` 与 `/system/app/AndroidAuto/AndroidAuto.apk` 都是 37 KB 左右的空壳（classes.dex 仅 156 B、`android:testOnly="true"`），`pm list packages` 里也没有对应包。即使真车插 U 盘生成某种绑定/授权文件，也变不出这两个功能——它们在本固件是产品层面未启用的占位。

## 5. 想彻底定论，只能在真车上做（模拟器做不了）
模拟器只有一路 SDHCI（挂 eMMC），没有 USB host 通路，插 U 盘这条路在 QEMU 里跑不出来。真车验证三步：
1. 准备 FAT32 U 盘（根目录留空），刷完 stage-3 后**首次开机**插入，等 2–3 分钟；
2. 拔下在电脑上看：根目录 / `CCS_DB_PROV/` / `hmx_log/` 里出现了什么文件名（是否真有 `device.bin`，还是 `a7s_log.bin`、`r5_log.bin`）；
3. 同时抓日志：`logcat -b all | grep -iE "CCS_DB|PROVISION|usb.*bin"`，能直接看到是哪个进程写的。

## 6. 局限说明
以上是**字面量级**证据：如果某个 native 进程用两段字符串拼出文件名（`"device"` + `".bin"`），或文件名来自运行时数据（序列号、VIN），字面量扫描会漏。要排除这种可能，只能靠第 5 节的真车实测/抓 logcat。另外，如果传闻来自**别的车型或别的定制版本**（本包是 `CN7C.CHN.SOP.T.V1.0.220924`，T3103C 平台），那需要在对应的包上重扫。

---

# 附：stage-3 里有没有“离线授权文件”（CarPlay / AndroidAuto）

## 阶段三包体清单（全部成员）
| 大小 | 成员 | 性质 |
|---|---|---|
| 685.3 MB | `system.new.dat.br` | system 镜像（block-based OTA 数据） |
| 323.0 MB | `vendor.new.dat.br` | vendor 镜像 |
| 291 KB | `recovery_mcuif_svc_static` | MCU 接口 recovery 服务（静态链接） |
| 1.3 MB | `META-INF/com/google/android/update-binary` | OTA 执行器 |
| 1 KB | `updater-script` | 只做 block_image_update + format userdata/cache |
| — | `system/vendor.transfer.list`、`*.patch.dat` | OTA 映射/补丁占位 |
| — | `compatibility.zip` | VINTF 兼容性矩阵 |
| — | `CERT.SF` / `CERT.RSA` / `MANIFEST.MF` | **OTA 包自身签名**，不是功能授权 |

结论：**包内没有任何 license / 激活码 / MFi 证书 / 密钥文件**。

## system + vendor 里与“证书/授权”字面相关的全部文件（同名正则匹配，共 9 个）
```
   1081  /system/etc/security/otacerts.zip      ← AOSP OTA 验签公钥（系统升级用）
  16719  /system/priv-app/Provision/Provision.apk            ← AOSP 初始化向导
  3684 KB/system/priv-app/ManagedProvisioning/…              ← AOSP 企业设备配置
  33463  /system/app/AndroidAuto/AndroidAuto.apk             ← 空壳
  37480  /system/app/CarPlay/CarPlay.apk                     ← 空壳
```
vendor 分区：**0 个**。

## 真正决定“有没有 CarPlay / AA”的东西：运行时开关，不是文件
来自 `/system/framework/oat/arm/android.humaxdigital.carlife.vdex`（Humax 的 PhoneProjection 扩展）：
- Car API 配置常量：`android.extension.car.PHONE_PROJECTION_CARLIFE_ENABLE`、`…_ENABLE_DEFAULT`、`android.extension.car.ADVANCED_SWMB_PHONEPROJECTION`、`…_DEFAULT`
- 方法/信号：`isCarPlayEnabled()`、`saveProjectionStatus`、`TP_CMD_CLU_CARPLAY`、`TP_EVT_CLU_CARPLAY`、`ID_RX_CLU_CARPLAY`、`TP_TYPE_CARPLAY`、`IAP_OPEN_FOR_CARPLAY`
- 音量档常量一族：`AUDIO_VOLUME_STEP_{MIN,DEFAULT,MAX}_CARPLAY_{MEDIA,NAVI,SIRI,PHONE,PHONE_RING,ALERT}`

即：投射源是**按运行时可用性注册**的（CarService 侧的 enable 配置 + 对应 APK 是否存在/可用），所以设置页只列出 CarLife 一行；没有“放个授权文件就解锁”的读文件路径。

## 三个“看起来像授权入口”的空壳
| APK | 大小 | classes.dex |
|---|---|---|
| `/system/app/CarPlay/CarPlay.apk` | 37,480 B | 156 B（空） |
| `/system/app/AndroidAuto/AndroidAuto.apk` | 33,463 B | 156 B（空） |
| `/system/app/lxm-app-menu/lxm-app-menu.apk` | 56,283,453 B | **156 B（空）** |

`lxm-app-menu` 是工程/悬浮菜单，资源里有 `buttonCarPlay`、`buttonAndroidAuto`、`Disable CarLife in order to enable Android Auto and CarPlay`、`CarPlay fullscreen`、`Fix CarPlay call microphone/volume`、`checkCarPlayCallMicFix1` 等，但**没有代码**，只是一堆翻译资源（`res/Sp.txt`、`res/Vc.txt`）。也就是说这条产品线里连“打开 CarPlay 的菜单”都被剥成空壳了。

## 与“授权”最接近的真机制：Bluelink 激活状态（在 persist，不在刷机包）
同一份 vdex 里有一组持久属性：
```
persist.vendor.humax.bluelink.activate.status
persist.vendor.humax.bluelink.activate.last
persist.vendor.humax.bluelink.authority.{rvp,qfb,fdg,aou,lsc,eou,rfc}
```
这是远程车控（Bluelink/CCS）的**激活与权限状态**，存放于 `persist` 属性区，OTA 不触碰。真实设备的 fstab 也印证有独立分区：
- `/vendor/etc/fstab.tcc803x`：`cache`、`userdata`、`misc`，以及 `voldmanaged=usb:auto`、`sdcard1:auto`
- `/vendor/etc/fstab.tcc803x.sest`：`/dev/block/platform/bdm/by-name/sest → /mnt/vendor/sest`（TZOS 安全存储）

stage-3 只写 system/vendor 并 `format` userdata + cache，所以**出厂按车绑定的数据（persist / sest / misc）都不在刷机包里**。如果真车上存在“离线授权”，它只可能在这些分区，由工厂/首次激活写入，与 CarPlay 无关。

## 一句话
stage-3 不存在任何“离线授权文件”；CarPlay / AndroidAuto 的缺失是**产品层未启用**（APK 空壳 + 菜单空壳 + 平台侧只有开关常量），不是缺一张证书。要启用，得换带实现的 APK 并补平台侧支持（`main.dtb` 无 MFi 节点、`libsimfapple.so` 无上层调用者，这两点早前已核）。

> 追加复核（2026-12-28 晚）：上面“平台侧只有开关常量 / libsimfapple.so 无上层调用者”的说法需要修正 —— `/vendor/lib/libsimfapple.so`（154,152 B）本身就是**完整的 iAP2 + MFi 认证实现**，详见下一节。缺的是产品层 App 与硬件认证芯片。

---

# 附二：三层固件各自装什么，CarPlay 的调用链到底落在哪

## 三层包的分工（实测）
| 层 | 内容 | 作用 |
|---|---|---|
| stage-1 | `bhcn_t3103c_micom.suf`（6.3 MB, HIUF）、`bhcn_t3103c_bootloader.suf`（1.4 MB, HIUF）、`bhcn_t3103c_update.suf`（854 MB, OTA） | 铺**平台底座**：MCU 固件、引导、system 476.8 MB + vendor 246.8 MB、boot.img 6.8 MB、a7s_boot 4.3 MB、a7s_root 29.2 MB（cpio, 476 条目）、dtb/dtbo、splash 5 MB、bootanim 26.4 MB、BLE/模块 modem 固件 |
| stage-2 | `bhcn-t3103c_flash_tool.exe`（27 MB） | PC 端**刷写器**，只负责把镜像写进 eMMC；不含 Android 代码，也不含任何授权 |
| stage-3 | `system.new.dat.br` 685.3 MB + `vendor.new.dat.br` 323.0 MB + `recovery_mcuif_svc_static`，随后 `format` userdata、cache | **项目/车型定制层**：覆盖 system/vendor，格 data/cache；车型差异（App 组合、配置）都落在这里 |

包内三个 stage 都不"生成"授权；功能只取决于镜像里装了什么 + 硬件上有没有对应芯片。

## CarPlay 的真实调用链（`/vendor/lib/libsimfapple.so`）
```
USB:   usb://*?vid=1452            ← Apple VID 0x05AC(=1452)，libusb 枚举 Apple 设备
iAP2:  kIAP2MsgWirelessCarPlayUpdate / kIAP2MsgUSBDeviceModeAudioInformation
       kIAP2MsgRequestAccessoryWiFiConfigurationInformation / RequestVoiceOverConfiguration
认证:  SimfAppleAuth::openAuthDevice("/dev/i2c-3")   ← MFi 认证协处理器挂在 I2C-3
       getCertificate / getCertificateLength / getSerialNumber
       _controlAuthentication(CoProc_Control) / _setChallengeData /
       getChallengeResponse / _getAuthenticationStatus / _i2c_transfer
能力:  support_carplay = 0x%08x
       ADMETA_METANAME_IAP_SUPPORTS_CARPLAY / ADMETA_METANAME_IAP_EAP_APP_SUPPORTS_CARPLAY
       support_iap2_connection / eap_app_supports_carplay / usb_mode
上层:  /vendor/lib/libsimfsdk.so（23 处 SimfApple 引用）
       android.humaxdigital.carlife.vdex → isCarPlayEnabled()、PHONE_PROJECTION_CARLIFE_ENABLE
产品:  /system/app/CarPlay/CarPlay.apk 37,480 B（dex 156 B 空壳）← 缺口在这里
```
源码路径字符串留在库里：`vendor/humax/packages/library/SIMF/SimfApple/src/iAP/SimfIAP2MsgAuthentication.cpp`、`.../src/Utils/SimfAppleAuth.cpp`。

## 关键判断
- **“授权”的实体是 I2C-3 上的一颗 MFi 认证协处理器**，不是包里的文件；没有它，运行日志就是 `Authentication Device Open Fail`，CarPlay 起不来。
- 本固件的 vendor 层（stage-1 与 stage-3 的 vendor 计数几乎一致：`iAP2` 342 / `SimfApple` 286 / `AppleAuth` 64 / `MFi` 42）**软件栈是齐的**，缺的只有产品层应用与开关调用方。
- stage-1 的 system 里连 `CarPlay.apk` / `AndroidAuto.apk` 字面量都没有（CarPlay 仅 1 处 = `isCarPlayEnabled`），说明基线包里这些位是留白的；stage-3 才放了两个空壳。
- 模拟器没有 `/dev/i2c-3` 的认证芯片模型，也没有 USB host 通路，所以 QEMU 里永远看不到 CarPlay 列表项——这与"包内没有授权文件"是两件事。

## 真车上快速判定（三条）
```
ls -l /system/app/CarPlay          # 37 KB 左右 = 空壳，功能不可能存在
ls /dev/i2c-*                      # 有 i2c-3 且外挂认证芯片才有戏
logcat -b all | grep -iE "CarPlay|iAP2|Authentication|SimfApple"
```
若日志出现 `Authentication Succeeded` + `support_carplay = 0x1`，才是真的在跑；出现 `Authentication Device Open Fail` 说明硬件缺认证芯片。
