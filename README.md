# 酷态科 10 号 Ultra 控制台（Windows）

用电脑蓝牙直接控制 **酷态科 10 号 GaN 充电器 Ultra**（型号 `njcuk.fitting.ad1204`），
不需要米家 App、不需要手机。

界面是贴在任务栏右下角的小面板 + 常驻托盘图标，仿米家 App 的手机端布局。

![面板](panel_preview.png)

---

## 免责声明

- 本项目是**个人爱好者作品**，与 **CUKTECH（酷态科）**、**小米 / 米家** 官方**没有任何关系**，
  未获得任何授权、认可或支持。
- 「酷态科」「CUKTECH」「米家」「小米」等名称与标识是各自权利人的商标，本项目仅用于**说明兼容性**。
- 仓库里的产品照片（`assets/_hero_src.png`、`app/ui/charger.png`）来自公开宣传素材，
  仅用于界面展示；图标（`assets/_mi_src.png` 及其生成物）是仿制示意图，**不是**官方图标。
  如果你是其权利人并要求移除，请提 issue，我会立刻删掉。
- 本项目通过逆向分析设备的 BLE 协议实现控制，**非官方接口**，可能随固件更新失效。
  作者不对设备损坏、数据丢失或任何其他后果负责。**请自行评估风险**。
- 涉及的是**高功率充电器**，本项目只操作公开的开关与显示设置（不改电压/电流/保护参数）。

## 功能

- **实时功率**：C1 / C2 / C3 / A 四口的电压、电流、功率、充电协议（PD / PPS / QC / UFCS / SCP…），
  设备主动推送 + 10 秒兜底轮询
- **场景模式**：AI 智能 / 数码生态(Apple) / 单口 / 均衡
- **显示设置**：息屏时间（1/5/10/30 分钟、常亮）、空闲息屏、屏幕方向锁、语言（中/英）
- **端口开关**：C1 / C2 / C3 / A 逐口启用 / 停用
- **倒计时**：每口 0–120 分钟（0 = 关闭）
- **USB-A 小电流模式**
- **托盘小面板**：点托盘图标弹出/收起，失焦自动收起，不在任务栏留按钮
- **面板内登录**：首次启动直接在面板里扫米家二维码（或走浏览器登录），自动保存凭据并连上
- **24 小时记录**：托盘常驻时每 10 秒把四口电压/电流/功率写一行 CSV，自动标出「空口却带电」这类异常（详见下文）
- **随 Windows 启动**：面板里一键开关（写 `HKCU` Run 项，不用管理员）
- 断线自动重连；蓝牙栈卡死时自动**复位蓝牙无线电**（关 → 开）再重连

> 说明：充电器屏幕上的**画面内容不能自定义**。固件只画自己的那几套界面，
> 协议里没有图片上传通道；能改的只有上面那些设置（息屏、方向、语言）。
> 想要能放图片/动图的屏，是另一款产品（酷态科 AP01 万象屏）。

## 安装

### 方式 A：下载打包好的 exe（推荐，不用装 Python）

1. 打开 [Releases](https://github.com/li-hardy-han/cuktech-10-ultra-control/releases) 页面，
   下载最新的 `Cuktech10U.exe`
2. 单独建个文件夹放它（比如 `D:\Cuktech10U\`），双击运行
3. 托盘出现图标后，单击图标弹出面板 → 扫码登录米家账号 → 自动连上充电器

- 首次运行 Windows 可能弹「Windows 已保护你的电脑」，点「更多信息 → 仍要运行」。
  程序没有代码签名，这是正常的。
- **卸载**：退出程序后删掉那个 exe，以及它旁边自动生成的 `config.json`、`settings.json`、`app.log`。
  如果开过开机自启，先在面板「其它 → 随 Windows 启动」里关掉，或删注册表
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\Cuktech10U`。

#### 它出现在哪里？

- **任务栏上没有按钮**（故意的：小面板是"工具窗口"，不占任务栏位置、也不进 Alt+Tab）。
  要看它去**右下角通知区域**找那个黑色 `M` 图标，单击弹出面板，再单击收起。
- 托盘图标被折叠进 `^` 里了的话，把它拖到任务栏上就能固定显示。
- **重启电脑后默认不会自己出现**。想让它开机就在，打开面板 →「其它」→ 把
  **「随 Windows 启动」**打开（写入 `HKCU` 的 Run 项，不需要管理员权限）；
  同时建议开着**「启动时不弹面板」**，开机后就只安静待在托盘里。
  这两项存在 `settings.json` 里，所以重启之后仍然有效。

### 方式 B：源码运行

前置条件：

- Windows 10 / 11，带 BLE 的蓝牙适配器（笔记本内置的通常就行）
- 界面基于 WebView2（Win11 和多数 Win10 自带；缺的话装
  [Edge WebView2 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)）
- Python 3.12

```bat
git clone https://github.com/li-hardy-han/cuktech-10-ultra-control.git
cd cuktech-10-ultra-control
pip install -r requirements.txt
run.bat
```

`run.bat` 等价于 `python main.py`。

> 装依赖时如果卡在 `proxy_tools` 的「Installing build dependencies」，先
> `pip install setuptools wheel`，再
> `pip install --no-build-isolation -r requirements.txt`。
> 国内网络慢可以加 `-i https://mirrors.aliyun.com/pypi/simple/`。

### 方式 C：自己打包成 exe

```
build.bat
```

生成 `dist\Cuktech10U.exe`（单文件，无需装 Python）。需要额外 `pip install pyinstaller`。
第一次运行会在面板里引导你扫码登录，登录后 `config.json` 就写在 exe 旁边；
也可以提前把它放好，启动后直接连。

### 兼容性

目前只在 **酷态科 10 号 Ultra**（`njcuk.fitting.ad1204`，固件 `2.1.2_0073`）上验证过。
同系列其他型号可能能用（协议相同），但没测过，不保证。

## 首次运行：登录小米账号（只需一次）

**推荐：直接在软件里登录。** 第一次启动（旁边没有 `config.json`）时，面板顶部会出现
「登录米家账号」卡片：

![首次运行时的登录卡片（注意：面板是窄条，二维码在卡片里）](login_preview.png)

- **扫码登录**：卡片里显示二维码 → 手机米家 App（我的 → 扫一扫）扫码 → 自动写入 `config.json`
  并连上充电器，不用重启程序
- **浏览器登录**：在默认浏览器里打开小米登录页，登录完成后面板会自动接上
- 账号下有多台设备时会列出来让你选；二维码 5 分钟过期，可点「换一张」刷新
- 之后想换账号或重新拿凭据，点面板底部「其它 → 重新登录米家账号」

**命令行方式**（没有界面时用）：

```
python tools/login.py
```

二维码会存成项目根目录的 `qr.png`，用米家 App 扫它，成功后同样写 `config.json`，
里面是这台设备的 `mac` / `token` / `ble_key`（即 beaconkey）。

- 这些凭据**等同于这台设备的控制权**，不要提交到仓库、不要发给别人。
- 换手机号、重新绑定设备、解绑后重绑，都需要重新登录一次。

## 配置文件

`config.json`（设备凭据，界面里扫码登录后自动生成，参考 `config.json.example`）：

```json
{
  "name": "我的10U",
  "model": "njcuk.fitting.ad1204",
  "mac": "AA:BB:CC:DD:EE:FF",
  "did": "blt.3.xxxxxxxxxxxx",
  "token": "12 字节 hex（24 字符）",
  "ble_key": "16 字节 hex（32 字符）"
}
```

`settings.json`（界面偏好，程序自动创建）：

```json
{ "tray_icon": true, "close_to_tray": true, "flyout": true,
  "auto_start": false, "start_minimized": true }
```

- `tray_icon`：是否常驻托盘
- `close_to_tray`：点窗口关闭按钮时收进托盘（`false` = 直接退出）
- `flyout`：`true` = 贴任务栏的小面板；`false` = 普通大窗口（带标题栏、可缩放）
- `auto_start`：随 Windows 启动（面板里开关即可，等价于写注册表 Run 项）
- `start_minimized`：被自启（或带 `--autostart` 启动）时不弹面板，只留托盘图标

## 命令行工具

源码目录下有几个排障用的脚本：

| 命令 | 作用 |
| --- | --- |
| `python tools/scan.py` | 扫描周围 BLE 设备，标出像酷态科充电器的 |
| `python main.py --scan 20` | 同上，走已打包程序（含蓝牙无线电自动开启） |
| `python tools/status.py` | 连接 + 认证，打印全部可读属性与实时端口数据 |
| `python tools/ctl.py list` | 同上，紧凑输出 |
| `python tools/ctl.py get 6` / `set 6 2` | 读 / 写单个 PIID |
| `python tools/ctl.py ports 15` | 端口开关（位掩码：bit0=C1 … bit3=A） |
| `python tools/diag.py` | 打印命令通道原始帧，排查协议问题用 |

## 项目结构

```
main.py                 入口（--tk 旧界面 / --scan 扫描）
app/
  session.py            BLE 会话线程：连接、认证、推送、重连、无线电复位
  webui.py              pywebview 桥 + 小面板/托盘逻辑
  xlogin.py             米家登录流程（扫码 / 浏览器登录，写 config.json）
  memtune.py            内存优化：WebView2 启动参数 + 面板收起后回收工作集
  monitor.py            24 小时电压/电流/功率 CSV 记录与异常判定
  tray.py               托盘图标（pystray）
  settings.py           界面偏好持久化
  gui.py                旧的 tkinter 界面（--tk）
  scancli.py            --scan 实现
  ui/                   index.html / style.css / app.js / charger.png
src/cuktech_ble/
  protocol.py           协议常量、PIID 表、编解码
  controller.py         BLE 控制器（认证、加密、MiOT 命令通道）
state.py                设备状态解码
state_protocol_v2.py    端口数据解码（电压/电流/协议）
tools/                  登录、扫描、探针、图标/图片生成脚本
  report.py             汇总 24 小时 CSV（文字报表 / 合并 CSV / SVG 曲线）
```

## 工作原理（简述）

- 设备走小米 MiOT BLE 协议：服务 `0000fe95-…`，命令通道 `…001a`（写）/ `…001b`（通知），
  认证通道 `…0010` / `…0019`。
- 认证：设备初始化 `0xa4` → `CMD_LOGIN(0x24)` 交换 16 字节随机密钥 → HKDF 派生会话密钥
  （salt/nonce 来自交换数据，key = `token`）→ 双向 HMAC 校验 → `0x21` 成功。
- 之后所有属性读写都是「头部帧 → 等 `RCV_RDY` → 加密数据帧 → 等 `RCV_OK`」的两段式事务，
  **严格串行**；设备会穿插自发推送帧，必须跳过而不能中断事务。
- 属性名（SIID=2）：1–4 端口数据、5 场景模式、6 息屏时间、9–12 各口倒计时、13 语言、
  15 USB-A 小电流、16 端口位掩码、19 空闲息屏、20 方向锁、14 进入界面（只写，实测无效）。

## 已知限制

- **一台设备同时只能被一台主机连接**：手机米家 App 或另一台电脑连着时，本程序会连不上
  （表现为一直「连接中…」或"扫描不到设备"）。请先断开其它主机。
- 充电器空闲一段时间会停止广播，扫描不到属正常；插上负载或按屏幕即可唤醒。
- 如果**连续多次**扫描不到、且其它设备（手机）都能看到它，说明充电头的 BLE 芯片挂住了：
  **断电 10 秒再插上**即可恢复（这是官方 App 也会遇到的固有限制，软件层无法绕过）。
  程序已做缓解：连接前先扫描再连、禁用 Windows GATT 缓存、连接后校验 `0xFE95` 服务，
  以及失败后自动复位蓝牙无线电。
- Windows 蓝牙栈偶尔会卡死（扫描到 0 个设备）：界面右下角的「复位蓝牙」按钮可恢复。
- 写入是否生效只能用「回读」验证；`PIID 14 进入界面` 设备只回 ACK、屏幕不变，已从界面移除。

## 24 小时记录

面板里「其它 → 24 小时记录」显示今天已有多少条、峰值电压/功率、异常次数，
点「打开记录文件夹」直接跳到 CSV 所在目录（默认是 exe 旁边的 `logs\`）。

- 文件：`logs\monitor-YYYYMMDD.csv`，一天一个；告警单独写 `logs\alerts-YYYYMMDD.csv`
- 频率：默认 10 秒一条（`settings.json` 的 `monitor_interval` 可改，单位秒）
- 列：`ts,host,iso,mode,mask,total_w,flag` + 每口 `c1_v/c1_a/c1_w/c1_p/c1_on/c1_st`
  （`_st` 是设备报的原始在位标志，0 = 这一口没插东西）
- 保留：默认 180 天，超期自动删旧文件（`KEEP_DAYS`）

**异常是怎么判的**：只有在「这一口没插设备」(`_st == 0`) 却仍然有电压时才算异常 ——
`> 5.5 V` 记 `OVP`，`19–21 V` 持续一分钟记 `HOLD`。
反过来，**插着已充满的手机报 20 V / 0 A 是正常的**，不会误报。

> ⚠️ 这条规则和一个真实问题有关：10 号 Ultra 在极低概率下协议芯片不响应，
> 端口会不协商直接停在 20 V，把耳机/键盘这类 5 V 设备烧掉。
> 官方已在 `2.1.2_0079` 固件修复（2026-11 推送）。本工具只能**记录和提醒**，
> 不会自动断电；看到 `OVP` 记录请拔掉设备并给充电头断电 10 秒。

**两台电脑同时用**（比如笔记本看面板 + 一台常开的机器做记录）：
充电头同一时刻只允许**一台**主机连接，所以两台机各记各的、CSV 里 `host` 列区分来源，
用 `tools/report.py` 合并看即可：

```bat
python tools\report.py --dir logs --hours 24
python tools\report.py --dir logs --hours 168 --csv merged.csv --svg chart.svg
```

输出包含每口最高电压/电流/功率、累计 Wh、有负载时间占比、场景模式分布、异常行与告警事件。

## 资源占用

界面用的是 WebView2（Chromium 内核），挂起来就有六七个进程。程序大部分时间只是待在托盘里，
所以面板一收起，3 秒后会把整棵进程树的工作集交还系统（`EmptyWorkingSet`），
再展开时按需换回内存，只多一点点延迟。

| 状态 | 内存（工作集） |
| --- | --- |
| 面板收起、常驻托盘 | **约 60–70 MB** |
| 面板展开、正在看 | 约 180 MB |

另外给 WebView2 传了 `--disable-breakpad`、`--disable-background-networking` 等参数，
少开崩溃转储/后台更新这些用不上的进程（实现见 `app/memtune.py`）。

## 致谢

- 协议实现参考并派生自 [kairui1108/cuktech-ble-ha](https://github.com/kairui1108/cuktech-ble-ha)（MIT），
  见 `THIRD-PARTY-NOTICES.md`。本项目在其基础上改写了 Windows（bleak）后端，
  并修复了命令通道的并发缺陷、增加了串行锁与穿插帧容错。

## 许可

[MIT](LICENSE)
