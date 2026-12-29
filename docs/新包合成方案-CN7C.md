# CN7C 新包合成方案（全功能包 + DRIVEMODS 投射增量）

## 一、两套镜像到底差在哪（已逐文件核对）

对比对象：

- A = `C:\Users\Aipi\Desktop\new\伊兰特刷机包\伊兰特全功能包`（boot 7.2 MB / system 1536 MB / vendor 512 MB）
- B = DRIVEMODS 定制包（`qemu_work\dm\system_custom.img`、`dm\vendor_custom.img`）

### system 分区

| 方向 | 内容 |
|---|---|
| 只有 A 有（9 项） | `/system/app/webview/oat/arm/{webview.odex,webview.vdex}`、`/system/etc/init/{hmx_log,hmx_mem,logcap_r5a7,logcatd,usbhub}.rc` |
| 只有 B 有（21 项） | `/system/app/{CarPlay/CarPlay.apk, AndroidAuto/AndroidAuto.apk, ProjectedDB/ProjectedDB.apk, lxm-app-menu/lxm-app-menu.apk}`、`/.cryseed`(16 B)、`/.region`(`CHN`)、7 个通知/铃声 ogg、`/.Trash-0` |

关键：**除了这 4 个 APK 和两个点文件，投射相关的东西 A 全都有**。也就是说 A 的分区里投射服务、权限、`/vendor` 栈都是完整的，缺的只是"把投射源注册进系统的那几个包"。

### vendor 分区

- 文件清单**完全一致**（各 564 项，零差集）
- 内容差异只有 2 个：`/app/Mapauto/lib/arm/libBaiduMapAutoEngine.so`、`libQt5Gui.so`
- **投射库一模一样**：`libsimfapple.so`(154,152)、`libsimfengine.so`(205,060)、`libsimfhal.so`(62,116)、`libsimfplugin.so`(53,088)、`libsimfsdk.so`、`libsimfmedia.so` 与 A 逐字节相同
- 25 个 APK 大小不同，但 `HumaxSetupCN7c.apk` 的 dex 两边完全相同（4,875,472 B）、`Carlife`/`projection` 字符串计数相同，差异只是资源打包方式（`res/anim-v21/...` vs `res/anim/...`）→ 说明是**不同构建/重签名**，不是逻辑改动
- 例外两个确实被改过：`HumaxLauncher.apk`（+166 KB）与 `HumaxSetupCN7c.apk`（+42 KB，资源重排 + 少量新增），属于 DRIVEMODS 的桌面/设置改造

### 四个"空壳 APK"的真实身份

| 包 | 大小 | 内容 |
|---|---|---|
| `CarPlay.apk` | 37,480 | 12.9 KB `AndroidManifest.xml`（声明组件很多）、`res/xml/carplay_keys.xml`、图标、**156 B 空 dex** |
| `AndroidAuto.apk` | 33,463 | 11.6 KB manifest、`usb_device_filter.xml`、`accessory_filter.xml`、**156 B 空 dex** |
| `lxm-app-menu.apk` | 56,283,453 | 935 个条目、androidx 资源、`libvosk.so` + 俄语模型，**156 B 空 dex** |
| `ProjectedDB.apk` | 4,590,558 | 2 个真 dex（5.2 MB），`com/humaxdigital/*` 23 处引用 |

结论：`CarPlay.apk` / `AndroidAuto.apk` 是**注册壳**（靠 shared library 提供实现），`lxm-app-menu` 是资源宿主（UI 资源 + 语音库），`ProjectedDB` 是投射源数据库。真正的 Android 类由 `android.humaxdigital.carlife.jar`（vdex 1.5 MB）提供。

## 二、新包怎么合（两条路，按可用性排序）

### 路线 1（推荐，今晚就能出）：线刷 A + 设备端增量

不改任何 ext4 镜像，刷完 A 的全功能包后，在车机上用 root shell 把增量推进去。优点：零风险改动镜像、可回退、验证快。

1. 刷 A 的 `boot/system/vendor`（fastboot 或厂商升级包）
2. 首次启动后执行 `install_projection.sh`（脚本见 `payload/install_projection.sh`）：
   ```sh
   mount -o rw,remount /system
   mkdir -p /system/app/CarPlay /system/app/AndroidAuto \
            /system/app/ProjectedDB /system/app/lxm-app-menu
   # 从 /data/local/tmp/payload 拷入 4 个 APK 与 .cryseed/.region
   chmod 0644 /system/app/*/*.apk /system/.cryseed /system/.region
   chown root:root /system/app/*/*.apk
   restorecon -R /system/app/CarPlay /system/app/AndroidAuto \
               /system/app/ProjectedDB /system/app/lxm-app-menu
   mount -o ro,remount /system
   reboot
   ```
3. 重启后进「设置 → 手机互联」，看 CarPlay / AndroidAuto 是否出现

### 路线 2：主机端合成新 `system.img`（可直接做线刷包）

把 A 的 `system.img` 当作基底，往里写 4 个 APK + 2 个点文件。要点：

- A 的 system 超级块：`block=4096, inode_size=256, incompat=0x42, ro_compat=0x13` → **没有 metadata_csum**（只有老的 gdt_csum），因此可以在不重算校验和的前提下分配块、建 inode、写目录项
- 需要做的操作：从块位图分配连续块 → 写文件数据 → 写 inode（extents 或 i_block）→ 在 `/system/app/<pkg>/` 目录里加 dirent（若目录末块无空位需扩目录块）→ 更新超级块/组描述符的空闲计数
- 或者更稳妥：把 A 的镜像起在 QEMU 里（我们的 tcc8031 模型能跑），在客机里 `dd` 一个裸 payload 盘到 `/system/app/...`，让客机自己的 ext4 驱动写，再关机取回镜像——**完全不需要 mke2fs**

### 路线 3：只想要"CarPlay/AA 能出现"，先做最小验证

把 `CarPlay.apk / AndroidAuto.apk / ProjectedDB.apk / .cryseed / .region` 推到**现役 DRIVEMODS 系统**上（不需要换包），重启看设置页是否列出 CarPlay。这能在一小时内判定"缺的是注册包"还是"缺的是授权"。

## 三、还没解决的关键一链：授权

`libsimfapple.so` 里有两处能力打印：

```
support_carplay = 0x%08x
eap_app_supports_carplay = %d,  0x%08x
```

`libsimfhal.so` 里有 `sys.usb.config set value(carplay)` 与 `?enable_carplay=0`。

这说明投射源是否可用取决于**运行期协商出来的 carplay 能力位**（iAP2 认证 / MFi 协处理器 `/dev/i2c-3` / license），不是静态文件。所以即使把 4 个 APK 都装好，如果能力位为 0，设置页仍然只显示 CarLife。下一步要么让 QEMU 的 MFi 从机模型（i2c-3@0x10）返回正确证书链走完认证，要么在真机上用 USB 授权盘（`license.bin`）激活后再观察能力位。

## 四、`/init` 瘦身（可选，-28 MB）

新包把 `/init` 换成 stage1 的 1.5 MB 原厂 init（`dm\init_stage1.bin`）即可：

- 原厂 init 与 DRIVEMODS 的 init 在有效代码段上**逐字节相同**（0x30–0x1568c0）
- 省 28 MB，少一次 670 KB 解密 + 2 次 cacheflush，开机更快
- 代价：失去 DRIVEMODS 那层壳可能携带的校验/授权副作用（目前证据显示它只是壳，不影响功能）
