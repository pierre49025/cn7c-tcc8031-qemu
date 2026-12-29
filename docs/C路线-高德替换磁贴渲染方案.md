# C 路线实现方案：把磁贴里的百度地图换成高德（com.autonavi.amapauto 9.1）

> 前提事实（均已从镜像/APK 里核实，见 `固件分析-桌面磁贴与地图替换.md`）：
> - launcher `com.humaxdigital.automotive.dn8clauncher` 的地图磁贴 = `WidgetObjectMap` + `MapAutoView`，通过 AIDL 把 Surface 交给 `com.baidu.mapauto` 远程渲染。
> - 高德包：`com.autonavi.amapauto`，版本 `9.1.0.600087`，minSdk 15 / targetSdk 23，140 MB，dex 2 个。
> - 高德主界面：`com.autonavi.amapauto.MainMapActivity`（另有 `com.autonavi.auto.MainMapActivity`），渲染内核是自带 native（`com.autonavi.amapauto.MapSurfaceView.nativeSurfaceCreated`）。

## 1. C 路线的关键判断：不改 launcher，改“被渲染方”

launcher 是 `sharedUserId=android.uid.system` 的系统应用，重打包必须有平台签名；而 `Mapauto.apk` 只是普通 vendor 应用。
→ **正确的切入口是顶替 `com.baidu.mapauto`**：写一个同名包、同名服务的“转接器”，实现 launcher 期望的那套 AIDL，内部改成渲染高德。

launcher 侧的契约（从 launcher dex 里直接读出来的，一字不差）：

```java
// package com.baidu.mapauto
interface IRemoteRenderInterface {
    boolean isTagValid(String tag);
    void onSurfaceCreated(String tag, android.view.Surface surface);
    void onSurfaceChanged(String tag, String tag2, int w, int h, int p);   // 参数 2 是 tag 副本，3/4/5 为宽/高/…
    void onSurfaceDestroyed(String tag, String tag2);
    void onTouchEvent(String tag, android.view.MotionEvent event);
    void registerCallback(String tag, IRemoteRenderCallback cb);
    void unRegisterCallback(String tag, IRemoteRenderCallback cb);
}
interface IRemoteRenderCallback {
    void onFirstFrameDraw(String tag);
    void onRenderStop(String tag);
}
```

**只有 9 个方法**，且都是“宿主推 Surface / 推触摸事件 / 收首帧回调”这一套，非常干净。转接器只要能：
1. `isTagValid` 返回 true；
2. `onSurfaceCreated` 收到 Surface → 在里面渲染高德；
3. `onTouchEvent` 把触摸转给高德；
4. 首帧画出来后回调 `onFirstFrameDraw`（launcher 用这个结束 loading 动画）。

## 2. 转接器的渲染方案（三选一）

### 方案 C-1：VirtualDisplay + 把高德 Activity 启动到该 display（可控性最高）

```
onSurfaceCreated(tag, surface):
    vd = DisplayManager.createVirtualDisplay("mapauto", w, h, dpi, surface,
             VIRTUAL_DISPLAY_FLAG_PUBLIC | VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY)
    opts = ActivityOptions.makeBasic()
    opts.setLaunchDisplayId(vd.getDisplay().getDisplayId())      // @hide，可用反射
    startActivity(new Intent().setComponent(
        new ComponentName("com.autonavi.amapauto", "com.autonavi.amapauto.MainMapActivity")), opts.toBundle())

onTouchEvent(tag, e):
    e.setDisplayId(vd.getDisplay().getDisplayId())               // @hide
    InputManager.getInstance().injectInputEvent(e, INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH)
```

需要的权限（都属 `signature|privileged`，靠 priv-app 白名单授予，不需要平台签名）：
`android.permission.INTERNAL_SYSTEM_WINDOW`、`android.permission.INJECT_EVENTS`、`android.permission.CAPTURE_VIDEO_OUTPUT`（若不用 AUTO_MIRROR 可省）、`android.permission.MANAGE_ACTIVITY_STACKS`（部分机型需要）。

**唯一硬门槛**：Android 9 上，一个 app 要被启动到 secondary/virtual display，其 manifest 必须声明
`android:resizeableActivity="true"`（或支持 PiP/multi-display）。
高德 targetSdk 23，几乎肯定没声明 → **必须改高德的 AndroidManifest 后重签名**（高德不是系统签名应用，重签无阻碍，只是会丢支付/推送类校验，本用途无所谓）。

### 方案 C-2：用高德自己的“widget 渲染”协议（最漂亮，需逆向）

高德 APK 里已经能看到这套能力的痕迹：

```
字符串：addSurface aSurface / addSurface widgetExtScreen startRender / removedSurface surface.release()
        createSurfaceWhenInit= / displayId= / surfaceWidth= / surfaceHeight= / surfaceLeft= / surfaceTop=
        ADAYO_STANDARD_BROADCAST_PRESENTATION / AUTONAVI_STANDARD_BROADCAST_RECV|SEND
服务 ：com.autonavi.amapauto.adapter.internal.widget.AutoSimilarWidgetService
        com.autonavi.amapauto.adapter.internal.AmapAutoService
        com.autonavi.amapauto.protocol.service.ProtocolService / JsonProtocolService
```

含义：高德车机版本身支持“宿主给一块 Surface + 一块矩形区域，它往里面渲染地图 widget”（这正是车机上地图卡/仪表小地图的实现方式）。如果把这套协议摸清（大概率是 `AutoSimilarWidgetService` 或 `ProtocolService` 的 Binder 调用 + 一组参数：displayId、surface 宽高、left/top、createSurfaceWhenInit），**转接器就不需要 VirtualDisplay，也不需要改高德 manifest**，只需做“百度 AIDL → 高德协议”的翻译层。这是 C 路线的理论最优解，但要先逆向 1~2 小时确认协议格式。

### 方案 C-3：C-lite（不动高德，转接器自己画）

`onSurfaceCreated` 里用 Canvas/OpenGL 在 Surface 上画一张“高德风格”的卡（可以把高德的 `AUTONAVI_STANDARD_BROADCAST_RECV` 导航状态广播读出来，画目的地/剩余距离），`onTouchEvent` 里点击就 `startActivity` 打开高德。
工作量最小（约 1/5），视觉上“磁贴确实是高德的”，但没有实时地图画面。

| 方案 | 画面真实性 | 工作量 | 主要不确定点 |
|---|---|---|---|
| C-1 VirtualDisplay | 真·高德实时画面 | 3~5 天（含联调） | 高德 multi-display 支持（要改 manifest 重签）；触摸注入延迟 |
| C-2 高德 widget 协议 | 真·高德实时画面 | 2~4 天 | 协议未公开，需逆向确认 |
| C-3 C-lite | 静态/半动态卡 | 0.5~1 天 | 无（纯自绘） |

## 3. 落地步骤（按 C-1 走）

1. **取契约**：`aidl/` 下放两个 `.aidl`（上面 §1 的签名，包名必须是 `com.baidu.mapauto`，因为 launcher 的 Proxy 里写死了 `DESCRIPTOR = "com.baidu.mapauto.IRemoteRenderInterface"`）。
2. **写转接器**：包名 `com.baidu.mapauto`，versionName 保持 `2.1.2.3.77` 以上；`AndroidManifest` 里保留服务名
   `com.baidu.mapauto.common.remoterender.RemoteRenderService`（launcher 是按 component 或 action bind 的，名字必须对得上——**这一点要在 launcher 的 `MapAutoView` 反编译里确认是 action 还是 component**）。
3. **改高德**：`apktool d` → manifest 加 `android:resizeableActivity="true"` → `apktool b` → 用自己 keystore 签名（v1+v2）。
4. **权限白名单**：`/system/etc/permissions/privapp-permissions-com.baidu.mapauto.xml` 里授予 `INTERNAL_SYSTEM_WINDOW`、`INJECT_EVENTS` 等；APK 放 `/system/priv-app/` 或保持 `/vendor/app/Mapauto/`（vendor 分区也支持 privapp 白名单，路径 `/vendor/etc/permissions/`）。
5. **刷进镜像**：把 `Mapauto.apk` 替换为转接器、把改好的高德放 `/vendor/app/AmapAuto/`。离线替换 ext4 需要写入工具（当前 msys2 没有 e2fsprogs，需装 WSL 或 e2fsprogs Windows 版；`sysimg.py` 目前只读）。
6. **联调**：客机启动 → `dumpsys activity activities` 看是否 `bindService` 到转接器 → 串口日志看 `onSurfaceCreated` → 看窗口 fps/richness 是否出画面 → 点磁贴看触摸是否进去。

## 4. 现在就该先确认的 3 件事（决定 C-1/C-2 选型）

1. launcher 到底怎么 bind：`bindService(new Intent("某个 action"))` 还是 `setComponent`？→ 反编译 `MapAutoView` / `WidgetObjectMap` 的 `bindService` 调用点。
2. 高德 `AutoSimilarWidgetService`/`ProtocolService` 的 Binder 接口长什么样（是否有 `addSurface(Surface, rect, displayId)`）→ 决定 C-2 是否可行。
3. 本机能不能给客机装 APK 做快速迭代：当前只有串口，没有 adb；需要补一条文件通道（adb over TCP / 共享盘 / 离线改镜像），否则每轮验证都要重做镜像。

## 5. 建议的推进顺序

- 先做 **C-3**（半天出可见效果，验证“顶替 com.baidu.mapauto + AIDL 打通”这条主链路是通的，风险最低）；
- 同时花 1~2 小时挖 **C-2** 的协议（一次性收益最大：不用 VirtualDisplay、不用改高德）；
- 只有 C-2 挖不动，才上 **C-1**（VirtualDisplay，工程量大但确定能出画面）。
