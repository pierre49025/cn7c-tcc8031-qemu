# Korea Projection 研究笔记（对照本工程 CN7C / Gen5W）

- 项目：`StopDragon/korea-projection`，AGPL-3.0，275★ / 38 fork / 109 commits
- 定位：**NEMESIS 包**（USB 安装的打包/插件体系），给韩国现代·起亚 **Gen5W** 导航主机开启**无线 CarPlay / 无线 Android Auto**
- 状态：**2026-12-28 宣布开发结束**，最终版 1.8.2；后续迁移到 NEMESIS 1.17.4+ 的两个官方包 `wireless.projection`、`projection.carplay-aa`
- 依赖：NEMESIS ≥ 1.17.2、HMG-API **1.1.0（不能升级）**、Korea Projection 本体

## 一、它到底做了什么（机制拆解）

关键认知：**它不实现 CarPlay**。韩国 Gen5W 原厂就支持**有线 CarPlay**，这套包做的是把「无线」这条路打通 + 把导航引导接到仪表/HUD。

三层组成：

| 层 | 组件 | 作用 |
|---|---|---|
| 打包/安装 | NEMESIS（xwtk） | FAT32 U 盘装 `NEMESIS.data` + `packages/korea.projection.zip`，无需拆机、无需解锁 |
| 能力开关 | HMG-API（VysseCodes）的 `wireless-carplay-aa` 模式，加「韩国车 build」 | 用Java hook（`hooks.jar`）＋补丁，改主机里的投射配置，让无线 CarPlay/AA 可用 |
| 本项目 | `korea.projection` 包 + `hmgapi-mod/` | 补韩国车 patch 集、自动装无线模式、状态页/自检/卸载回滚、USB Wi-Fi 网卡支持 |

技术细节（从 `hmgapi-mod/README.md` 摘）：

- 上游 HMG-API 模式目录 `mods/wireless-carplay-aa/`，本项目的 fork 从 `v1.0.2` 起；
- 改动点很集中：`mod.json` 加韩国车清单（含 `hmgapi.wifi` 标记有无 Wi-Fi 芯片）、`patches.json` 加车型码、新增 patch 集 `kor` / `depehev` / `dn822hev`（`stock` = 13 个原厂文件的 md5 文本，`expect` = 空文件）；
- **补丁里不含任何原厂程序片段**，只做「替换/对齐」；
- 分发包用**开发者自己的密钥**重签 `META-HMGAPI/`，HMG-API 侧「信得过的作者清单」并不拦（这一点是它能装进去的前提）；
- `hooks.jar` 的字节取决于 d8 版本：JDK 17 + SDK build-tools 37.0.0（d8 9.2.4）可复现上游 v1.0.2 的 SHA-256 `b8525dfc…`。

### 无线是怎么"开"出来的
1. 韩国 5W 固件里 **Wi-Fi 模块被禁用**（能开热点但默认关），所以原厂不给无线投射；
2. 包启动时打开 Wi-Fi、起热点与 DHCP，并把被锁的 Wi-Fi 配置文件**改属主/权限**（卸载时还原，且卸载刻意不重启 Wi-Fi，避免 BT/Wi-Fi 模块复位后蓝牙 CarPlay 失效）；
3. 没有 Wi-Fi 芯片的车，走 **USB Wi-Fi 网卡**（1.8.0 起）：ipTIME A3000MINI、Archer T3U、NX-AC1300、AX900MINI、Archer T3U Nano —— 状态页"高级"里开关，要求插着网卡冷启动；
4. 用的是 `192.168.43.x` 网段，避开车机 ADB TCP 冲突；内置防火墙的车（如 Casper EV）另开 AA 通道（`aa_firewall`）；
5. 反复短时间重启会被 HMG-API 的"启动保护"关掉无线 → 文档要求开机后 **3–5 分钟**再重启。

### 车种覆盖与"自动尝试"
- 已确认 **67 种**（按年款/动力分列），含 K5 DL3 四档：`DL3`（2020 汽油）、`DL3HEV`（2020 混动）、`DL322`（2022 汽油）、`DL3HEV22`（2022 混动）；另有 2 种试验中；
- 列表里没有的韩国车（固件串 `*.KOR.*`）插上也会**自动尝试**：按车型码匹配 patch 集，匹配不上仍尝试通用流程；
- 状态页给出颜色判定（绿=就绪/已连、黄=需确认、红=故障）+ 三行摘要（安装 / 无线 Wi-Fi / 手机连接），一键生成"报告文件"（U 盘 `KoreaProjection-report` 三个文件）提交 issue；
- 仪表/HUD 引导：只能拿手机地图 App 给的信息（下一转类型/方向/距离/路名），逐版修 `tbt_fit`、`star_popup_skip` 等参数，做不到原厂级（匝道、Y 字路口、环岛形状会缺）。

## 二、和我们的 CN7C 是什么关系

我们这套固件是 `HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C` —— **同一个 Gen5W 平台的中国版**（TCC8031，Humax 定制）。差别很关键：

| 能力 | 韩国版（项目目标） | 我们的 CN7C | 证据 |
|---|---|---|---|
| CarPlay 实现体 | 原厂自带（有线 CarPlay 可用） | **空壳**：`/system/app/CarPlay/CarPlay.apk` 37,480 B、classes.dex 156 B | 本工程扫描 |
| iAP2 / MFi 栈 | 有 | **有**：`/vendor/lib/libsimfapple.so` 154 KB（`SimfAppleAuth` / `kIAP2Msg*` 37 条 / `usb://*?vid=1452`） | 同上 |
| USB gadget 侧 CarPlay | 有 | **有**：`init.tcc803x.usb.rc` 里 `sys.usb.config=carplay`（挂 `iap2`、`iap2_ext_acc`、`ncm`、`uac2`，`ifup ncm0`） | 同上 |
| Wi-Fi 硬件/协议栈 | 有芯片但被禁用 | **没有**：无 `/system/etc/wifi`、无 `hostapd` 守护进程（只有 `hostapd_cli`）、无任何 `*wlan*/cfg80211` 内核模块、`/lib/modules` 不存在 | 本轮核对 |
| 无线投射产品层 | 原厂有 + 补丁开启 | 无（设置页只列百度 CarLife） | 早前核对 |
| USB 网卡驱动 | 支持特定 Wi-Fi 网卡 | **只有 USB 以太网**：`asix.ko`、`mcs7830.ko`、`r8152.ko`、`ax88179_178a.ko` | `/vendor/lib/net/usb/` |

结论一句话：**它的思路能借，代码直接用不上**。它是"给已有的原厂无线能力开锁 + 接仪表"，而 CN7C 缺的是实现体本身；它按 `*.KOR.*` 自动尝试，`*.CHN.*` 天然被跳过。

## 三、能借的四条

1. **"USB 网卡"这条路在我们车上要改概念**：韩版用的是 USB **Wi-Fi** 网卡（做 AP）；我们固件里只有 USB **以太网** 驱动。所以可行的等价方案是——USB 以太网卡 + 一台路由器（手机连该路由器 Wi-Fi），让车机与 iPhone 处在同一 LAN，走同网段 AirPlay/发现（DiPlay 的 "existing Wi-Fi / same LAN" 模式正是这个）。
2. **解锁方式参考**：NEMESIS 那套"U 盘 FAT32 + 包目录 + 启动器安装"的形态，比改镜像温和；但依赖它们自家的打包框架与签名体系，没法移植到 CN7C（我们这边是 Humax 的 `HumaxSetupCN7c`/`OtaServiceForVehicle`）。
3. **状态页/自检/一键报告**这个交互设计值得抄：一行颜色判定 + 三行摘要 + 生成诊断文件，正好适合我们这种"改了系统让别人装"的场景。
4. **仪表引导的边界认知**：`TP_CMD_CLU_CARPLAY` / `ID_RX_CLU_CARPLAY` 这套我们固件里也有，但手机只给"下一转"级别的信息——不要期待原厂级路口图。

## 四、不能借的三条

1. **不能指望靠它点亮 CarPlay**：包里没有 CarPlay 实现，也没有 `App`；它改的是原厂配置。
2. **Wi-Fi 是硬门槛**：CN7C 没有 Wi-Fi 芯片、没有 hostapd、没有内核模块，韩版"开热点"那条路不成立；要用无线必须外挂网络（USB 以太网 + 路由器）或补驱动（需要在 Android 内核里加 `cfg80211/mac80211` + 对应网卡模块，工作量大且要重刷 boot）。
3. **签名/信任体系不通用**：HMG-API 那套 mod 签名与信任清单是它们生态内的，CN7C 没有对应宿主。

## 五、下一步可做的实验（按性价比排）

1. **同网段无线验证（最省）**：真车插 USB 以太网卡 → dhcpcd 拿地址 → iPhone 连同一路由器 → 装 DiPlay 选"同一 LAN"，验证 AirPlay 发现与投屏。这一步能把"无线 CarPlay"跑通，且完全不动系统分区。
2. **有线验证**：USB 数据口 + 数据线，DiPlay 走 host 侧（我们 rc 里 `usb_host → drdmode host` 可用），先确认屏幕/触摸/音频。
3. **若要走厂商原生**：先查真车 `/dev/i2c-*` 是否有 `i2c-3` 的 MFi 芯片，再谈补 CarPlay 应用；没有芯片这条线直接死。
4. **Wi-Fi 方案（重）**：给 Android 内核补 `cfg80211` + 网卡模块 + `hostapd`/`dnsmasq` 配置，理论上可复刻韩版"车机自带热点"，但需要重编内核并处理 SELinux 与持久化。

## 六、参考
- 主仓库：https://github.com/StopDragon/korea-projection
- 无线模式对应源码与复现方法：`hmgapi-mod/README.md`（https://github.com/StopDragon/korea-projection/blob/main/hmgapi-mod/README.md）
- 上游：NEMESIS https://github.com/xwtk/hmg_nemesis ；HMG-API https://github.com/Open-HMG/HMG-API
