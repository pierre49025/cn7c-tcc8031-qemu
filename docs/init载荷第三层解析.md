# `/init` 26.4 MB 加载体 —— 第三层解析与"到底解出多少"的定论

对象：DRIVEMODS 定制包的 `system` 分区 `/init`（29,504,564 B）。对比基准：stage1 原厂 `/init`（1,504,308 B）。

## 一、结论（先看这个）

| 问题 | 结论 | 判据 |
|---|---|---|
| `/init` 的业务逻辑被改了吗 | **没有**，原厂 init 本体逐字节保留 | 文件 0x30–0x1568c0 与 stage1 完全相同；0x1568c0–0x1570f0 只多 2,096 B 链接跳板（veneer） |
| 那 26.4 MB 是"加载体"吗 | 是**自解密壳 + 填充**，不是功能载荷 | 壳只 `mmap(0xa3990=670,096 B)` 并拷贝一次 |
| 26.4 MB 里有 CarPlay / AA 的 dex 吗 | **没有**，25,822,832 B（6,304 个 4 KB 页）从头到尾没被映射过 | 见"随机填充"三条证据 |
| 真正被解密执行的有多少 | 1,684 B（第一层 stub）+ 667,916 B（第二层解出的第三层） | 静态 mmap 长度 + 动态写集 164 页 |
| 能不能跳过壳 | **能**，`e_entry` 改回 `0x9e6d` 即可正常开机 | 已实测：客机过内核、稳定 10 fps 出帧 |

一句话：这份包的 `/init` 是「原厂 init + 一层约 670 KB 的自解密前置代码 + 25.8 MB 随机填充」。所谓"26.4 MB 加密载荷里藏着 CarPlay/AA"在本包**不成立**。

## 二、ELF 程序头对照（stage1 vs stage3）

```
stage1  /init  1,504,308 B   entry 0x9e6d
  PT_LOAD off=0x000000 vaddr=0x008000 filesz=0x1568c0 flags=R+X
  PT_LOAD off=0x1570f0 vaddr=0x1600f0 filesz=0x005714 flags=R+W

stage3  /init  29,504,564 B  entry 0x370000
  PT_LOAD off=0x000000 vaddr=0x008000 filesz=0x1570f0 flags=R+X   ← 只比 stage1 多 0x830
  PT_LOAD off=0x1570f0 vaddr=0x1600f0 filesz=0x005714 flags=R+W   ← 与 stage1 同
  PT_LOAD off=0x170000 vaddr=0x370000 filesz=0x1944000 flags=RWX  ← 新增 26.4 MB
  PT_LOAD off=0x1ab4000 vaddr=0x3ab4000 filesz=0x1000  flags=R     ← 新增 4 KB
  PT_NOTE  ...（原有 4 个 NOTE 段不变）
```

## 三、文件级 diff：只改了三处

逐字节比对 stage1 / stage3，差异区间全部落在三处：

1. **0x18–0x2d**：ELF 头里的 `e_entry`、`e_phoff`、`e_phnum` 等（因为加了段）；
2. **0x1568c0–0x1570c0 之后**：代码段尾部追加 2,096 B —— 反汇编（Thumb）看是 `b.w 0x15e2d4 / 0x15e404 / 0x15e426` 这类**跳板指令 + 填充**，不是新逻辑；
3. **0x170000 起**：整块新增的 26.4 MB。

`0x30` 到 `0x1568c0` 共 1,404,624 B **完全一致** —— 包括 AOSP init 的所有函数体。

## 四、壳的第一层：只有 670,096 B 被搬进内存

`0x370000`（新入口）执行的是一条 bionic `__start` thunk，随后：

```
0x3706d4  mmap2(len=0xa3990=670,096, prot=3, flags=0x22)
0x370760  逐字节把 [0x370008, 0x370008+670096) 拷进匿名页
0x370798  [0x370040, 0x370040+0x694) 原地解密 1,684 B
0x370804  svc 0xf0002  cacheflush(0x370040, 0x3706d4)
0x370818  bx → 0x370040（第二层）
```

- `PH2.filesz` = 0x1944000 = 26,492,928 B
- 壳搬运 670,096 B
- **比值 39.5×**：文件里每 40 个字节只有 1 个被真正读进来

第二层（1,684 B）再对 `0x370864–0x413970`（667,916 B）和 `0x406ff0–0x40d7a0` 做同款 CFB 解密并 cacheflush，然后跳到原厂入口 `0x9e6c`（ARM 态会崩，`0x9e6d` Thumb 态才正常，已实测）。

## 五、第三层内容（已导出）

- 文件：`qemu_work/dm/layer3_plain.bin`，**667,916 B**
- 线性 Thumb-2 扫描出 257,252 条指令，代码密度正常（不是密文）
- 命中指纹：`movw r5,#0xe995 / movt r5,#0x5bd1` 后接 `mul / eor.w r7,r7,r7,lsr#24 / mul` —— 这是 **MurmurHash2**（m=0x5bd1e995, r=24）的标准实现，另有一段 4 字节步进的循环（`0x3cb838–0x3cb8c6`）
- 整块**没有任何有意义的 ASCII 字符串**（`/dev/`、`.so`、`lzma`、`AES` 全部 0 命中）→ 说明它是纯算法/工具代码（哈希、编解码工具函数），不是带路径和文件名的业务逻辑

> 结论：第三层是"前置工具库"，配合原厂 init 工作；它不含 CarPlay 客户端，也不含文件名表。

## 六、剩下 25.8 MB 是随机填充（三条证据）

统计区间：`0x170000 + 0xa3990` 到 `0x170000 + 0x1944000`，共 **25,822,832 B / 6,304 个 4 KB 页**。

1. **页唯一性**：6,304 个 4 KB 页的 MD5 **全部互不相同**（重复页 0）；
2. **字节分布**：任意 256 KB 内 256 个字节取值的计数在 936–1099 之间（理论期望 1024）→ 均匀随机；
3. **熵**：按 2 MB 分块，熵恒为 **8.000**（不是压缩数据的 7.9x，而是打乱的均匀分布）。

叠加"从未被 mmap、从未被写入（动态写集只有 164 个 4 KB 页，即 0x370000–0x414000 这一段）"，可以判定：**这 25.8 MB 是为了把 `/init` 撑到 29.5 MB 的随机填充**，用途是伪装体积 / 阻碍按大小做差分，不含任何可解出的内容。

## 七、对"解 CarPlay"的意义

- 想从 `/init` 里"解出 CarPlay 6.26 MB / 4192 个类"这条路，**在本包上走不通**：载荷里没有 dex，第三层没有字符串表，尾段是随机数。
- CarPlay 的真实组成在这份固件里是：`/vendor/lib/libsimf*.so`（iAP2 协议栈，`libsimfapple.so` 硬编码 `/dev/i2c-3`）+ `/system/framework/oat/arm/android.humaxdigital.carlife.vdex`（1,567,980 B，19 处 `phoneprojection`、570 处 `carlife`）+ `/system/app/CarPlay/CarPlay.apk`（37,480 B：12.9 KB 的 `AndroidManifest.xml`、`res/xml/carplay_keys.xml`、图标，`classes.dex` 只有 156 B 的空壳）。
- 也就是说：**底层能力齐全、注册壳也在，缺的是把投射源真正挂到设置页的那一步（激活/注册）**，而不是缺一份藏在 `/init` 里的代码。

## 八、顺手可用的两个副产品

1. **瘦身**：新包里把 `/init` 换回 stage1 的 1.5 MB 原厂 init，`system` 分区立省 28 MB，且开机不再跑这层壳（少一次 670 KB 解密 + 2 次 cacheflush）。
2. **取证**：`dm/layer3_plain.bin` 可直接当"DRIVEMODS 前置工具库"样本，后续要复刻它的哈希/校验逻辑时不用再跑模拟器。
