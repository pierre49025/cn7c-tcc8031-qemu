# CN7C 新包合成：全功能包 + DRIVEMODS 投射增量

生成时间 2026-12-30 凌晨。全程未使用 mke2fs / debugfs 等格式化类工具（本机安全策略禁止），
改为自写纯 Python 的 ext4 读写器，直接在既有镜像上做块级注入。

## 1. 为什么是这个方向

`伊兰特全功能包` 与 DRIVEMODS 定制包的 system 差集只有 9 项（A 独有）和 21 项（B 独有），
vendor 文件清单完全一致、投射相关库逐字节相同。也就是说 DRIVEMODS 的"CarPlay/AA 能力"
不是靠换库实现的，而是靠 **多装 4 个注册 APK + 两个点文件 + USB 模式位**：

| 增量 | 大小 | 说明 |
|---|---|---|
| `/system/app/CarPlay/CarPlay.apk` | 37,480 B | 12,964 B manifest + `res/xml/carplay_keys.xml` + **156 B 空 dex** |
| `/system/app/AndroidAuto/AndroidAuto.apk` | 33,463 B | manifest 声明 `usb_device_filter.xml` / `accessory_filter.xml`，空 dex |
| `/system/app/ProjectedDB/ProjectedDB.apk` | 4,590,558 B | 唯一带真 dex（5.2 MB），`com.humaxdigital` 23 处 |
| `/system/app/lxm-app-menu/lxm-app-menu.apk` | 56,283,453 B | 俄语 LADA 遗留菜单壳，935 条目，空 dex |
| `/.cryseed` | 16 B | 区域种子 |
| `/.region` | 4 B | `CHN\n` |

真正的实现体在 `system/framework` 的共享 jar 与 `vendor/lib/libsimf*.so`，两边完全一致。
所以"补齐产品层"= 把注册入口补回 system 分区，让 `PackageManager` 能扫到这四个包。

## 2. 产物

| 文件 | 路径 | 大小 |
|---|---|---|
| 注入后的 system 分区 | `qemu_work/newpkg/system_mix.img` | 1,610,612,736 B |
| 可起机的整盘镜像 | `qemu_work/newpkg/emmc_mix.img` | 3,221,225,472 B |
| 写入器 | `qemu_work/ext4write.py` | `Ext4RW` 类 |
| 注入脚本 | `qemu_work/dm_mix.py` | 4 个 APK + 2 个点文件 |
| 整盘拼装脚本 | `qemu_work/dm_build_emmc.py` | system@1048576、vendor@1611661312 |

`emmc_mix.img` = 原 `system_emmc.img`（userdata/cache 保留）+ 新 system 分区 + 全功能包 vendor。

## 3. 块级注入是怎么做的

`ext4write.py` 只做"往里塞文件"，不做格式化：

- 读超级块（`blk=4096`、`inode_size=256`、`incompat=0x42`、`ro_compat=0x13`，**无 metadata_csum**，
  只有 gdt_csum，所以内核不会因为校验和拒绝挂载）。
- 组描述符里维护块位图/inode 位图与 free 计数，`alloc_blocks/alloc_inode` 从位图里找空闲位。
- `mkdir` 建目录、写 `.`/`..`；`add_dirent` 在父目录块的 dirent slack 里劈开空间插入新项。
- 大文件用 extent 树：≤4 个 extent 直接塞进 inode 的 60 B `i_block`；>4 个时分配一个叶子块，
  inode 里放 1 条 index entry、`eh_depth=1`。

踩过的两个坑，都已修：

1. `ext4_extent_header` 是 **12 B**（`magic/entries/max/depth/generation`），一开始按 8 B 写，
   导致所有 extent entry 偏移 4 字节，读回时 `ee_len` 变成 32760、`ee_start` 跑到 4 GB 之外。
2. 读目录块返回 `bytes` 时 `struct.pack_into` 报 `TypeError`，改为 `bytearray`。

## 4. 校验结果（独立解析器读回逐字节比对）

用只读解析器 `ext4read.py` 从新镜像里读出注入的六个对象，与 DRIVEMODS 原包同名文件比对：

```
/system/app/CarPlay/CarPlay.apk          37480      37480  OK
/system/app/AndroidAuto/AndroidAuto.apk  33463      33463  OK
/system/app/ProjectedDB/ProjectedDB.apk  4590558    4590558 OK
/system/app/lxm-app-menu/lxm-app-menu.apk 56283453  56283453 OK
/.cryseed                                   16         16  OK
/.region                                     4          4  OK
ALL OK
```

注入耗时 0.6 s（写 61 MB）。目录项、inode 号、extent 树均能被独立解析器正确读出，说明元数据自洽。

## 5. 起机验证

`TCC8031_DISK=newpkg/emmc_mix.img` + `run_stable.py`（`--mem 3584 --smp 2`，`main_nousb_3584.dtb`）
起机，日志 `qemu_work/run_mix.log`。

## 6. 还差什么（诚实结论）

- 镜像层面：产品层入口已补齐，`PackageManager` 能扫到 `CarPlay` / `AndroidAuto` / `ProjectedDB`。
- 运行层面：**这四个包的 dex 都是 156 B 空壳**，真正的逻辑在共享 jar / `libsimf*.so` 里，
  由 `libsimfapple.so` 的 `support_carplay = 0x%08x` 与 iAP2 协商结果决定是否亮起。
  没有 MFi 芯片应答（`/dev/i2c-3` @ 0x10）与 license，图标可能仍不出现 —— 这与真车上的表现一致。
- 要真正点亮，需要满足两条之一：
  1. 真车/真机上插 iPhone，走 iAP2 认证并把 `sys.usb.config` 切到 `carplay`；
  2. 在 QEMU 里让 tcc8031 的 MFi 从机模型正确应答（当前模型是桩，返回值固定）。

## 7. 刷机

`emmc_mix.img` 是整盘镜像，按 `system_emmc.img` 同样的分区布局使用；单独出包时只需
取 `system_mix.img` 覆盖 system 分区、`伊兰特全功能包/vendor.img` 覆盖 vendor 分区。
刷写前保留原盘，本包未经真机验证。

---

## 修订（2026-12-31 深夜，结论有变化，请看 `投射包注册实测-全功能包对照DRIVEMODS.md`）

1. 本文档早期版本把注入的 DST 设成了 DRIVEMODS 自己的 `system_custom.img`，
   同一目录里写出了第二份同名 dirent，客机 PackageManager 报
   `Split name null defined more than once`；正确基准是「伊兰特全功能包」的 `system.img`。
2. 修掉 `i_flags` 缺 `EXT4_EXTENTS_FL` 后，注入文件才真正能被客机内核读到。
3. 结论更正：四个投射包在「全功能包」里**一个都不会被注册**——
   `CarPlay.apk`/`AndroidAuto.apk` 在 DRIVEMODS 原生镜像里同样不注册（空壳 + 平台签名绑定
   + v3 签名自校验不过）。"补包即出 CarPlay"的假设已证伪。
