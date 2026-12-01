# 魔杖固件（AtomS3R-Ext）

魔杖以 100 Hz 把原始 9 轴数据、设备时间戳和按键经 UDP 发给笔记本上的 wand-hub，并执行 hub 发来的灯光、振动指令；没连上 hub 时，Unit RGB 当状态灯用（没 Wi-Fi 暗橙常亮，找 hub 时暗蓝每秒闪一下）。协议见 `../docs/specs/2026-11-30-wand-firmware-design.md`。

## 准备

1. 装 PlatformIO：`brew install platformio`
2. `cp include/secrets.h.example include/secrets.h`，填入办公网的 SSID 和密码（只支持 2.4 GHz WPA2 密码登录）。手机热点可以填在第二组。广播找不到 hub 时，再在 `HUB_HOST` 里填笔记本的 IP。

## 编译、测试、烧录

```bash
pio test -e native                              # 协议与连接逻辑的单元测试，不需要开发板
pio run -e atoms3r                              # 编译固件
pio run -e atoms3r -t upload && pio device monitor   # USB-C 数据线连上 AtomS3R-Ext 后烧录并看串口
```

## 到货测试清单

以下 `<IP>` 都是魔杖的 IP（串口打印 `wand-xxxxxx ip=…`）。

1. 串口打印的 `board=` 等于括号里的 `AtomS3RExt=` 数值，`imu=1`。不一致说明板子认错了，轴向会出错。开机连 Wi-Fi 时灯常亮暗橙，连上后改为每秒闪一下暗蓝。
2. 笔记本上运行 `nc -ul 5005`，每秒收到一条 `HELLO,wand-…`。收不到说明办公网挡了广播，就在 `HUB_HOST` 填笔记本 IP 后重烧。
3. 运行 `while true; do echo PING; sleep 1; done | nc -u <IP> 5006` 后，`nc -ul 5005` 开始刷 `D,…` 行，串口打印 `hub=<笔记本 IP>`，灯不再闪。按住按键时 `D` 行最后一列变成 1，松开变回 0。停掉 PING 后，3 秒内回到每秒一条 `HELLO`，灯恢复每秒闪一下暗蓝。
4. 下面每条指令各自生效：`echo LED,255,0,0 | nc -u -w0 <IP> 5006`（灯变红）、`echo VIB,300 | nc -u -w0 <IP> 5006`（振动 0.3 秒）。这两条要在第 3 步的 PING 还在跑的时候发，否则 3 秒后会被清掉。
5. 录一段 `D` 行：用相邻两行 `t_us` 的差值算实际采样间隔（应接近 10000 µs），用 `seq` 的缺口算丢包率。
6. 拔掉 USB、只用电池底座供电，同时发 `LED,255,255,255` 和 `VIB,2000`：`seq` 没有归零，说明没有掉电重启。如果重启了，就调低 `config.h` 里的 `LED_MAX_BRIGHTNESS`。
7. 用万用表量电池电压，跟 `S` 行里的 `bat_mV` 对比，核对 ×2 的分压比。
8. 先发一个超长垃圾包 `head -c 100 /dev/zero | tr '\0' 'x' | nc -u -w0 <IP> 5006`，再跑第 3 步的 PING：3 秒内应开始收到 `D` 行（验证超长包不会卡死接收）。
9. 推数据时关掉路由器或热点至少 10 秒再恢复：恢复后 `D` 行相邻 `t_us` 的差不应出现一串小于 1000 µs 的突发（验证断网后不补发积压帧）。
10. 用第二台电脑对魔杖发 PING：`D` 行改发到第二台电脑，第一台不再收到。
