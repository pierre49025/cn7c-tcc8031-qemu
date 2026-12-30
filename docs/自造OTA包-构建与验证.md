# 自造 OTA 包（.suf）：构建过程与验证结果

目标：不改设备信任链，只换密钥，照 DRIVEMODS 的格式造一个自己签的 OTA 包，并在虚拟机里把"包内容 == 上机内容"验穿。

## 一、产物（`qemu_work\newpkg\ota_self\`）

| 文件 | 大小 | 说明 |
|---|---|---|
| `bhcn-t3103c_update_custom.suf` | 999.9 MB | 14 个条目的 BLOCK OTA zip（结构与原厂同） |
| `cert_custom.rsa` | 1,232 B | 我们新证书的 PKCS#7（= 包内 `META-INF/CERT.RSA`） |
| `p7_custom.der` | 1,232 B | 同一证书的 detached PKCS#7 |
| `key.pem` / `cert.pem` | — | RSA-2048，主体 `CN=CN7C OTA K1, O=CN7C Custom Build, C=CN`，10 年期 |
| `system.transfer.list` / `vendor.transfer.list` | — | 从镜像重新生成的游程表（版本 4） |
| `system_rebuilt.img` / `vendor_rebuilt.img` | 1.5 GB / 512 MB | 从包里回读还原出来的镜像（自检用） |

## 二、构建链（`tools/dm_ota_build.py`）

1. **重算 transfer.list**：逐 4 KB 块判零，合并游程，输出 `4 / <总块数> / 0 / 0` + `new|zero <count>,<dst>,<src>`。
   - system：393,216 块，零块 **47,328**，数据块 **345,888**（与原厂包的数字**完全一致**）
   - vendor：131,072 块，零块 3,549
2. **生成 new.dat + brotli(quality=6, lgwin=24)**：跳过零块，数据按游程顺序拼接。
   - `system.new.dat.br` 680.2 MB、`vendor.new.dat.br` 322.0 MB
   - 注意：本包的 `new.dat` **没有命令头**（解压出来直接从镜像第 0 字节开始），映射关系全靠 transfer.list。
3. **签名**（signapk 同格式）：
   - `MANIFEST.MF`：`Manifest-Version: 1.0` + 每条目 `Name:` / `SHA-256-Digest:`
   - `CERT.SF`：`Signature-Version: 1.0` / `Created-By: 1.0 (Android SignApk)` / `SHA-256-Digest-Manifest` + 每节摘要
   - `CERT.RSA`：PKCS#7 detached（NoAttributes / Binary / SHA-256）
4. **组装 zip**：骨架取自原包（`update-binary`、`updater-script`、`compatibility.zip`、`recovery_mcuif_svc_static`、`metadata` 只改 `post-timestamp`），DEFLATE 流式写入。

## 三、验证结果

### 1) 回读自检（`tools/dm_ota_verify_self.py`）

解压我们的 `new.dat.br` → 按 transfer.list 还原 → 与源镜像比 md5：

```
system: 源 1a565dd30504ec74dc10c256817de0c1  还原 1a565dd30504ec74dc10c256817de0c1  一致 True (1,610,612,736 B)
vendor: 源 0ebedd742914cb8e2676bbaf6d70ef67  还原 0ebedd742914cb8e2676bbaf6d70ef67  一致 True (536,870,912 B)
```

### 2) 签名自洽

```
CERT.RSA 证书主体 = CN=CN7C OTA K1,O=CN7C Custom Build,C=CN
SHA-256-Digest-Manifest 与 MANIFEST.MF 实际摘要: 一致
11 个条目摘要逐条与包内文件比对: 全部一致
```

### 3) 虚拟机实跑（关键）

把**从包里还原出来的** `system_rebuilt.img` + `vendor_custom.img` 拼回整盘（`tools/dm_build_emmc2.py`，清零 userdata 首 64 MB / cache 首 8 MB），QEMU 起机：

```
[cmd] console at 98s
[cmd] package service ready=True at 292s
$ cat /system/etc/init/zz_console.rc
on boot
    start console
on property:init.svc.logd=running
    start console
$ pm list packages -f | grep -i carlife
package:/vendor/app/HumaxCarlife/HumaxCarlife.apk=com.humaxdigital.carlife
$ getprop ro.build.fingerprint
HYUNDAI/bhcn_t3103c/bhcn_t3103c:9/PCR1.181012.002/CN7C.CHN.SOP.T.V1.0.220924:userdebug/release-keys
```

`zz_console.rc` 是我们自己注入的、原厂 DRIVEMODS 包里**不存在**的文件 —— 它在客机上被读到、被 init 执行、把串口 shell 拉起来。这就把"包内容 → 上机内容"整条链验证闭合了（这个镜像的 delta 就是它）。

## 四、能验 / 不能验

| 环节 | 结论 |
|---|---|
| 我们压的 `new.dat.br`+`transfer.list` 内容正确 | ✅ 离线回读 md5 一致 |
| 包内镜像能起机、改动生效 | ✅ 串口 shell 实测（注意客机画面本身全黑，只能用串口） |
| 签名语义自洽（清单/签名块/证书） | ✅ 静态校验 |
| **设备是否接受这张自签证书、`block_image_update` 能否写盘** | ❌ 只能在真机走 `stage-2\bhcn-t3103c_flash_tool.exe` 验；虚拟器没有 recovery/updater 路径 |

## 四点五、K2 版：证书"抄成"原厂那张（只换密钥）

`tools/dm_ota_resign.py` 产出 `newpkg\ota_self_k2\`：

| 字段 | 原厂 custom 证书 | 我们的 K2 证书 |
|---|---|---|
| Subject / Issuer | `CN=HUMAX OTA K2, OU=Custom Build, O=HUMAX, C=CN` | **完全相同** |
| 序列号 | `0xeed7d4e7b99a6e6b` | **完全相同** |
| 有效期 | 2026-08-12 07:51:35Z → 2036-08-09 07:51:35Z | **完全相同** |
| 扩展 | 无 | 无 |
| 公钥 | RSA-2048（原厂私钥） | RSA-2048（**我们的**，模数不同） |

`bhcn-t3103c_update_custom_k2.suf` 999.9 MB，14 条目；与前一版**数据条目内容逐条 sha256 完全一致**，仅 `MANIFEST.MF` / `CERT.SF` / `CERT.RSA` 三件换成 K2 签名；包内证书主体已核对为 `CN=HUMAX OTA K2…`、序列号一致、`CERT.SF→MANIFEST` 自洽、11 条目摘要全绿。

`cert_custom.rsa`(1,246 B) 与 `p7_custom.der`(1,246 B) 一并换新，可直接覆盖刷机包根目录那两个同名文件。

## 五、复现

```powershell
python qemu_work\dm_ota_build.py                 # 约 1.7 分钟出包
python qemu_work\dm_ota_verify_self.py           # 回读还原 + md5
python qemu_work\dm_build_emmc2.py qemu_work\system_emmc.img `
       qemu_work\newpkg\ota_self\system_rebuilt.img `
       qemu_work\dm\vendor_custom.img qemu_work\newpkg\emmc_ota.img
python qemu_work\dm_cmd.py qemu_work\newpkg\emmc_ota.img qemu_work\dm_ota_cmds.txt
```
