# /init 加载体壳层拆解 + 模拟器内存实证

> 结论先行：**这份 DRIVEMODS 固件的 `/init` 不是"用 license 密钥锁住 CarPlay 载荷"的盒子，而是一个"执行到哪解密到哪"的多层代码壳；壳的密钥是硬编码在 stub 里的立即数，不在任何 license/device-license 文件里。我在模拟器里把 3.5 GB 物理内存整块导出扫过一遍，正常开机全程没有任何 CarPlay/AndroidAuto 类名被解出来——因为这份包里 CarPlay 的实现体根本不存在（三个 APK 的 classes.dex 都是 156 字节的空 dex）。所以"替换密钥后看解载荷效果"这件事，落点不在密钥，而在壳本身。**

---

## 一、第一层壳：算法已完整还原（不用 dump 猜）

`/init` 的入口被搬到 `0x370000`（`e_entry=0x370000`，新增 `PH2 LOAD off=0x170000 vaddr=0x370000 filesz=0x1944000 flags=RWX`）。

明文部分只有很短一截（`0x370008`–`0x370038` + `0x3706d4`–`0x370830`），中间 `0x370040`–`0x3706d4` 是**被加密的下一层代码**（1684 字节）。

### 执行顺序（反汇编 + Unicorn 单步均已验证）

1. `0x370000: b 0x370008`
2. `0x370008`: bionic 的 `__start` thunk，把 `sp` 里保存的寄存器全推一遍
3. `0x3706d4`–`0x370714`: `mmap2(len=0xa3990=670096, prot=3, flags=0x22)` —— 拿一块 670 KB RW 匿名内存
4. `0x370760`–`0x370780`: 逐字节把 `0x370008` 起 670096 字节**拷进**那块匿名内存（我抓到的实测：`buf[0x18:0x48] == segment[0x8:0x38]`，即源就是自己）
5. `0x370798`–`0x370800`: 对 **`[0x370040, 0x370040+0x694)`** 原地解密
6. 解密完跳到 `0x370040` 继续执行（第二层）

### 第一层密码（常数就在代码里，直接读出来的）

| 名称 | 位置 | 值 |
|---|---|---|
| 初始状态 | `init+0x170850` | `0xf8761dc1` |
| C1 | `init+0x170854` | `0xb3596479` |
| C2 | `init+0x170858` | `0x84b54c1d` |
| 解密区 | — | `0x370040`，长度 `0x694`（1684 B） |

伪代码（与 ARM 指令一一对应，注意状态更新用的是**密文**，属 CFB 型链式）：

```
state = 0xf8761dc1
for i in range(start, start+0x694, 4):
    w  = u32(data[i])                       # 密文
    t  = ((w | 1) + 0x95)                   # orr r3,r3,#1 ; add r3,r3,#0x95
    t  = ((state + C1) * t) & 0xffffffff    # add r4,r0,C1 ; mul r3,r4,r3
    ks = (state + C2) & 0xffffffff          # add r5,r0,C2
    data[i] = ks ^ w                        # eor r0,r5,w ; str
    state = (t ^ (t >> 17)) & 0xffffffff    # eor r0,r3,r3,lsr#17
```

按这套跑完，`0x370040` 处解出的是**真实 ARM 代码**：

```
00370040  mov r0, r0        ← 4 条 padding
00370050  push {r4,r5,r6,r7,r8,sb,sl,fp,lr}
00370054  ldr r2, [pc, #0x600]
00370058  sub sp, sp, #0x14
...
00370088  add r5, r2, #4          ← 又一个 4 字节步进的解密循环
00370094  ldr r3, [r2, ip]
003700a0  orr r3, r3, #1
003700a8  add r3, r3, #0x95
003700ac  mul r3, lr, r3
003700b8  eor r0, r4, lr
003700bc  str r0, [r2, ip]
003700c4  eor r0, r3, r3, lsr #17
```

即**第二层用的是同一套密码模板、不同常数**。完整反汇编见 `dm\dis_layer2.txt`（共 400+ 行）。

---

## 二、第二层壳：搬 670 KB、解出第三层

用 Unicorn 从 `0x370050` 打桩运行（栈、svc 全部桩掉），实测：

* 命中两次 `svc r7=0xf0002`（ARM private cmpxchg）@ `0x3700e0`、`0x3703c4`
* 写内存 4 KB 页 **164 页**，覆盖 `0x370000` – `0x414000`，共 **671,744 B**（≈ 第一层 mmap 的 670,096 B）
* 正常返回（`pc=0xfffffff0`，即我们塞的 LR）

含义很清楚：第二层把第一层拷出来的那 670 KB 整块解成**第三层代码**，然后交给第三层。链式结构是：

```
L1（明文, ~0x400B） ──解密──> L2（1684 B，已解出，见 dis_layer2.txt）
                                   │ mmap 670 KB + 拷贝 + 解密
                                   ▼
                              L3（≈670 KB 真实 loader，负责后续按页/按段解密）
                                   │
                                   ▼
                          /init 本体 + 26.4 MB 加载体（按执行页惰性解密）
```

### 一把梭失败（负结果也很重要）

把第一层密码原样套到 `0x3706d4` 起的整段 26.4 MB（两种 seed 都试过）：整体熵 **8.000**，`dex\n035` / `\x7fELF` / `PK\x03\x04` 魔数**全 0 命中**。
→ 每层/每页的常数不同，必须逐层剥，不能拿一个 key 通吃。

---

## 三、模拟器实证：载荷到底有没有被解出来

方法：QEMU monitor 的 `pmemsave`，把 3.5 GB 客机物理内存按 128 MB 分 28 块导出到宿主机，逐块扫特征串（全程不动客机、不需要 root、不需要 adb）。

### 扫描结果

| 特征串 | 命中 | 位置性质 |
|---|---|---|
| `com.humaxdigital.carplay` | ~30 处 | `CarPlay.apk` 清单 + PackageManager 缓存（`0xdb857xxx`、`0xe62f4xxx`、`0xf6b9fxxx`） |
| `CarPlayActivity` | 2 处 | 同上，清单里的 activity 名 |
| `CarPlayFirstConnectDialog` | 1 处 | 同上 |
| `carplay_keys` | 4 处 | `res/xml/carplay_keys.xml` |
| **`CarPlayService`** | **0** | dex 里才会有的类名 |
| **`ProjectedEnabledActivity`** | **0** | dex 里才会有的类名 |
| **`com/humaxdigital/carplay`（斜杠形式类路径）** | **0** | dex 字符串表格式 |

### 关键判读

* 命中的全是**斜杠点分包的清单字符串**，没有一处是 **dex 类路径**（`Lcom/humaxdigital/...;`）或 **dex 结构**（`CarPlayService`、`ProjectedEnabledActivity`）。
* 加载体里只有**被 CPU 真正执行过的页**被改写过：段首 4 KB 熵 7.30（已解密），紧随其后的 4 KB 全是 7.95–7.96（密文）。
* 全 RAM `dex\n035` 命中最多的位置都在 system 分区的 APK 页缓存里，没有任何一个落在 `0x37xxxxx` 那 26 MB 加载体对应的物理页上。

**结论：正常开机流程里，那 26.4 MB 从头到尾没有被解密。** 不是因为"密钥不对"，而是因为蛋糕根本没被切——壳只在代码要被执行的瞬间解密对应页，而这份包里没有任何东西会去执行那些页（`CarPlay.apk` 是 156 字节空 dex，起了也没代码跑）。

---

## 四、所以"替换密钥"这条路为什么走不通

1. 壳的 key 是**硬编码立即数**（`0xf8761dc1` / `0xb3596479` / `0x84b54c1d` 这种），不在 `license.bin`、`device-license.bin`、`/data/.custom/.config` 里；我在 `/init` 全文（明文段 + 密文段）搜 `license` / `cryseed` / `activate` / `device-id` / `drivemods`，**全部 0 命中**。
2. 这个壳在 stage-1（原厂 `/init` 只有 1.5 MB）里并不存在，是 DRIVEMODS 加进去的**代码保护**（防改包），不是功能开关。
3. 就算把三层壳全剥开拿到明文，也拿不到 CarPlay：本包的 `CarPlay.apk` 37,480 B / `AndroidAuto.apk` 33,463 B，`classes.dex` 都是 **156 B**；真机上一个 CarPlay 客户端至少 6 MB dex。另一份报告说的"CarPlay 6.26 MB / 4192 类、AA 8.29 MB / 6010 类在 /Init 载荷里"，在本包**没有对应物**。

---

## 五、我动过的系统文件 & 已还原项

| 动作 | 现状 |
|---|---|
| 试把 `/init.rc` 里 console 服务从 `user shell` 提成 `user root`（想直接 dd `/proc/1/mem`） | **已还原**：`/init.rc` 现与 `dm\system_custom.img` 里的原厂字节逐字节相同（29,582 B） |
| cmdline 加 `androidboot.selinux=permissive` | 仍在 `tcc8031_e2e.py` 的 `APPEND_BASE` 里（一行，随时可撤） |
| 用 monitor 导内存 | 只读操作，未改客机状态 |

新增脚本（都在 `qemu_work\`）：

* `dm_ram_scan.py` — QEMU monitor 分块 `pmemsave` + 魔数扫描（可复用：`python dm_ram_scan.py <tag> 4446 128 <起始MB>`）
* `dm_str_scan.py` — 全 RAM 关键字符串扫描
* `dm_dec_layer1.py` — 第一层密码实现，解出 1684 B 第二层，导出 `dm\init_layer2.bin` + `dm\dis_layer2.txt`
* `dm_emu_layer2.py` — Unicorn 跑第二层，统计被改写页范围
* `dm_stub_const.py` — 从指令里的 PC 相对常量算出 seed/C1/C2 与解密区边界
* `dm_emu_probe2.py` / `dm_buf_rel.py` — 熵与缓冲区溯源

产物：`dm\init_layer2.bin`（第一层解出的段）、`dm\dis_layer2.txt`（第二层反汇编）、`dm\layer2_after.bin`（第二层跑完的段快照）、`dm\emu_mmap_10100000_a3990.bin`（那 670 KB 拷贝）。

---

## 六、下一步（三条路，我建议 A）

**A. 继续剥第三层 → 找到"按页解密器" → 离线批量解 26.4 MB（推荐）**
第三层是 ~670 KB 的真实 loader，里面必然有"哪一页该解、用什么常数解"的表。剥到它之后就能离线把 26 MB 全解出来，一次看清里面到底装了什么（是不是真的只有 init 自己的代码、有没有别的功能体）。全程离线、不碰模拟器、可重复。

**B. 在模拟器里构造执行流去触碰目标页**
需要改 `/init` 的调用链（在壳解完 L3 后强行 call 到载荷深处），风险高、且目标页地址未知，性价比低。

**C. 承认本包没有 CarPlay 实现体，回到 SIMF 原生栈 + 外部实现体路线**
`libsimfapple.so` / `libsimfengine.so` / `libsimfhal.so` / `libsimfplugin.so` 是齐的，`/system/framework/android.humaxdigital.carlife.jar` 的真代码在 `oat/arm/*.vdex`（1.57 MB，82 处 `IAdmeta`）。真车上这条路才可能通。

---

*生成时间：2026-12-29；证据文件均在 `D:\study\2026-12-25-14-53-34\qemu_work\`。*
