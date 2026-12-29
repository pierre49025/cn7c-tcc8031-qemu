# `/vendor/lib/libsimfapple.so` 的 iAP2 / CarPlay 能力清单（全量导出）

- 对象：`/vendor/lib/libsimfapple.so`，154,152 B（ELF，armeabi-v7a）
- 同族库：`libsimfengine.so` 205,060 B、`libsimfsdk.so` 336,832 B、`libsimfhal.so` 62,116 B、`libsimfmedia.so` 108,924 B
- 提取方式：从 `system_emmc.img` 的 vendor 分区（offset 0x60100000）读文件，取全部可打印字符串，筛 `kIAP2*` 与 `SimfIAP2*` / `SimfApple*` 符号
- 论述对象：`CN7C.CHN.SOP.T.V1.0.220924`（stage-3 build，2022-09-25）

## 一、结论先说

| 维度 | 状态 | 判据 |
|---|---|---|
| **有线 CarPlay（USB）** | **软件栈完整** | `usb://*?vid=1452`（Apple VID 0x05AC=1452）、`SimfIAP2Handler` 四模块齐、`StartExternalAccessoryProtocolSession`（EAP，CarPlay 主通道）、`kIAP2MsgUSBDeviceModeAudioInformation`（USB 设备模式音频） |
| **MFi 认证** | **完整，但依赖硬件芯片** | `SimfAppleAuth::openAuthDevice("/dev/i2c-3")` + 证书/序列号/challenge-response/I2C 收发全套 |
| **无线 CarPlay** | **只到协议协商层，传输层缺失** | 有 `kIAP2MsgWirelessCarPlayUpdate`、`kIAP2MsgWiFiInformation`、`kIAP2MsgRequestAccessoryWiFiConfigurationInformation`；但**全库 0 处** `AirPlay/airplay/raop/mDNS`，没有投屏传输实现 |
| **产品层（UI/服务）** | **缺失** | `/system/app/CarPlay/CarPlay.apk` 37,480 B、`classes.dex` 156 B |

一句话：这是**一套“有线 CarPlay”的平台实现**，可以做认证、会话、音频、HID、多媒体库、导航与车辆状态推送；无线 CarPlay 只有握手消息，没有视频通道。

## 二、37 条 iAP2 消息（全量，按功能分组）

### 1. 认证与识别（3）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgAuthenticationSerialNumber` | 请求/返回 Apple 认证协处理器序列号 |
| `kIAP2MsgIdentificationInformation` | iAP2 识别信息（设备身份交换） |
| `kIAP2MsgCancelIdentification` | 取消识别（会话中止） |

### 2. 设备信息与 HID（7）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgDeviceInformationUpdate` | 设备信息变更 |
| `kIAP2MsgDeviceLanguageUpdate` | 语言变更 |
| `kIAP2MsgDeviceTimeUpdate` | 时间同步 |
| `kIAP2MsgDeviceUUIDUpdate` | 设备 UUID |
| `kIAP2MsgDeviceTransportIdentifierNotification` | 传输标识通知（区分 USB / 无线） |
| `kIAP2MsgDeviceHIDReport` | HID 报告（方向盘键、旋钮） |
| `kIAP2MsgStartNativeHID` | 启动原生 HID 通道 |

### 3. 音频与媒体（5）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgUSBDeviceModeAudioInformation` | USB 设备模式音频通路（CarPlay 声音走这里） |
| `kIAP2MsgMediaLibraryInfomation` | 媒体库能力信息 |
| `kIAP2MsgMediaLibraryUpdate` | 媒体库变更 |
| `kIAP2MsgNowPlayingUpdate` | 正在播放元数据 |
| `kIAP2MsgListUpdate` | 列表刷新 |

### 4. 电话与通讯（2）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgCallStateUpdate` | 通话状态 |
| `kIAP2MsgCommunicationsUpdate` | 通讯录/通讯能力 |

### 5. 导航、车辆状态与定位（8）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgRouteGuidanceUpdate` | 路线引导信息 |
| `kIAP2MsgRouteGuidanceManeuverUpdate` | 转向指令（仪表透传用） |
| `kIAP2MsgStartVehicleStatusUpdates` / `Stop…` | 车辆状态订阅（车速、挡位、灯光等） |
| `kIAP2MsgStartLocationInformation` / `Stop…` | 定位信息订阅 |
| `kIAP2MsgGPRMCDataStatusValuesNotification` | GPRMC 数据状态 |
| `kIAP2MsgDestinationInformation` | 目的地信息 |

### 6. 蓝牙 OOB 配对（4）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgStartOOBBTPairing` / `Stop…` | 蓝牙带外配对开始/结束 |
| `kIAP2MsgOOBBTPairingLinkKeyInformation` | 链路密钥交换 |
| `kIAP2MsgBluetoothConnectionUpdate` | 蓝牙连接状态 |

### 7. WiFi 与无线 CarPlay（3）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgWiFiInformation` | WiFi 信息 |
| `kIAP2MsgRequestAccessoryWiFiConfigurationInformation` | 请求配件 WiFi 配置 |
| `kIAP2MsgWirelessCarPlayUpdate` | 无线 CarPlay 状态更新（仅协商） |

### 8. EAP 会话（CarPlay 主通道，2）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgStartExternalAccessoryProtocolSession` | 启动 EAP 会话（CarPlay 画面/控制在此隧道内） |
| `kIAP2MsgStopExternalAccessoryProtocolSession` | 结束 EAP 会话 |

### 9. 无障碍（3）
| 消息 | 作用 |
|---|---|
| `kIAP2MsgAssistiveTouchInformation` | 辅助触控 |
| `kIAP2MsgVoiceOverUpdate` | VoiceOver 开关 |
| `kIAP2MsgVoiceOverCursorUpdate` | VoiceOver 光标 |

## 三、四个消息处理模块（源码路径仍留在库里）

```
vendor/humax/packages/library/SIMF/SimfApple/src/iAP/SimfIAP2Handler.cpp
vendor/humax/packages/library/SIMF/SimfApple/src/iAP/SimfIAP2MsgAuthentication.cpp
vendor/humax/packages/library/SIMF/SimfApple/src/iAP/SimfIAP2MsgEap.cpp
vendor/humax/packages/library/SIMF/SimfApple/src/iAP/SimfIAP2MsgIdentification.cpp
vendor/humax/packages/library/SIMF/SimfApple/src/iAP/SimfIAP2MsgPower.cpp
vendor/humax/packages/library/SIMF/SimfApple/src/Utils/SimfAppleAuth.cpp
```
导出符号：`initIAP2Handler` / `openIAP2Handler` / `closeIAP2Handler`、`SimfIAP2Handler::_handleAuthenticationMessage`、`SimfIAP2MessageAuthentication::{requestAuthenticationCertificate, requestAuthenticationChallengeResponse, getSerialNumber}`。

## 四、认证链（MFi）与日志对照

```
SimfAppleAuth::openAuthDevice("/dev/i2c-3")
   ├─ getCertificate / getCertificateLength       读协处理器证书
   ├─ getSerialNumber                              读序列号
   ├─ _setChallengeData / getChallengeResponse     挑战-响应
   ├─ _controlAuthentication(CoProc_Control)       启动/复位认证
   └─ _getAuthenticationStatus(Coproc_ErrorCodes)  状态码
```
失败时会打印（库内字面量）：`Authentication Device Open Fail`、`getCertificate Fail`、`Get Authentication Serial Number Fail`、`Authentication Failed`；成功则 `Authentication Succeeded`。

## 五、能力位（ADMETA 元数据）
```
ADMETA_METANAME_IAP_SUPPORTS_IAP2_CONNECTION
ADMETA_METANAME_IAP_SUPPORTS_CARPLAY
ADMETA_METANAME_IAP_EAP_APP_SUPPORTS_CARPLAY
ADMETA_METANAME_IAP_IAP2_FIRMWARE_VERSION
ADMETA_METANAME_IAP_IAP2_HARDWARE_VERSION
```
运行期格式串：`support_iap2_connection = %d, 0x%08x`、`support_carplay = 0x%08x`、`eap_app_supports_carplay = %d, 0x%08x`、`usb_mode`。
即“能不能用 CarPlay”由 `support_carplay` 位决定，而这个位来自认证结果 —— 没有 I2C-3 上的芯片，位永远是 0。

## 六、还缺什么（要真能在本机跑起来）
1. **硬件**：I2C-3 上的 MFi 认证协处理器（2.0C 类），否则认证直接失败。
2. **产品层应用**：`/system/app/CarPlay` 现在是 37 KB 空壳（dex 156 B），没有 UI/服务去调 `isCarPlayEnabled()` 并申请投射窗口。
3. **投射注册**：CarService 侧 `PHONE_PROJECTION_CARLIFE_ENABLE` 之类的 enable 配置需要打开对应来源。
4. **无线**：若要无线 CarPlay，还得补 AirPlay/WiFi 传输层（本固件 0 处相关字面量），当前只有 iAP2 层的无线握手消息。

## 七、真车三行判定
```
ls -l /system/app/CarPlay                      # 37 KB 级 = 空壳
ls /dev/i2c-*                                  # 有 i2c-3 才有认证硬件
logcat -b all | grep -iE "CarPlay|iAP2|Authentication|support_carplay"
```
命中 `Authentication Succeeded` + `support_carplay = 0x1` 才算真跑起来；命中 `Authentication Device Open Fail` 即缺芯片。

---

# 八、补产品层的可行路线：开源 CarPlay 接收端（DiPlay）

## 项目事实
- 仓库：`shihabal3amri/DiPlay`，GPL-3.0，基于 `xcertplay`（shilapi）开发，界面源自 DiAuto；公开预览版 0.2.2x。
- 形态：**装在安卓车机上的独立 CarPlay 接收端**（一个 APK），支持有线 USB 与无线（Wi‑Fi Direct / 车载热点 / 同局域网）。
- 技术组成：iAP2 + AirPlay（RTSP 配对、SETUP）+ H.264/HEVC 视频 + RTP 音频 + HID 输入回传 + 本地 MFi 认证。
- 认证方式：**不使用硬件协处理器**，用“从公开固件中提取的实验性配件身份”（证书 + 私钥）在软件侧完成 challenge-response。因此它绕开了本车的 `/dev/i2c-3` MFi 芯片依赖，同时也意味着未获 Apple 认证、随时可能失效。
- 系统要求：Android 7.0+（API 24）；无线 Wi‑Fi Direct 官方在 Android 7.0–9 走依赖固件的旧路径，Android 10+ 才校验协商组频率；32 位 ARM 系统必须装 arm32 包。

## 与本车（`CN7C.CHN.SOP.T.V1.0.220924`，TCC8031 / Android 9）的适配核对
| 条件 | 本车状态 | 判定 |
|---|---|---|
| Android 版本 | 9 / API 28 | 满足（≥7.0） |
| 架构 | armeabi-v7a（32 位） | 必须挑 arm32 包，arm64-only 包装不上 |
| USB host | `/vendor/etc/permissions/android.hardware.usb.host.xml` 存在；`init.tcc803x.usb.rc` 里 `vendor.usb.mode=usb_host → drdmode host + vbus on` | 有线 CarPlay 可行（原车可能无 UI 开关，需 setprop/工程模式） |
| 平台 CarPlay 预置 | rc 内有 `sys.usb.config=carplay`（挂 `iap2` / `iap2_ext_acc` / `ncm` / `uac2` 功能，`ifup ncm0`）、`carplay_connect` | 厂商做过这条路，但属**设备侧**配置；DiPlay 走 host 侧，两者不要混用 |
| 内嵌 MFi 证书 | `Apple Inc` 命中 0；142 处 `BEGIN CERTIFICATE` 全部是系统 CA 库 | 本车原生 CarPlay 只能靠 I2C‑3 芯片；DiPlay 不依赖它 |

## 仍然要过的坑（本车具体化）
1. 允许装第三方 APK（工程模式/`adb install`），并授蓝牙、Wi‑Fi/位置、麦克风、通知权限。
2. 显示：全屏 Activity 与空调栏/Launcher 争层，可能复现 CarLife 的 X 轴/退出键问题 → 先用它的 Full screen 选项 + 实测。
3. 音频：CarPlay 音频走 AudioTrack/MediaCodec，本车音频 zone 由 vendor HAL 管，可能只在“媒体”区出声；麦克风回传要确认能取到车机 mic。
4. 方控：DiPlay 的方控适配偏 BYD，本车方向盘键大概率需要自己映射。
5. 无线：Android 9 只能走 Wi‑Fi Direct 旧路径或车载热点，本车 WiFi P2P 能力尚未核实。
6. 参数调优：先 30 fps、关 HEVC、必要时降分辨率。

## 结论
- 想在本车跑“真 CarPlay”，**开源补产品层这条路是可行的**（DiPlay 替换整个产品层，不动 vendor、不要 MFi 芯片），但属未授权实现、公开预览质量。
- 想走**厂商原生**那条（`libsimfapple.so` + `SimfIAP2Service`），必须硬件具备 I2C‑3 的 MFi 协处理器，软件无法补齐；本固件也没有内嵌 Apple 证书可供软件冒充。

