# 手势魔杖固件设计（AtomS3R-Ext）

日期：2026-11-30 · 状态：Busy 11-30 批准（「那么我们现在开始做固件部分」）；12-01 主控换成 AtomS3R-Ext：按键改为固件直接读 G41、去掉屏幕、加状态灯（Busy 12-01「改，加状态灯」）

## 为什么做、做成什么样算成

Formlabs China Hackathon 2026（12-04~06 深圳）的 demo：拿魔杖指向一个设备、做一个手势，就能控制办公室的灯、窗帘和 Clerk。固件只当「传感器 + 反馈执行器」：采数据发给笔记本上的 wand-hub（Python），再执行 hub 发回来的灯光、振动指令。指向判断、手势识别、动作分发都在 hub 里做。

到货前的完成标准：固件能编译通过，协议定稿，hub（第 7 项）可以照着协议并行开发。到货后的完成标准：烧一次，整个黑客松期间不用再烧，所有调参都在 hub 里做。

## 目标 / 非目标 / 反目标

目标：
- 以 100 Hz 上报原始 9 轴数据、设备时间戳和按键状态；以 1 Hz 上报电量、信号强度和状态。
- 执行 hub 的指令：3 颗 RGB 灯的颜色、振动时长。
- 没连上 hub 时，用 RGB 灯显示魔杖自己的状态（Ext 没有屏幕）。
- 不配置 hub 的 IP 也能用（广播找 hub）。

非目标：
- 魔杖上的姿态融合、手势识别、磁力计校准——全部放在 hub 里，用 `imufusion`（Fusion 官方 Python 版）。
- OTA 升级、配网界面（Wi-Fi 账号密码写在 `secrets.h` 里）。
- 指令鉴权（办公室局域网 demo，任何人都能往魔杖发指令）。

反目标（就算能跑也算失败）：
- 在办公网上以 100 Hz 发广播包刷屏。
- 断网或 hub 没开时魔杖卡死，必须重启才能恢复。

## 约束

- 硬件：AtomS3R-Ext（11-30 由 AtomS3R 换过来；ESP32-S3，只支持 2.4 GHz Wi-Fi；没有屏幕；用户按键接 G41、低电平有效（M5 官方 AtomS3R-Ext PinMap 的 `USER_BUT`）；HY2.0 口 G1/G2、底部 G5–G8/G38/G39 与 AtomS3R 相同（M5 官方页））+ Atomic Battery Base（200 mAh，电池电压接 G8）+ Unit RGB（3 颗 SK6812，信号接 G2）+ Seeed Grove 振动马达（SIG 接 G1，高电平转）。接线来自 memory `hackathon-magic-wand.md`（11-29）。
- 板型识别：Ext 没有屏幕，M5GFX 只把它报成候选板型（`board_detect/m5/esp32s3.inl:1086`），M5Unified 在没识别到板子时采用这个候选（`M5Unified.hpp:404`），所以 `M5.getBoard()` 是 `board_M5AtomS3RExt`。M5Unified 0.3.1 没给 Ext 接按键（`M5Unified.inl:1917-1922,3082-3089` 只列了 AtomS3/S3R 等），固件自己读 G41，再用 `M5.BtnA.setRawState()` 喂回去，沿用库里 10 ms 的消抖。
- 传感器：M5Unified 0.3.1 为 AtomS3R 和 AtomS3R-Ext 做了同样的轴向重映射（`src/utility/IMU_Class.inl:110-114`）。BMM150 挂在 BMI270 的 AUX 口上，ODR 30 Hz（`src/utility/imu/BMI270_Class.inl:85`），所以 100 Hz 的数据里磁力计每 3~4 帧才更新一次。磁力计读数是原始值乘一个常数，没有用 BMM150 的出厂 trim 做补偿（`BMI270_Class.inl:151-163`），所以 hub 必须自己校准。
- 库版本钉死：M5Unified 0.3.1、M5GFX 0.3.1（两者都是 2026-11-29 发布的）。
- 办公网：2.4 GHz，能 ping 通（用户 11-30 说的）。按 WPA2 密码登录来写；如果办公网要网页登录或工号登录，就改用手机热点。

## 方案

- **A. 姿态融合放在笔记本（已选，Busy 11-30 选定）**：魔杖只发原始数据。磁力计校准、融合参数、指向判断都在 Python 里调，改了不用重烧。代价是 Wi-Fi 丢包时姿态会断一下（推断，到货后实测）。
- B. 姿态融合放在魔杖上：丢包不影响姿态，但磁力计校准要在魔杖上做，每次调参都要插 USB 重烧。黑客松只有 3 天、一根数据线，不选。
- C. 手势识别也放在魔杖上（TFLite）：没有训练数据，改一次就要重烧。不选。

## 设计

### 代码结构

- `firmware/platformio.ini`：两个环境。`atoms3r` 编译固件；`native` 在 Mac 上跑协议的单元测试。
- `firmware/lib/wandcore/`：纯 C++，不依赖 Arduino。负责生成上行报文、解析下行指令、hub 连接状态、采样节拍、状态灯逻辑，`native` 环境里有单元测试覆盖。
- `firmware/src/main.cpp`：Wi-Fi、UDP、传感器、按键、灯、振动。
- `firmware/include/config.h`：引脚、端口、采样率。
- `firmware/include/secrets.h`：Wi-Fi 账号密码，不进 git；仓库里放一份 `secrets.h.example`。

### 连网与找 hub

1. 开机后用 `WiFiMulti` 连网，最多配两个网络：办公网和手机热点。
2. **SEARCHING 状态**：每 1 秒向 `255.255.255.255:5005` 广播一条 `HELLO`。如果 `secrets.h` 里配了 `HUB_HOST`（只支持 IP，不解析 `.local`；写计划时收窄，广播找不到 hub 时才需要填），同时也单播给它。这个状态下不发 IMU 数据。
3. 收到任何一条合法的下行指令，就把发送方的 IP 记为 hub 地址，进入 **STREAMING 状态**，开始以 100 Hz 单播数据到 `<hub IP>:5005`。
4. STREAMING 状态下，连续 3 秒没收到 hub 的任何包，就回到 SEARCHING。所以 hub 每秒至少要发一次 `PING`。
5. Wi-Fi 断了就重连：先关振动、状态灯常亮暗橙，再阻塞重连（每轮最多 5 秒）。断网时本来就没有数据可发，阻塞不影响什么；连上后重新对齐采样节拍。

### 上行报文（魔杖 → hub，UDP 端口 5005）

每个包是一行 ASCII 文本，字段用逗号分隔，以 `\n` 结尾。

| 类型 | 格式 | 频率 |
|---|---|---|
| 数据 | `D,<seq>,<t_us>,<ax>,<ay>,<az>,<gx>,<gy>,<gz>,<mx>,<my>,<mz>,<mag_new>,<btn>` | STREAMING 时 100 Hz |
| 状态 | `S,<id>,<fw>,<bat_mV>,<rssi_dBm>,<ip>` | STREAMING 时 1 Hz |
| 找 hub | `HELLO,<id>,<fw>,<ip>` | SEARCHING 时 1 Hz |

- `seq`：uint32，每发一个 D 包加 1，hub 用它统计丢包。
- `t_us`：`esp_timer_get_time()`，开机以来的微秒数（int64，不会回绕）。hub 用它算融合的 dt，不用收包时间。
- `ax..az` 单位 g，保留 4 位小数；`gx..gz` 单位 °/s，保留 3 位小数（都是 M5Unified 的输出单位）。
- `mx..mz`：M5Unified `getImuData()` 的原值，保留 1 位小数，单位不重要，因为 hub 会做校准和归一化。`mag_new`：这一帧 `M5.Imu.update()` 返回的掩码里有没有磁力计（0/1），hub 只在为 1 时把磁力计数据喂给融合。
- `btn`：BtnA 当前是否按下（0/1）。按键事件由 hub 从相邻帧的变化里推出来；丢一两个包不会丢掉一次按键，除非按下的时间短于丢包的间隔。
- `id`：`wand-` + MAC 地址后 3 个字节（hex），为以后加购的几根魔杖预留。

参考仓库 imu-gesture-lamp 用的是 7 列的 `micros,ax,ay,az,gx,gy,gz`。我们 D 行的第 3~9 列是同样的 6 个量，hub 取这几列就能沿用它的特征提取。不过它的模型 `model.joblib` 不能直接用，要用我们的魔杖重新录数据。

### 下行指令（hub → 魔杖，UDP 端口 5006）

| 指令 | 作用 |
|---|---|
| `PING` | 保活；在 SEARCHING 状态下收到它也算找到了 hub |
| `LED,<r>,<g>,<b>` | 3 颗灯设成同一种颜色，每个分量 0–255，`LED,0,0,0` 是关灯 |
| `VIB,<ms>` | 振动 `ms` 毫秒，`0` 是立即停；上限 2000，超过就截断 |
| `TXT,<text>` | Ext 没有屏幕：固件照常解析（算作 hub 的包，维持连接），但不显示。hub 不发 |

格式不对的指令直接丢掉。一个包（含结尾换行）最长 63 字节：超长的 `TXT` 只保留前 20 个字符，其他超长指令整包丢弃。连上 hub 后的灯效（呼吸、闪烁）由 hub 连续发 `LED` 来实现，固件不内置效果。

### 主循环与时序

- 以 10 ms 为一拍，用 `counter += 10000` 的写法对齐（和参考仓库一样）。每拍执行：`M5.update()` → 读 G41 喂给 `M5.BtnA` → `M5.Imu.update()` → `getImuData()` → 发一个 D 包。
- 两拍之间：收 UDP 指令、处理振动到时、每秒发一次状态包、更新状态灯。
- 如果落后超过 5 拍（比如重连 Wi-Fi 时），就直接跳到当前时间，不补发积压的帧。
- 关掉 Wi-Fi 省电模式（`WiFi.setSleep(false)`），降低延迟。这样更费电，续航多久到货后实测。

### 状态灯

Ext 没有屏幕，魔杖自己的状态用 Unit RGB 表示：

- 没连上 Wi-Fi：常亮暗橙。重连 Wi-Fi 是阻塞的，所以这时只能常亮，不能闪。
- 连上 Wi-Fi、还没找到 hub：每秒闪一下暗蓝（亮 100 ms）。
- hub 的第一条指令到达时先熄灭，之后灯完全由 hub 控制。
- 和 hub 断开后熄灭，回到每秒闪一下暗蓝。

IP、hub 地址、IMU 是否正常只打在串口上。

### 电量

电池电压 = `analogReadMilliVolts(8) * 2`。这个 ×2 的分压比来自 memory（11-26），到货后要用万用表核对一次。

## 测试

- 到货前：`pio test -e native` 跑协议单测（生成 D/S/HELLO 报文、解析 4 种指令和非法输入）；`pio run -e atoms3r` 编译通过。
- 到货后：串口看到 IP；`nc -ul 5005` 能看到 HELLO 包；用 `echo PING | nc -u <魔杖 IP> 5006` 触发 STREAMING，看到 D 包；发 `LED` / `VIB` 指令看效果；用 `t_us` 的差值算实际采样间隔，用 `seq` 的缺口算丢包率；测电池续航。

## 留给实现时再定的

- PlatformIO 平台选官方 `espressif32` 还是 pioarduino：以能编过 M5Unified 0.3.1 为准，选定后钉版本。
- AtomS3R 的板卡配置（PSRAM、USB CDC），按 M5 官方文档来。
- 驱动 SK6812 用哪个库（Adafruit NeoPixel 或 FastLED）。

## 我替你定的（请过目）

- 数据格式用文本 CSV，不用二进制，方便用 `nc` 直接看；D 包约 90 字节，100 Hz 时约 9 KB/s。
- 端口：上行 5005（和参考仓库一样），下行 5006。
- 用广播 `HELLO` 找 hub，不用手填 IP；广播只在 SEARCHING 时以 1 Hz 发。
- 最多配两个 Wi-Fi：办公网和手机热点。
- 连上 hub 后灯只由 hub 控制；没连上时固件用它当状态灯（12-01 Busy 同意加状态灯）。状态灯的颜色和闪法（没 Wi-Fi 暗橙常亮、找 hub 暗蓝每秒闪 100 ms）是我定的。
- 代码放在 `/Users/busylao/personal/magic-wand/`（`firmware/`、`hub/`、`docs/`），第 7 项的 hub 也放这里。
