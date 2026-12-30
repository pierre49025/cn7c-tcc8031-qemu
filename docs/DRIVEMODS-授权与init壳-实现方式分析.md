# DRIVEMODS 的实现方式：授权链、`/init` 壳、以及"载荷"到底在哪

> 对象：`伊兰特刷机包` 里的 DRIVEMODS 定制包（`stage-3/bhcn-t3103c_update_custom.suf`）+ 它刷进去的 `system`（`dm/system_custom.img`）。
> 方法：全部结论都来自包内文件本身（OTA 结构、PKCS#7 证书、ext4 镜像、ELF 程序头），不依赖 dump 猜测。

## 一、一句话结论

**授权是"自签证书"，不是"许可文件"；`/init` 里的 26.4 MB 是体积伪装，不含可解载荷。** 真正把 CarPlay/AA 装上车的动作只有两个：① 用 `CN=DriveMods` 的自签密钥重签 APK；② 用 `CN=HUMAX1 / OU=Custom Build1 / CN=HUMAX OTA K2` 的自签 RSA-2048 证书重签 OTA 包。两者都随包携带、完全离线、设备端不 pin —— 所以"替换密钥"确实是正确解法，替换的就是这两张证书。

## 二、stage-3 的 `.suf` 就是一个标准 AOSP BLOCK OTA 包

`bhcn-t3103c_update_custom.suf`，1,054,134,728 B，开头 `50 4b 03 04`（ZIP），14 个条目：

```
      345    META-INF/com/android/metadata
  1366148    META-INF/com/google/android/update-binary
     1068    META-INF/com/google/android/updater-script
     5593    compatibility.zip
   292892    recovery_mcuif_svc_static
718587543    system.new.dat.br
        0    system.patch.dat
     8239    system.transfer.list
338644701    vendor.new.dat.br
        0    vendor.patch.dat
     5209    vendor.transfer.list
     1184    META-INF/CERT.SF
     1241    META-INF/CERT.RSA
     1077    META-INF/MANIFEST.MF
```

`metadata` 里：`ota-type=BLOCK`、`pre-device=bhcn_t3103c`、`post-build=...CN7C.CHN.SOP.T.V1.0.220924:userdebug/release-keys`、`post-timestamp=1664095382`。

`updater-script` 全文只有四步，**没有任何激活 / 写 license / 改区域的逻辑**：

```
getprop("ro.product.device") == "bhcn_t3103c" || abort(...)
block_image_update("/dev/block/platform/16440000.sdhc/by-name/system", package_extract_file("system.transfer.list"), "system.new.dat.br", "system.patch.dat")
block_image_update("/dev/block/platform/16440000.sdhc/by-name/vendor", package_extract_file("vendor.transfer.list"), "vendor.new.dat.br", "vendor.patch.dat")
format("ext4","EMMC","/dev/block/platform/16440000.sdhc/by-name/userdata","0","/data")
format("ext4","EMMC","/dev/block/platform/16440000.sdhc/by-name/cache","0","/cache")
```

`update-binary` 里也没有 DriveMods 专有字符串（只有 AOSP updater + libcrypto + e2fsprogs 的通用文本）。
→ **包里除签名之外，"安装"这件事没有第二道关卡。**

## 三、包外的四个证书文件 = 一把自签 OTA 密钥

| 文件 | 大小 | 身份 | 关键数据 |
|---|---|---|---|
| `META-INF/CERT.RSA`（包内） | 1,241 B | PKCS#7 | md5 `a18021fec575e8928e5c41f3d2b0509d` |
| `cert_custom.rsa`（包外） | 1,241 B | 同上 | **与包内 CERT.RSA 字节完全相同** |
| `p7_custom.der` | 1,247 B | 同一张证书的 PKCS#7 | 在 `.suf` 内部 `0x3ED4CBE1` 处**原样嵌入** |
| `p7sig.der` = `p7sig.bin` | 1,614 B | 原厂 PKCS#7 | 主体 `HUMAX Co. Ltd / bhmc.humaxdigital.com`，2018-12-05 → 2046-04-22 |

自签证书内容（从 DER 里读出来）：

```
Subject: CN=HUMAX1, OU=Custom Build1, CN=HUMAX OTA K2
有效期: 2026-08-12 07:51:35Z  →  2036-08-09 07:51:35Z     ← 十年期，2026 年新签
算法:   RSA-2048, e=65537
模数:   d238427df9647f07…3dc038ada594f171   (sha1 4d172ea2b455710c)
```

## 四、设备端并没有 pin 这把"custom"公钥

把两张证书的模数拿去全盘裸搜（1.5 GB system + 512 MB vendor + boot.img + `/init`）：

| 密钥 | system.img | vendor.img | boot.img | /init | custom .suf |
|---|---|---|---|---|---|
| `HUMAX1/Custom Build1`（自签 OTA） | **0** | 0 | 0 | 0 | 1（就是包里那份 p7_custom.der） |
| `HUMAX Co. Ltd`（原厂） | 72* | 0 | 0 | 0 | 0 |

\* 这 72 处在 `Gallery2.apk`、`CarSettingsHumax.apk`、`PackageInstaller.apk` 等几十个 APK 的证书里 —— 也就是说它是**平台码签密钥**（所有系统 APK 的公共签名），不是 OTA 校验锚点。`/system/etc/security/otacerts.zip` 里只有 1,501 B 的 `releasekey.x509.pem`，两张证书都不在里面。

→ **结论：刷机/校验路径接受"包自带的自签证书"，ROM 里没有任何地方把这把 custom 公钥写死。** 这就是为什么整套东西可以完全离线卖：授权 = 证书，证书 = 随包携带。

## 五、APK 侧用的是另一把自签密钥 `CN=DriveMods`

从镜像里抽出来的 5 个 DRIVEMODS APK，签名证书主体全是：

```
CN=DriveMods, 有效期 1999-12-31 → 2099-12-31
CarPlay.apk / AndroidAuto.apk / ProjectedDB.apk → META-INF/KEY0.RSA (1,884 B)
lxm-app-menu.apk / HumaxCarlife.apk            → META-INF/CERT.RSA
```

它们全都**不是**平台密钥签的，而 manifest 里又写着 `sharedUserId="android.uid.system"` —— 于是：
- 装不上：`INSTALL_PARSE_FAILED_NO_CERTIFICATES: APK Signature Scheme v3: content size did not verify`
- 就算装上也会撞 `Adding duplicate shared id: 1000 name=lxm.app.menu`

**这就是"搬包进别的 ROM 一定失败"的根因**，而不是缺什么注册包。想让它注册，只能：①拿到原厂平台私钥，用平台密钥重签；②或用 `CN=DriveMods` 那把私钥重签（我们同样没有）；③改 manifest 去掉 `sharedUserId`（会失去系统权限，但能注册）。

## 六、`/init` 的真实结构（重新测了一遍）

`/init` = 29,504,564 B，程序头：

```
PT_LOAD off=0x000000 vaddr=0x008000 filesz=0x1570f0  R+X   ← 原厂 init，0x30..0x1568c0 与 stage1 逐字节相同
PT_LOAD off=0x1570f0 vaddr=0x1600f0 filesz=0x005714  R+W   ← 与原厂同
PT_LOAD off=0x170000 vaddr=0x370000 filesz=0x1944000 RWX   ← 新增 26,492,928 B（入口 e_entry=0x370000）
PT_LOAD off=0x1ab4000 vaddr=0x3ab4000 filesz=0x1000  R     ← 一个正常的 ELF note
```

壳（已完整解出，算法与常量如下，可离线复现）：

```
mmap(len=0xa3990=670,096) → 把 [0x370008, +670096) 拷进匿名页
解第 1 层 1,684 B : r3=(w|1)+0x95; t=(state+0xB3596479)*r3; out=w^(state+0x84B54C1D); state=t^(t>>17)   (初值 0xF8761DC1)
解第 2 层 667,916 B → dm/layer3_plain.bin（纯算法代码，无字符串）
bx 原厂入口 0x9e6d
```

**26.4 MB 里剩下的 25,822,864 B（file `0x213970..0x1AB4000`）—— 这轮又加了四条检验，仍然解不出东西：**

1. **无引用**：第三层反汇编（257,252 条）里搜 `0x413970 / 0x213970 / 0xa3990 / 0x1944000` 全 0 命中；搜构造 `.cryseed` / `.region` 路径的立即数（`0x7972632e` 等）也是 0。
2. **无结构**：9 组初值（含 `.cryseed` 切成 4 段当作 state、SEED^C1、~SEED）跑完整条链式 XOR，解出来搜 `\x7fELF / dex\n / PK\x03\x04 / \x1f\x8b / AndroidManifest / CarPlay` 全部 0 命中。
3. **无运行时**：动态写集只有 164 个 4 KB 页（= 壳自己那 670 KB）；页 MD5 6,304 个全唯一、熵恒 8.000。
4. **尾部形态**：payload 结束处紧跟一个合法 ELF note（`Android` / `gold 1.12`），其后 1,504,308 B —— **正好等于原厂 `/init` 的字节数**，其中 1,499,997 个字节是 `0x00`。

**而且 `.cryseed` 这个"授权文件"在整个 1.5 GB 里只出现 1 次** —— 就是根目录那条 dirent 名字本身（`0x1879078`）。没有任何二进制引用它，第三层里也没有。它写进去就没被读过。
→ `.cryseed`(16 B `557eac772b4c70ba6f8a2c9b21422d6d`) 与 `.region`(`"CHN\n"`) 是**标记/水印**，不是要被消费的密钥。

## 七、所以"授权解锁 `/init` 载荷"这条假设不成立

四条独立证据，任意一条都足以否掉：

1. 刷机路径（`updater-script` + `update-binary`）里没有激活步骤，也没有任何读 `.cryseed` 的代码；
2. `.cryseed` 全盘只有文件名那一处，没有任何读取者；
3. 壳自身的代码不引用 payload 的边界，也不引用这两个文件名；
4. payload 用已恢复的算法 + 9 组初值都解不出任何结构。

真要把 26.4 MB 当"加密载荷"，必须同时满足：有代码读它、有密钥喂它、有触发条件 —— 这三者在整个固件里都不存在。

## 八、那 CarPlay / AndroidAuto 的实体到底在哪

| 层 | 位置 | 说明 |
|---|---|---|
| 能力 | `/vendor/lib/libsimfapple.so`、`libsimfengine.so`、`libsimfhal.so` | iAP2/MFi 协议栈；`libsimfapple.so` 硬编码 `/dev/i2c-3`；`ADMETA_OPTION_CARPLAY_KEYCHAIN_PATH=/run/media/rw/carplay/Library/KeyChains` |
| 壳 | `/system/app/CarPlay/CarPlay.apk`（37,480 B） | `classes.dex` 只有 156 B；真内容是 `AndroidManifest.xml`(12.9 KB) + `res/xml/carplay_keys.xml` + 图标 |
| 壳 | `/system/app/AndroidAuto/AndroidAuto.apk`（33,463 B） | 同上，空壳 |
| 数据 | `/system/app/ProjectedDB/ProjectedDB.apk`（4,590,558 B） | 投射配置库 |
| 服务 | `/vendor/app/HumaxCarlife/HumaxCarlife.apk`（2,954,938 B） | 唯一**真正注册成功**的投射包（`com.humaxdigital.carlife`），由 BootReceiver/投影事件拉起，无 LAUNCHER activity |

即：**底层能力 + 注册壳都在，唯一缺的是"用平台密钥重签"这一步**，不是缺藏在 `/init` 里的代码。

## 九、想造自己的升级包，正确做法（可执行）

不要去"搬包"，而是完全照 DRIVEMODS 的路子，只换密钥：

1. 准备改好的 `system.img` / `vendor.img`（我们已经能自建，见 `tools/ext4write.py` 等）。
2. 用 `img2sdat`（或 AOSP 的 `block_image_update` 同款格式）生成 `system.new.dat`→`brotli`→`system.new.dat.br` + `system.transfer.list`（vendor 同理）。
3. 抄现成包的骨架：`META-INF/com/android/metadata`（改 `post-build` / `post-timestamp`）、`update-binary`、`updater-script`（四步照抄）、`compatibility.zip`、`recovery_mcuif_svc_static`。
4. 用**自己的** RSA-2048 密钥生成证书，签 `MANIFEST.MF`→`CERT.SF`→`CERT.RSA`；同证书导出 `p7_custom.der` 覆盖包外那份；`p7sig.der` 保留或一并换掉。
5. 打包成 zip，命名 `bhcn-t3103c_update_custom.suf`，交给 `stage-2/bhcn-t3103c_flash_tool.exe` 走 3 阶段刷写。

因为设备端不 pin custom 公钥（第四节），**换掉证书后这套包照样能刷** —— 这就是"直接替换密钥"的完整落地路径，也是这条产品线的护城河所在（护城河只有签名仪式，没有算法）。

## 十、复现命令

```powershell
# 1. 看 OTA 结构
python -c "import zipfile;z=zipfile.ZipFile(r'...\stage-3\bhcn-t3103c_update_custom.suf');[print(i.file_size,i.filename) for i in z.infolist()]"
# 2. 读 updater-script / metadata
# 3. 抽两张证书的 RSA 模数并全盘比对（本节数据来源）
python qemu_work\dm_p7key.py ; python qemu_work\dm_trust_anchor.py
# 4. /init 壳与载荷检验
python qemu_work\dm_payload_dec.py ; python qemu_work\dm_payload_score.py
# 5. 反查某段字节属于哪个文件
python qemu_work\dm_who_hits.py
```
