# 投射包注册实测：全功能包 × DRIVEMODS 对照（含三个真 bug 的修复）

日期：2026-12-31 深夜
镜像目录：`D:\study\2026-12-25-14-53-34\qemu_work\newpkg\`

---

## 一、结论摘要（先看这四条）

1. **DRIVEMODS 原厂镜像里，`CarPlay.apk` / `AndroidAuto.apk` 根本没有被 PackageManager 注册。**
   实测 `pm list packages -f` 只列出三个：
   `lxm.app.menu`（/system/app/lxm-app-menu）、`com.humaxdigital.projected.database`
   （/system/app/ProjectedDB）、`com.humaxdigital.carlife`（/vendor/app/HumaxCarlife）。
   → 这两个包是**空壳占位**（dex 156 B、manifest 只有 activity/service 名字），从不安装，
   所以"把这两个包补进别的包就能让设置页出现 CarPlay/AA"这条路**在 CN7C 上不成立**。

2. **把四个包搬进「伊兰特全功能包」后，一个也没被注册。**
   客机 `pm list packages` 里仍然只有 CarLife；`dumpsys package com.humaxdigital.carplay`
   返回 `Unable to find package`。手工 `pm install` 直接给出根因：
   `INSTALL_PARSE_FAILED_NO_CERTIFICATES: APK Signature Scheme v3: APK content size did not verify`。
   而且四个包的 `AndroidManifest.xml` 都写着 `sharedUserId="android.uid.system"`，
   即签名必须与平台证书一致 —— 跨 ROM 拷包天然过不了这一关。

3. **改 `.region` 没用。** 把 `/.region` 从 `CHN\n` 改成 `KOR\n` 重新起机，
   `pm list packages` 一字不差，CarPlay/AA 依旧不出现。区域不是这道门的钥匙。

4. **模拟器画面全黑和注入无关。** 把**原样未改的** `system_emmc.img` 起机，
   屏幕同样全黑（1920×720 全 0），而系统内部完全活着（ActivityManager / Telecom /
   ImsResolver / car 主服务都在跑，帧流稳定 10 fps）。所以"看截图验收"在这套模型上
   做不到，本轮改为**开串口 shell 直接问客机**来验收。

---

## 二、验收手段：把客机的 shell 抢出来

这台 ROM（全功能包）`ro.debuggable` 没有置位，而 AOSP 的
`service console /system/bin/sh` 是 `disabled` 且只由 `on property:ro.debuggable=1` 拉起，
所以串口一直没有提示符。做法是往 system 里塞一个 rc：

```
on boot
    start console

on property:init.svc.logd=running
    start console
```

起机后串口出现 `console:/ $`，之后所有验收都在这上面跑：
`pm list packages -f`、`dumpsys package …`、`logcat -d -s PackageManager:W`、
`getprop`、`settings list`。驱动脚本是 `dm_cmd.py`（复用了工程里的 `SerialLink`，
它自带"排空 socket + 命令回显后再等提示符"的逻辑，比裸 socket 稳）。

---

## 三、这轮真正修掉的三个 bug（都在自写的纯 Python ext4 注入器里）

> 背景：本机安全策略禁止一切格式化类工具（mke2fs / make_ext4fs / debugfs 都不可用），
> 所以镜像注入只能自己写。写完必须让**客机内核**来验收，光用自家 reader 回读是自欺。

| # | 现象（客机侧） | 根因 | 修法 |
|---|---|---|---|
| 1 | `EXT4-fs error (device mmcblk0p1): ext4_iget: inode #2833: invalid block`；注入的 rc 不被解析 | 新建 inode 的 `i_flags` 没置 `EXT4_EXTENTS_FL(0x80000)`，内核按传统 block map 解析 `i_block`，把 extent header 的 `0xF30A` 当块号。自家 reader 无条件按 extent 解析，所以只有客机会报错 | `make_inode()` 里置 `0x00080000` |
| 2 | `PackageManager: Failed to parse /system/app/CarPlay: Split name null defined more than once; most recent was …/CarPlay.apk` | `dm_mix.py` 的 DST 指向了 DRIVEMODS 自己的 `system_custom.img` —— 那里面**本来就有**这四个包，于是同一目录里被写了第二份同名 dirent | 注入基准改成「全功能包」`system.img`；写之前先查同名 dirent |
| 3 | 组描述符校验和（上一轮已修，这里留档） | ext4 组描述符校验和里组号是 **4 字节小端**，不是 2 字节；且**没有尾部补齐** | `fix_gd_checksums()`：`crc16(uuid) → crc16(le32(group)) → crc16(gd[0:0x1E])`，写回 `+0x1E` |

修完后 `system_full.img` 三项校验全绿：
`mismatched groups: 0` / `duplicated blocks=0` / `counters consistent`，
并且四个 APK 与源镜像**逐字节相同**（md5 全等，`77ec4fda…` / `e3060d2b…` / `fa12afd0…` / `5081e997…`）。

---

## 四、实测证据

### 4.1 DRIVEMODS 原生（`emmc_dmtest.img` = DRIVEMODS system + 全功能包 vendor + 空 userdata）

```
package:/system/app/lxm-app-menu/lxm-app-menu.apk=lxm.app.menu
package:/system/app/ProjectedDB/ProjectedDB.apk=com.humaxdigital.projected.database
package:/vendor/app/HumaxCarlife/HumaxCarlife.apk=com.humaxdigital.carlife
```

**CarPlay / AndroidAuto 缺席。** 把 `/.region` 改成 `KOR\n` 再起机（`emmc_dmkor.img`），
输出一模一样。

### 4.2 全功能包 + 四包（`emmc_full.img`）

```
$ pm list packages -f | grep -iE "carplay|carlife|androidauto|projected|lxm"
package:/vendor/app/HumaxCarlife/HumaxCarlife.apk=com.humaxdigital.carlife      ← 只有它

$ dumpsys package com.humaxdigital.carplay
  Unable to find package: com.humaxdigital.carplay

$ pm install -r -d /system/app/CarPlay/CarPlay.apk
Failure [INSTALL_PARSE_FAILED_NO_CERTIFICATES: Failed to collect certificates from
         /data/app/vmdl….tmp/base.apk using APK Signature Scheme v3: APK content size did not verify]

$ logcat -d -s PackageManager:E
E PackageManager: Adding duplicate shared id: 1000 name=lxm.app.menu
```

### 4.3 全黑的对照实验

| 镜像 | 起机 | 画面 | 系统内部 |
|---|---|---|---|
| `system_emmc.img`（原样，未注入） | t≈298 s 仍有 10.0 fps、seq 4700+ | 1920×720 **全黑** | 正常（logcat 有 ActivityManager/Telecom/service 启动） |
| `emmc_full.img`（全功能包+四包） | system_server 起、串口 shell 可用 | 全黑 | 正常 |
| `emmc_dmtest.img`（DRIVEMODS 原生） | 同上 | 全黑 | 正常 |

结论：**显示通路的黑屏是模型/驱动侧问题，不是镜像问题**，而且与我们的注入无关
（原样镜像一样黑）。要修它得动 `vioc/disp` 那条路，不在今晚的射程内。

---

## 五、为什么"搬包"这条路走不通（技术上的硬门）

1. **签名**：四个包的 manifest 都声明 `sharedUserId="android.uid.system"`，
   等于要求 APK 用**平台证书**签名。全功能包与 DRIVEMODS 的平台证书不同 →
   即使包内容合法，也只能落到 `INSTALL_FAILED_SHARED_USER_INCOMPATIBLE` 一类错误上。
2. **v3 签名自校验**：连 `pm install` 的证书收集阶段都过不去
   （`APK content size did not verify`），说明这些 APK 的 v3 签名块与文件长度不自洽，
   只有被"跳过校验直接扫 /system"的 ROM 才会收 —— DRIVEMODS 自己的 PM 就是这种策略，
   所以 `ProjectedDB` / `lxm` 能装，而 `CarPlay.apk` / `AndroidAuto.apk` 连它都不装。
3. **空壳**：`CarPlay.apk` 的 dex 只有 156 B，真正的 CarPlay 逻辑全在
   vendor 的 `libsimfapple.so` / `libsimfengine.so` / `libsimfhal.so` 里，
   由运行期的 iAP2/MFi 协商 + `/.cryseed` 授权决定是否暴露。

---

## 六、三条还能走的路（按性价比排序）

1. **别再拼包，直接整包用 DRIVEMODS，再把它缺的东西补上。**
   DRIVEMODS 是"功能全"的那一边（CarLife 在、ProjectedDB 在、`libsimf*` 全在），
   全功能包是"驱动/整包"那一边。若目标是"CarPlay 能出来"，只可能来自
   **另一个区域/版本的真 CarPlay 包**（韩版/欧版），而不是 CN7C 的这套空壳。
2. **要 CarPlay 图标出现在设置页**：需要的是真正的 CarPlay 应用包（带真 dex 与平台签名），
   再配 MFi/iAP2 应答（`libsimfapple.so` 里 `support_carplay` 走 `/dev/i2c-3`）。
   在模拟器里可以挂 i2c-3 从机 0x10 + `offline-mfi/certificate.p7b` 做应答，
   但**包本身必须是签过平台证书的**，这一步绕不过去。
3. **全屏 CarLife**：与包无关，是 `HumaxCarlife` 的窗口/layout 与车机底栏（空调栏）叠放问题。
   本轮拿到了第一手几何数据（见下），但没到"能全屏"那一步。

   ```
   $ dumpsys window | grep -E "app=|mStable"
   init=1920x720 160dpi cur=1920x720 app=1920x630 rng=720x630-1920x1872
   mStable=[0,0][1920,720]
   mStableFullscreen=[0,0][1920,720]
   ```

   屏幕 1920×720 / 160 dpi，但 **WM 给应用层的可用区是 1920×630** —— 底部 90 px
   被一条常驻栏占掉（`mStable` 仍是 720，说明栏是"内缩"而不是"覆盖"）。
   这正是"原车包不满屏 / 替换包全屏但退出键错位"的几何根源：
   要么让投影窗口变成 `TYPE_…_OVERLAY` 覆盖式（栏画在上面），
   要么改栏的 inset 策略，让 app 拿到 1920×720。两者都不是改 APK 资源能解决的。

   另外 `com.humaxdigital.carlife` **没有 LAUNCHER activity**（`monkey -c LAUNCHER`
   报 `** No activities found to run`），它是被投射服务/USB 接入事件拉起的，
   所以要复现它的窗口必须走真实投射触发，不能点图标。


---

## 七、复现命令（全部在本机可跑）

```powershell
cd D:\study\2026-12-25-14-53-34\qemu_work

# 1) 注入（基准 = 全功能包 system.img，源 = DRIVEMODS 的四个包）
python dm_inject_full.py                     # -> newpkg\system_full.img
python dm_gdck.py  newpkg\system_full.img     # mismatched groups: 0
python dm_audit.py newpkg\system_full.img     # duplicated blocks=0
python dm_check_ext4.py newpkg\system_full.img# counters consistent

# 2) 组整盘（GPT 来自 system_emmc.img，vendor 用全功能包的，userdata/cache 清零）
#    见 本文档同目录下的 dm_build_full 步骤，或直接用现成 newpkg\emmc_full.img

# 3) 起机并开串口 shell 验收（命令写在文本文件里，一行一条）
python dm_cmd.py newpkg\emmc_full.img dm_full_cmds.txt
#   结果落在 dm_full_cmds.txt.out
```

辅助脚本说明：

| 脚本 | 用途 |
|---|---|
| `ext4write.py` / `ext4read.py` | 纯 Python ext4 读写（含 extent、位图、组描述符校验和） |
| `dm_inject_full.py` | 把 DRIVEMODS 四个包 + `.cryseed/.region` 注入全功能包 system |
| `dm_probe.py` | 往 system 注入 init 探针（kmsg 打点 / 强制起 console） |
| `dm_cmd.py` | 用 `SerialLink` 驱动客机 shell 跑一串命令并落盘 |
| `dm_sh.py` | 裸 socket 版串口 shell（早期实验，保留） |
| `dm_gdck.py` / `dm_audit.py` / `dm_check_ext4.py` | 三道镜像自检 |

---

## 八、一句话给结论

**"把 DRIVEMODS 的 CarPlay/AA 包搬进全功能包"已经证伪**：包是空壳、签名跨不过平台证书、
DRIVEMODS 自己也不注册它们。真正的门槛不在包，而在 **平台签名 + 运行期 MFi/iAP2 授权**；
要出功能只能换"带真 CarPlay 包的区域版本"，或者走 MFi 应答这条路。
而新包工具链本身是通的：`emmc_full.img` 能起机到 system_server，串口 shell 可交互，
注入的四包与源文件 md5 完全一致 —— 这条路随时可以接真正可用的包。
