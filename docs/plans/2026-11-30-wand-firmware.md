# 魔杖固件（AtomS3R）实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 写一个 AtomS3R 固件：100 Hz 把原始 9 轴、时间戳、按键经 UDP 发给笔记本 hub，并执行 hub 发来的灯光、振动、屏幕指令；到货前做到编译通过、协议逻辑有单测。

**Architecture:** 协议格式、hub 连接状态机、采样节拍这三块写成不依赖 Arduino 的纯 C++ 库 `wandcore`，在 Mac 上用 PlatformIO `native` 环境跑 Unity 单测；`main.cpp` 只做硬件胶水（Wi-Fi、UDP、M5Unified、灯、振动、屏幕），到货后上机验证。

**Tech Stack:** PlatformIO（platform `espressif32` v8.0.0，Arduino core 3.3.12）、M5Unified 0.3.1、M5GFX 0.3.1、Adafruit NeoPixel、Unity（native 测试）。

**Spec:** `docs/specs/2026-11-30-wand-firmware-design.md`

## Global Constraints

- 库版本钉死：`m5stack/M5Unified@0.3.1`、`m5stack/M5GFX@0.3.1`、`platform = espressif32@8.0.0`；Adafruit NeoPixel 钉在首次安装解析出的版本。
- 端口：魔杖 → hub 发到 `5005`；魔杖监听 `5006`。
- 采样周期 10 000 µs（100 Hz）；落后超过 5 拍就跳过不补发。
- hub 超时 3000 ms；HELLO / 状态包周期 1000 ms；HELLO 发到 `255.255.255.255:5005`。
- `VIB` 上限 2000 ms；`TXT` 最多 20 字节，超出截断。
- 引脚：灯 G2、振动 G1（高电平转）、电池 G8；电池 mV = `analogReadMilliVolts(8) * 2`。
- `secrets.h` 不进 git；代码注释遵循「只写代码表达不了的为什么」。
- 只做本地 git commit，不 push；commit message 不加任何 AI 署名。

## Review Focus

1. **hub 关掉或换了一台**：魔杖 3 秒内回到 SEARCHING，停发 100 Hz 数据，灯和振动关掉；新 hub 发指令后切到新地址。→ Task 3 `test_link_*`，Task 4 Step 3 的回落处理。
2. **Wi-Fi 断了又连上**：不能一口气补发几百帧。→ Task 3 `test_ticker_resyncs_after_long_stall`，Task 4 Step 3 重连后 `ticker.start()`。
3. **乱七八糟的下行包**（空包、超长、`\r\n` 结尾、字段多了少了、数值越界、小写）：一律丢弃，不溢出、不崩。→ Task 2 `test_parse_*`。
4. **供电不够**：灯全白 + 振动 + Wi-Fi 发包可能超过电池底座 5 V / 300 mA 上限，导致掉电重启（推断，未实测）。→ Task 4 用 `LED_MAX_BRIGHTNESS` 限亮度；Task 4 README 里到货测试第 6 条用 `seq` 归零来判断有没有重启。
5. **板子认错**：平台里没有 AtomS3R 的 board 定义，借用 `m5stack-atoms3`；如果 M5Unified 运行时没认出 AtomS3R，轴向重映射和屏幕都会错。→ Task 1 开机串口打印板名，Task 4 README 到货测试第 1 条核对。

---

## 文件结构

```
magic-wand/
├── .gitignore
├── docs/specs/…  docs/plans/…
└── firmware/
    ├── platformio.ini                  # env:atoms3r 编固件，env:native 跑单测
    ├── README.md                       # 烧录方法 + 到货测试清单
    ├── include/config.h                # 引脚、端口、周期
    ├── include/secrets.h.example       # Wi-Fi 与 HUB_HOST 模板；secrets.h 不进 git
    ├── lib/wandcore/src/protocol.h/.cpp  # 上行报文生成、下行指令解析
    ├── lib/wandcore/src/hub_link.h/.cpp  # SEARCHING / STREAMING 状态机
    ├── lib/wandcore/src/ticker.h/.cpp    # 10 ms 节拍，落后太多就重新对齐
    ├── src/main.cpp                    # 硬件胶水
    ├── test/test_protocol/test_main.cpp
    └── test/test_link/test_main.cpp    # hub_link + ticker
```

---

### Task 1：工程骨架与工具链

**Files:**
- Create: `magic-wand/.gitignore`、`firmware/platformio.ini`、`firmware/include/config.h`、`firmware/include/secrets.h.example`、`firmware/src/main.cpp`（临时版）

**Interfaces:**
- Produces：`config.h` 里的常量 `HUB_PORT=5005`、`WAND_PORT=5006`、`SAMPLE_PERIOD_US=10000`、`MAX_LAG_TICKS=5`、`HUB_TIMEOUT_MS=3000`、`BEACON_PERIOD_MS=1000`、`WIFI_CONNECT_TIMEOUT_MS=5000`、`PIN_LED=2`、`PIN_VIB=1`、`PIN_BAT=8`、`LED_COUNT=3`、`LED_MAX_BRIGHTNESS=64`、`FW_VERSION="0.1.0"`；`secrets.h` 里的宏 `WIFI_SSID_1`、`WIFI_PASS_1`、`WIFI_SSID_2`、`WIFI_PASS_2`（第二个可为空串）、`HUB_HOST`（空串表示不用）。

- [ ] **Step 1：装 PlatformIO**

Run: `brew install platformio && pio --version`（brew 不行就 `pipx install platformio`）
Expected：打印出版本号。

- [ ] **Step 2：`git init`，写 `.gitignore`**

忽略 `firmware/.pio/`、`firmware/include/secrets.h`、`.DS_Store`。

- [ ] **Step 3：写 `platformio.ini`**

`[env:atoms3r]`：`platform = espressif32@8.0.0`、`board = m5stack-atoms3`、`framework = arduino`、`monitor_speed = 115200`、`build_flags = -DARDUINO_USB_CDC_ON_BOOT=1`、`lib_deps = m5stack/M5Unified@0.3.1, m5stack/M5GFX@0.3.1, adafruit/Adafruit NeoPixel`。
`[env:native]`：`platform = native`、`test_framework = unity`、`build_flags = -std=gnu++17`，不带任何 lib_deps。

- [ ] **Step 4：写 `config.h`、`secrets.h.example`；把 example 复制成 `secrets.h`（填占位值）**

- [ ] **Step 5：临时 `main.cpp`**：`M5.begin()` 后每秒在串口打印 `board=<M5.getBoard()> imu=<M5.Imu.isEnabled()>`。

- [ ] **Step 6：编译**

Run: `cd firmware && pio run -e atoms3r`
Expected：`SUCCESS`。编不过且原因是 Arduino core / M5Unified 不兼容时，改用 pioarduino 平台并在本文件 Global Constraints 里改掉版本号，不要降 M5Unified。

- [ ] **Step 7：把 Adafruit NeoPixel 钉成 `.pio/libdeps/atoms3r/` 里实际装上的版本号，重编一次**

- [ ] **Step 8：Commit**

```bash
git add .gitignore firmware/platformio.ini firmware/include/config.h firmware/include/secrets.h.example firmware/src/main.cpp docs
git commit -m "chore(firmware): PlatformIO skeleton for AtomS3R"
```

---

### Task 2：协议（上行报文生成、下行指令解析）

**Files:**
- Create: `firmware/lib/wandcore/src/protocol.h`、`firmware/lib/wandcore/src/protocol.cpp`
- Test: `firmware/test/test_protocol/test_main.cpp`

**Interfaces:**
- Produces（命名空间 `wand`）：

```cpp
constexpr size_t kTxtMax = 20;
constexpr uint16_t kVibMaxMs = 2000;

struct Sample {
  uint32_t seq; int64_t t_us;
  float ax, ay, az, gx, gy, gz, mx, my, mz;
  bool mag_new, btn;
};
enum class CmdType { Invalid, Ping, Led, Vib, Txt };
struct Command {
  CmdType type = CmdType::Invalid;
  uint8_t r = 0, g = 0, b = 0;
  uint16_t vib_ms = 0;
  char text[kTxtMax + 1] = {};
};

// 返回写入的字节数（含结尾 '\n'，不含 NUL）；cap 不够时返回 0
size_t formatData(char* buf, size_t cap, const Sample& s);
size_t formatStatus(char* buf, size_t cap, const char* id, const char* fw, int bat_mV, int rssi_dBm, const char* ip);
size_t formatHello(char* buf, size_t cap, const char* id, const char* fw, const char* ip);
// data 不要求以 NUL 结尾；去掉结尾的 "\r\n" / "\n" 后再解析
Command parseCommand(const char* data, size_t len);
```

- [ ] **Step 1：写失败的测试**

```cpp
void test_format_data() {
  wand::Sample s{42, 1234567890123LL, 0.0123f, -0.5f, 1.0f, 1.25f, -250.0f, 0.0f, 12.3f, -5.0f, 40.0f, true, false};
  char buf[160];
  size_t n = wand::formatData(buf, sizeof buf, s);
  TEST_ASSERT_EQUAL_STRING("D,42,1234567890123,0.0123,-0.5000,1.0000,1.250,-250.000,0.000,12.3,-5.0,40.0,1,0\n", buf);
  TEST_ASSERT_EQUAL(strlen(buf), n);
}
void test_format_status() {   // "S,wand-a1b2c3,0.1.0,3987,-61,192.168.1.23\n"
void test_format_hello() {    // "HELLO,wand-a1b2c3,0.1.0,192.168.1.23\n"
void test_format_too_small_returns_zero() {  // cap=10 → 0，buf[10] 之后的哨兵字节不被改
void test_parse_ping() {      // "PING"、"PING\n"、"PING\r\n" → Ping；parseCommand("PINGXYZ", 4) → Ping
void test_parse_led() {       // "LED,255,0,128" → Led r=255 g=0 b=128
void test_parse_led_invalid() {  // "LED,256,0,0" "LED,1,2" "LED,1,2,3,4" "LED,a,0,0" "LED,-1,0,0" "LED,,0,0" → Invalid
void test_parse_vib() {       // "VIB,150"→150；"VIB,0"→0；"VIB,5000"→2000
void test_parse_vib_invalid() {  // "VIB,-5" "VIB," "VIB,12x" → Invalid
void test_parse_txt() {       // "TXT,Lights on"→"Lights on"；"TXT,a,b"→"a,b"；"TXT,"→""；"TXT,"+30 个 'x' → 20 个 'x'
void test_parse_garbage() {   // ""、"HELLO"、"ping"、200 字节的 "LED,1,1,1…" → Invalid
```

每个注释行写成完整的 Unity 断言（`TEST_ASSERT_EQUAL_STRING` / `TEST_ASSERT_EQUAL` / `TEST_ASSERT_TRUE(c.type == wand::CmdType::Led)`）。

- [ ] **Step 2：确认失败**

Run: `cd firmware && pio test -e native -f test_protocol`
Expected：编译失败，`protocol.h` 找不到。

- [ ] **Step 3：实现 `protocol.cpp`**

生成用 `snprintf`：加速度 `%.4f`，角速度 `%.3f`，磁力计 `%.1f`，`t_us` 用 `%lld` 并强转 `long long`；`snprintf` 返回值 ≥ cap 时返回 0。解析先按 `len` 复制到栈上 64 字节缓冲区（超过 63 字节直接 Invalid），数字字段用 `strtol` 并检查 `endptr` 指到字段末尾、不能为空串。

- [ ] **Step 4：确认通过**

Run: `pio test -e native -f test_protocol`
Expected：全部 `PASSED`。

- [ ] **Step 5：Commit**

```bash
git add firmware/lib/wandcore firmware/test/test_protocol
git commit -m "feat(firmware): wand UDP protocol formatter and command parser"
```

---

### Task 3：hub 连接状态机与采样节拍

**Files:**
- Create: `firmware/lib/wandcore/src/hub_link.h/.cpp`、`firmware/lib/wandcore/src/ticker.h/.cpp`
- Test: `firmware/test/test_link/test_main.cpp`

**Interfaces:**
- Produces（命名空间 `wand`）：

```cpp
class HubLink {
 public:
  explicit HubLink(uint32_t timeout_ms);
  void onCommand(uint32_t now_ms, uint32_t hub_ip);  // 收到任何合法指令时调用
  void tick(uint32_t now_ms);                         // 超时就回到 SEARCHING
  bool streaming() const;
  uint32_t hubIp() const;                             // SEARCHING 时为 0
};

class Ticker {
 public:
  Ticker(int64_t period_us, int max_lag_ticks);
  void start(int64_t now_us);   // 下一拍 = now + period
  bool due(int64_t now_us);     // 每拍返回一次 true
};
```

- [ ] **Step 1：写失败的测试**

```cpp
void test_link_starts_searching()        // streaming()==false，hubIp()==0
void test_link_streams_after_command()   // onCommand(1000, A) → streaming，hubIp()==A
void test_link_times_out()               // onCommand(1000,A)；tick(3999) 仍 streaming；tick(4000) → searching，hubIp()==0
void test_link_switches_hub()            // streaming 中 onCommand(2000, B) → hubIp()==B
void test_link_survives_millis_wrap()    // onCommand(0xFFFFFF00u, A)；tick(0x100u) 仍 streaming
void test_ticker_fires_once_per_period() // start(0)：due(9999)=false，due(10000)=true，due(10000)=false，due(20000)=true
void test_ticker_catches_up_small_lag()  // start(0)：在 now=35000 连调 due，恰好 3 次 true 后返回 false
void test_ticker_resyncs_after_long_stall() // start(0)：due(100000)=true；再 due(100000)=false；due(110000)=true
```

- [ ] **Step 2：确认失败**

Run: `pio test -e native -f test_link`
Expected：编译失败，头文件找不到。

- [ ] **Step 3：实现**

`HubLink`：超时判定用无符号减法 `now_ms - last_ms >= timeout_ms`，让 `millis()` 回绕时也成立。`Ticker::due` 的对齐规则测试没法唯一确定，按下面写：

```cpp
bool Ticker::due(int64_t now) {
  if (now < next_) return false;
  if (now - next_ > max_lag_ * period_) next_ = now + period_;
  else next_ += period_;
  return true;
}
```

- [ ] **Step 4：确认通过**

Run: `pio test -e native`
Expected：`test_protocol` 和 `test_link` 全部 `PASSED`。

- [ ] **Step 5：Commit**

```bash
git add firmware/lib/wandcore firmware/test/test_link
git commit -m "feat(firmware): hub link state machine and sample ticker"
```

---

### Task 4：硬件胶水 `main.cpp` 与到货测试清单

**Files:**
- Modify: `firmware/src/main.cpp`（整份替换 Task 1 的临时版）
- Create: `firmware/README.md`

**Interfaces:**
- Consumes：Task 2 的 `formatData/formatStatus/formatHello/parseCommand`；Task 3 的 `HubLink(HUB_TIMEOUT_MS)`、`Ticker(SAMPLE_PERIOD_US, MAX_LAG_TICKS)`；Task 1 的 `config.h` / `secrets.h`。
- M5Unified 0.3.1 用法（已在源码里核实）：`m5::imu_data_t d; M5.Imu.getImuData(&d); d.accel.x / d.gyro.x / d.mag.x`；`auto mask = M5.Imu.update(); bool mag_new = mask & m5::IMU_Class::sensor_mask_mag;`；`M5.Imu.isEnabled()`。

- [ ] **Step 1：`setup()`**

`M5.begin(M5.config())`；串口打印板名和 IMU 状态，IMU 没起来就在屏幕上显示 `IMU FAIL` 但照常往下跑；`PIN_VIB` 输出低电平；NeoPixel `(LED_COUNT, PIN_LED, NEO_GRB + NEO_KHZ800)`，`setBrightness(LED_MAX_BRIGHTNESS)` 后全灭；`id = "wand-" + MAC 后 3 字节小写 hex`；`WiFi.mode(WIFI_STA)`、`WiFi.setSleep(false)`；`WiFiMulti` 加入 SSID_1，SSID_2 非空才加；`udp.begin(WAND_PORT)`；`HUB_HOST` 非空时用 `IPAddress::fromString` 解析。

- [ ] **Step 2：`loop()` 主体**，按顺序：
  1. Wi-Fi 没连上：关振动，屏幕显示 `Wi-Fi: connecting`，调 `wifiMulti.run(WIFI_CONNECT_TIMEOUT_MS)`；连上后 `ticker.start(esp_timer_get_time())`，然后 `return`。
  2. 收指令：`while (udp.parsePacket())` 读最多 64 字节 → `parseCommand` → 不合法就丢；合法就 `link.onCommand(millis(), udp.remoteIP())`，再执行：`Led` → `fill` + `show`；`Vib` → `ms>0` 时拉高并记下截止时间，`0` 时拉低；`Txt` → 存起来给屏幕。
  3. `link.tick(millis())`。
  4. `ticker.due(esp_timer_get_time())` 为真时：`M5.update()`；如果在 STREAMING，就采一帧，`seq` 加 1，`formatData` 后发到 `hubIp():HUB_PORT`。
  5. 每 `BEACON_PERIOD_MS`：STREAMING 时发 `S` 包给 hub；SEARCHING 时广播 `HELLO`，`HUB_HOST` 有值就再单播一份。
  6. 振动到了截止时间就拉低（用 `(int32_t)(millis() - vib_until) >= 0` 判断）。
  7. 屏幕：Wi-Fi SSID、IP、`SEARCHING` 或 hub IP、电池电压、TXT；内容有变化且距上次重画 ≥ 500 ms 才重画。

- [ ] **Step 3：STREAMING → SEARCHING 的处理**

检测到 `link.streaming()` 从真变假时：灯全灭、振动拉低、TXT 清空。Wi-Fi 重连成功后 `ticker.start()` 重新对齐（Review Focus 第 2 条）。

- [ ] **Step 4：编译并跑全部单测**

Run: `cd firmware && pio run -e atoms3r && pio test -e native`
Expected：编译 `SUCCESS`；单测全部 `PASSED`。

- [ ] **Step 5：写 `firmware/README.md`**：怎么填 `secrets.h`、怎么烧录（`pio run -e atoms3r -t upload && pio device monitor`），以及到货测试清单：
  1. 串口显示 `board=` 为 AtomS3R，`imu=1`
  2. `nc -ul 5005` 每秒看到一条 `HELLO`
  3. `while true; do echo PING; sleep 1; done | nc -u <魔杖IP> 5006` 后开始收到 `D` 行；停掉后 3 秒内回到 `HELLO`
  4. `echo LED,255,0,0 | nc -u -w0 <IP> 5006`、`echo VIB,300 | …`、`echo TXT,hello | …` 各自生效
  5. 用 `t_us` 的差值算实际采样间隔，用 `seq` 的缺口算丢包率
  6. 只用电池供电，同时发 `LED,255,255,255` 和 `VIB,2000`：`seq` 没有归零（没重启）
  7. 万用表量电池电压，核对 `S` 包里的 `bat_mV`（×2 分压比）

- [ ] **Step 6：Commit**

```bash
git add firmware/src/main.cpp firmware/README.md
git commit -m "feat(firmware): wire sensors, UDP, LED, vibration and screen"
```
