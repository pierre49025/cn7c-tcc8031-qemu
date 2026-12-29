# C 路线实施方案（决策版）：磁贴换高德

> 决策日期：2026-12-27 ｜ 目标：桌面第一张磁贴从「百度地图汽车版」换成「高德 9.1 飞屏」
> 事实基础：`固件分析-桌面磁贴与地图替换.md`、`C路线-高德替换磁贴渲染方案.md`，本轮又补了 4 条硬事实（见 §1）

## 1. 本轮新增的 4 条硬事实（都来自离线反编译，可复查）

1. **launcher 是按 component 绑服务**，不是 action：
   `MapAutoView.bindService()` → `new ComponentName("com.baidu.mapauto", "com.baidu.mapauto.common.remoterender.RemoteRenderService")`
   → 转接器能且仅能靠「同包名 + 同名服务」接管，这是 C 路线的物理入口。
2. **AIDL 的 tag 常量是 `"mobis_widget"`**（`MapAutoView` 构造函数里写死），转接器按 tag 区分实例即可，只有一个实例。
3. **磁贴"就绪"还有第二道闸**：车机自定义属性 `android.extension.car.NAVI_IS_READY_TO_START`。
   launcher 在 `MapAutoView.onAttachedToWindow()` 和 `$2.onChange()` 里读它，true 才发 `WIDGET_READY`。
   写这个属性的是 **`BaiduAdapterService`**（`/system/app/BaiduAdapterService`）的
   `mapautoadapter/MapautoUtils.setIsReadyWidget(Z)`。
   → **换掉 Mapauto 后必须保留 BaiduAdapterService**，否则磁贴永远停在 loading（`MapLoadingView`）。
4. **launcher 还吃两个导航广播**（转接器可以拿来伪造导航态）：
   `com.mnsoft.navi.action.setnavistatus`（extra `com.mnsoft.navi.extra.status`）、
   `com.hkmc.telematics.gis.action.NAVI_GPS_CHANGED`。

高德侧：`AmapAutoService` 里那堆 `$a/$b/$c` 都是混淆过的 AIDL stub（父类 `Lje$a;`/`Lie$a;`），
**没有** "给我一块 Surface" 的公开入口；`addSurface / widgetExtScreen` 只在日志字符串里出现。
→ **C-2（借用高德 widget 协议）风险不可控，本轮放弃**。

## 2. 决策

**采用 C-1（VirtualDisplay）作为目标实现，先用 C-3（自绘卡）打通链路当第一版。**

理由：
- C-1 只依赖 Android 的 `DisplayManager.createVirtualDisplay` + `ActivityOptions.setLaunchDisplayId` + `InputManager.injectInputEvent`，
  行为在 Android 9 上是确定的；`targetSdk 23` 的高德只需在 manifest 补 `android:resizeableActivity="true"` 并重签名（它非系统应用，重签无阻碍）。
- C-3 是 C-1 的严格子集（同一条 AIDL 链路、同一个 Surface），先做它能把「包名/服务名/AIDL/tag/就绪闸/点击」全部验证掉，
  一旦通了，C-1 只是把「画卡」换成「挂 VirtualDisplay」。

工具链决策：**不装 Android SDK，走 smali 级改动**。
`apktool d/b` 足够改 manifest + 加 smali 类，签名用 JDK 自带的 `jarsigner`（Android 9 接受 v1 签名）。
需要的东西只有两个：Temurin JDK 17（便携版）+ `apktool.jar`。

## 3. 目标架构

```
launcher (系统签名, 不改)
   │ bindService(ComponentName("com.baidu.mapauto","...remoterender.RemoteRenderService"))
   ▼
[转接器 APK]  包名 com.baidu.mapauto  (顶替 /vendor/app/Mapauto/Mapauto.apk)
   ├─ RemoteRenderService  extends Service       ← 名字必须一模一样
   │    └─ onBind → IRemoteRenderInterface.Stub（9 个方法，DESCRIPTOR="com.baidu.mapauto.IRemoteRenderInterface"）
   ├─ MapRenderer
   │    ├─ M1(现状，C-3): Canvas/GL 自绘"高德风格"卡 + 首帧回调
   │    └─ M2(目标，C-1): createVirtualDisplay(w,h,dpi,surface) → setLaunchDisplayId 启高德
   └─ MetaBridge：读/写 android.extension.car.NAVI_IS_READY_TO_START、转发导航广播
   ▼
com.autonavi.amapauto（改 manifest 重签：resizeableActivity=true）
```

AIDL（必须放在 `com.baidu.mapauto` 包下，包名写进 DESCRIPTOR）：

```java
package com.baidu.mapauto;
interface IRemoteRenderInterface {
    boolean isTagValid(String tag);
    void onSurfaceCreated(String tag, in Surface surface);
    void onSurfaceChanged(String tag, String tag2, int w, int h, int p);
    void onSurfaceDestroyed(String tag, String tag2);
    void onTouchEvent(String tag, in MotionEvent event);
    void registerCallback(String tag, IRemoteRenderCallback cb);
    void unRegisterCallback(String tag, IRemoteRenderCallback cb);
}
interface IRemoteRenderCallback {
    void onFirstFrameDraw(String tag);
    void onRenderStop(String tag);
}
```

M2 关键代码（反射调用 @hide 部分）：

```java
VirtualDisplay vd = dm.createVirtualDisplay("mapauto", w, h, dpi, surface,
        DisplayManager.VIRTUAL_DISPLAY_FLAG_PUBLIC | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY);
int did = vd.getDisplay().getDisplayId();
ActivityOptions o = ActivityOptions.makeBasic();
o.setLaunchDisplayId(did);                        // public since API26
startActivity(new Intent().setComponent(new ComponentName(
        "com.autonavi.amapauto", "com.autonavi.amapauto.MainMapActivity")), o.toBundle());

// 触摸回灌
event.setDisplayId(did);                          // @hide
InputManager.getInstance().injectInputEvent(event, InputManager.INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH);
```

权限（`signature|privileged`，走 priv-app 白名单即可，不需要平台签名）：
`INTERNAL_SYSTEM_WINDOW`、`INJECT_EVENTS`、`CAPTURE_VIDEO_OUTPUT`、`MANAGE_ACTIVITY_STACKS`（按需）。
白名单文件：`/vendor/etc/permissions/privapp-permissions-com.baidu.mapauto.xml`（应用放 vendor 分区时）。

## 4. 里程碑与验收

| 里程碑 | 内容 | 验收信号 | 预估 |
|---|---|---|---|
| M0 | 装 JDK17 + apktool，`apktool d Mapauto.apk` 成功，改一行 smali 后能 `b` 再签名 | 产出可安装的 apk | 0.5 h（下载中） |
| M1（C-3） | 转接器骨架：AIDL 全实现 + 自绘卡 + `onFirstFrameDraw` + 点击起高德 | 串口出现 `bindService`→`onSurfaceCreated`→磁贴不再是 loading；点击进高德 | 1 d |
| M2（C-1） | VirtualDisplay 挂真高德画面 + 触摸回灌 | 磁贴里出现高德地图，可拖可点 | 1.5~2 d |
| M3 | 就绪属性/广播对接、开机自恢复、压进 vendor 分区 | 冷启动 30 s 内磁贴出图不黑 | 0.5 d |

## 5. 风险与预案

| 风险 | 影响 | 预案 |
|---|---|---|
| 高德在 virtual display 上不渲染（multi-display 限制） | M2 卡住 | 已计划改 manifest `resizeableActivity=true`；仍不行则给高德加 `android:supportsPictureInPicture` 或用 `ActivityView`（API 28 有 `ActivityView`，可嵌 Activity 到 View，比 VirtualDisplay 更"官方"） |
| `NAVI_IS_READY_TO_START` 不置 true | 磁贴永远 loading | 保留 BaiduAdapterService；必要时转接器自己 `CarPropertyManager.setProperty` 该 vendor 属性 |
| launcher 对 tag/Surface 生命周期挑剔（`isTagValid` 返回 false 就不给 Surface） | 无画面 | `isTagValid` 无条件 true；严格按 `onSurfaceCreated → onSurfaceChanged → onFirstFrameDraw` 顺序回调 |
| 没有 adb，装包调试慢 | 迭代效率 | M0 顺带解决文件通道：串口 base64 分片推 `/data/local/tmp`，或给 QEMU 挂一块共享 FAT 盘 |
| 重签后高德丢校验能力（账号/支付/推送） | 导航本身可用，登录类功能异常 | 本用途只验证桌面磁贴，可接受 |

---

## 6. M1 实测：四个只有跑起来才会发现的闸门（2026-12-27）

磁贴替换的链路在客机里跑通到"服务被 bind、Surface 被送达"，卡在最后一步的渲染方式上。以下四条都是实测结论，已替代此前的推测。

### 闸门 1：服务必须带同名 `<intent-filter>`（此前一直 bind 不上，就是这个）

launcher 不是按 `ComponentName` 直接点名的，而是 `setPackage("com.baidu.mapauto")` + `setAction("com.baidu.mapauto.common.remoterender.RemoteRenderService")`。证据是 ActivityManager 的报错形态：

```
Unable to start service Intent { act=com.baidu.mapauto.common.remoterender.RemoteRenderService pkg=com.baidu.mapauto } ... not found
```

注意里面**没有 `cmp=`**。因此列表里只写

```xml
<service android:exported="true" android:name="com.baidu.mapauto.common.remoterender.RemoteRenderService"/>
```

是找不到的，必须补上：

```xml
<service android:exported="true" android:name="com.baidu.mapauto.common.remoterender.RemoteRenderService">
    <intent-filter>
        <action android:name="com.baidu.mapauto.common.remoterender.RemoteRenderService"/>
    </intent-filter>
</service>
```

补上之后立刻变成：

```
I ActivityManager: Start proc 4397:com.baidu.mapauto/u0a63 for service com.baidu.mapauto/.common.remoterender.RemoteRenderService
I MapShim : onBind called
I MapShim : registerCallback
I mobis_widget: handleMapautoViewCommand(MAP_AUTO_VIEW_COMMAND_SERVICE_CONNECTED)
```

### 闸门 2：bind 由广播触发，不是视图附着触发

`MAP_AUTO_VIEW_COMMAND_STARTED` 是唯一进入 `bindService()` 的分支，而它只由 `MapAutoView$1`（一个 BroadcastReceiver）触发，监听两个 action：

| action | 条件 |
|---|---|
| `com.hkmc.telematics.gis.action.NAVI_GPS_CHANGED` | 无条件 |
| `com.mnsoft.navi.action.setnavistatus` | 额外 `com.mnsoft.navi.extra.status == 3` |

真 Mapauto 会周期性发这两个广播，所以真机上 bind 是自动的；我们的转接器不发，就永远绑不上。验证命令（客机 console）：

```
am broadcast -a com.hkmc.telematics.gis.action.NAVI_GPS_CHANGED
```

### 闸门 3：Surface 只在三种时机下发，错过就得靠"再触发"

`onSurfaceCreated(tag, surface)` 的下发点只有 `SURFACE_CREATED`、`SERVICE_CONNECTED`、`WIDGET_READY` 三处，后两处都要同时满足：

```
mIsBindService && mIsStartedNavi && mIsCreated && !mIsDestroyed && mMapAutoService != null
```

只靠一条广播时，bind 完成（约 4 s）往往晚于 `SURFACE_CREATED`，surface 就丢了。可复现的确定顺序：

1. `settings put system android.extension.car.NAVI_IS_READY_TO_START 0`
2. `am broadcast -a com.hkmc.telematics.gis.action.NAVI_GPS_CHANGED`（触发 STARTED → bindService）
3. 等 8~10 s（Zygote 起进程 + onBind）
4. `settings put system android.extension.car.NAVI_IS_READY_TO_START 1` —— 值变化会唤醒 `onAttachedToWindow` 注册的 ContentObserver，重发 `WIDGET_READY`，此时 `mIsBindService/mIsStartedNavi/mIsCreated` 都为真，surface 就会被补发一次

实测这四步之后，转接器确实收到了：

```
I MapShim : onSurfaceChanged 4x594
```

### 闸门 4：拿到 Surface 也不能用 Canvas 画

`Surface.lockCanvas()` 在转接器进程里抛 `IllegalArgumentException`（native 层 lock 失败），加互斥后依旧，说明不是并发问题，而是 launcher 的 SurfaceView 那条 buffer 队列不是按 CPU canvas 的用法创建的（真 Mapauto 走 GLES 渲染）。

结论：**要往这个 Surface 出画面，必须用 EGL**（`EGL14.eglCreateWindowSurface(display, config, surface, ...)` + `glClear`，或把位图上传成纹理），`Canvas` 这条路不通。这也顺带解释了为什么磁贴始终是 `MapLoadingView` 的 du logo 占位图 —— 它根本不是"未授权占位"，而是 MapAutoView 自己的 splash，授权早已读到 1：

```
I [DN8C-Home] [3052] [0] FragmentWidget: [onCreateView]mIsMapAuthorityConfirmed=true
```

### 等长补位的坑（打包）

`pad.bin` 条目对 APK 总大小的贡献是**按 2 字节步进**的，会出现 `...552 / ...554` 而永远取不到 `...553`。解决办法是签名后再给 zip 的 EOCD 追加 1 字节 archive comment（`zip_comment_fix.py`）——zip comment 既被 libziparchive 忽略，也不在 JAR v1 签名覆盖范围内。

### 复现命令（当前状态）

```
# 打包（改完 smali 后）
java -jar tools/apktool.jar b -f shim -o shim_unsigned.apk
python build_shim4.py 57877552      # 收敛到偶数字节
python zip_comment_fix.py shim_signed.apk 57877553
# 写盘
python imgwrite.py write 0x60100000 /app/Mapauto/Mapauto.apk shim_signed.apk
# 起机 + 自动走闸门 2/3 的配方
python run_diag.py     # 环境变量 TCC8031_FB_PERIOD_MS=100, TCC8031_NO_KILL=1
```

### 下一步（收敛后的最短路径）

| 选项 | 做法 | 代价 |
|---|---|---|
| A. 转接器内 EGL 渲染 | smali 里用 `EGL14` 建 window surface，先 `glClearColor` 出一块纯色，证明"磁贴归我"；再逐步画文字/贴高德截图 | 半天，纯 smali，风险中等 |
| B. 直接跳到 C-1 | 转接器只做壳，收到 surface 后用 `VirtualDisplay` 把真高德投上来（surface 作输出），触摸回灌 | 1~2 天，但一步到位 |
| C. 先只做点击 | 磁贴仍显示 splash，但点击进 `MapShimActivity` → 拉起高德 | 需先把 140 MB 高德塞进镜像，串口传文件不可行 |
