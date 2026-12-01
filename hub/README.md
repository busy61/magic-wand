# 魔杖 hub（笔记本端）

hub 在笔记本上收魔杖经 UDP 发来的 9 轴数据，融合姿态、按按键切段、用规则识别 6 种手势、做指向校验，再把动作交给设备适配器（现在只打日志），同时给魔杖回灯光和振动反馈。设计见 `../docs/specs/2026-11-30-wand-hub-design.md`，协议见 `../docs/specs/2026-11-30-wand-firmware-design.md`。

以下命令都在 `hub/` 目录下运行。

## 建环境

```bash
python3.14 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
```

一定要用 `python3.14`，不要用 `python3`：本机 `python3` 是 3.15，`imufusion` 1.3.3 没有 cp315 的 wheel，pip 会从源码现编；3.14 有现成的 wheel。

## 命令

```bash
.venv/bin/python -m wandhub run                  # 正常施法：识别手势、调适配器、给反馈
.venv/bin/python -m wandhub record flick_up      # 录制：每按一次键存一段到 data/flick_up/
.venv/bin/python -m wandhub calibrate-axes       # 标定杖尖和「上」两个轴
.venv/bin/python -m wandhub calibrate-mag        # 标定磁力计
.venv/bin/python -m wandhub calibrate-targets    # 标定每个设备的方位
```

每个命令都接受 `--config`（默认 `config.toml`）和 `--local`（默认 `local.toml`）；`record` 另有 `--data`（默认 `config.toml` 里 `[record] data_dir` 指的 `data/`）。hub 在 `0.0.0.0:5005` 收包，往魔杖 IP 的 `5006` 发指令。Ctrl-C 退出。

`config.toml` 进 git，放手势表、设备颜色、阈值和反馈参数；`local.toml` 不进 git，放标定结果（以后还有设备地址和账号），里面的表逐项覆盖 `config.toml`。

## 标定（到货后按这个顺序做一次）

每一步按下按键时魔杖亮白灯、短振；这一步成功亮绿灯、振 120 ms；失败亮红灯、振两下，并停在当前这一步，重做即可。终端会打印下一步要做什么。全部做完后结果写进 `local.toml`，程序自己退出。

1. **轴向** `calibrate-axes`：第 1 步杖尖朝正上方竖直拿稳，按住键约 1 秒；第 2 步杖平举、按键那一面朝上，再按住约 1 秒。写入 `[axes]`。没做这一步时默认杖尖是传感器 +x、上是 +z。
2. **磁力计** `calibrate-mag`：按住键，把魔杖往各个方向转大约 20 秒再松开。写入 `[mag]`。
3. **设备方位** `calibrate-targets`：站在 demo 站位，按 `config.toml` 里设备的顺序（灯、窗帘、Clerk）依次对准并按一下键。写入 `[targets]`。`local.toml` 里还没有 `[mag]` 时，这个命令会提示先运行 `calibrate-mag` 并退出。

指向校验只在同时有 `[mag]` 和该设备的 `[targets]` 时才做：按下按键那一刻的航向要落在「标定航向 ± `half_width_deg`」内，否则拒绝执行。磁力计在现场不靠谱时，在 `local.toml` 里写 `[pointing]` 下 `enabled = false` 关掉。

`local.toml` 示例（数值只是示意）：

```toml
[axes]
tip = [0.0, 1.0, 0.0]
up = [0.0, 0.0, 1.0]

[mag]
offset = [12.3, -4.5, 2.1]
scale = [1.02, 0.97, 1.01]

[targets]
light = 90.0
curtain = 180.0
clerk = 270.0
```

## 假魔杖

没有真魔杖时，用 `tools/fake_wand.py` 扮演固件那一端：没连上 hub 时每秒发一条 `HELLO`，收到 hub 的指令后以 100 Hz 发 `D` 行、每秒一条 `S` 行，3 秒收不到指令就回去发 `HELLO`；收到的 `LED`/`VIB` 会打印出来。

```bash
.venv/bin/python -m wandhub run                                   # 终端 1
.venv/bin/python tools/fake_wand.py --hub 127.0.0.1 --auto        # 终端 2：连上后 6 种手势各做一次，做完退出
.venv/bin/python tools/fake_wand.py --hub 127.0.0.1               # 或者手动：输入字母后回车
```

手动模式的字母：`u` 上挑、`d` 下压、`r` 右挥、`l` 左挥、`t` 点两下、`c` 画圈；一行可以输多个字母，按顺序做。其他选项：`--hub`（默认广播 `255.255.255.255`）、`--hub-port 5005`、`--port 5006`（假魔杖自己收指令的端口）、`--heading`（静止时杖尖的航向，度）。同一台机器上跑时用 `--hub 127.0.0.1`。

假魔杖按默认轴向（杖尖 +x、上 +z）合成数据，合成手势只转陀螺仪、不转加速度计和磁力计，所以挥过之后 hub 算出的航向会偏开几十度。`local.toml` 里已经有标定结果时，给 hub 加 `--local none.toml`（一个不存在的文件）只用 `config.toml`，否则轴向不对、指向校验也可能拒绝。

## 录制

```bash
.venv/bin/python -m wandhub record circle
```

每次按键（0.15–3 秒）的原始 `D` 行存成 `data/circle/circle_001.csv`、`circle_002.csv`……，首行是表头 `seq,t_us,ax,ay,az,gx,gy,gz,mx,my,mz,mag_new,btn`，之后每帧一行，只含按住期间的帧。序号接着目录里已有的最大序号往下编，重开程序不会覆盖。存完魔杖熄灯、短振 60 ms，终端打印已录条数；太短或太长的段不存。录的数据进 git，方便大家一起训练模型。

## 看 `cast` 日志调阈值

`run` 每次施法打一行，例如：

```
cast wand=127.0.0.1 heading=0 pitch=-57 yaw=-0 roll=-0 sweep=0 taps=0 -> flick_down light.off ok
```

- `heading`：按下按键那一刻杖尖的航向（度，北为 0、顺时针）。指向校验用它比 `[targets]`。
- `pitch` / `yaw` / `roll`：整段里绕「右」「上」「杖尖」三个轴累积转角的最大偏移（度，带符号）。上挑 `pitch` 为正，左挥 `yaw` 为正。
- `sweep`：俯仰、偏航角速度矢量的相位一共转过多少度，画一圈约 360。
- `taps`：沿杖尖方向的加速度（减去开头的静止值）超过 `tap_peak_g` 的峰有几个。
- 最后三项：识别出的手势（`-` 是不认识）、执行的 `设备.动作`、结果。结果有 `ok`、`unknown`（不认识）、`unmapped`（手势表里没有）、`miss`（指向不对）、`busy`（这个设备上一个动作还没做完）。段太短或太长会打 `cast wand=… duration=…s -> dropped`；适配器出错会另打一行 `-> error`。

对应 `config.toml` 的 `[recognizer.rules]`：

| 现象 | 看哪一项 | 调哪个参数 |
|---|---|---|
| 上挑/下压、左挥/右挥做了没认出来 | `pitch` / `yaw` 的绝对值 | 不够 `angle_min_deg`（30）就调低它；跟别的轴差不到 `dominance`（2 倍）就调低 `dominance` |
| 画圈没认出来 | `sweep` | 调低 `circle_min_sweep_deg`（300）或 `circle_min_rate_dps`（60） |
| 点两下没认出来 | `taps`、`pitch` / `yaw` / `roll` | `taps` 不是 2 就调 `tap_peak_g`（1.5 g）；是 2 却没认出来，要么转角超过 `tap_max_angle_deg`（30），要么两下间隔不在 `tap_gap_min_s`–`tap_gap_max_s`（0.1–0.6 秒）里（日志不打间隔，用 `record` 录下来看） |
| 指向对了还是 `miss` | `heading` 和 `[targets]` 的差 | 调大 `[pointing] half_width_deg`（30），或者重新 `calibrate-targets` |
| 按键时间正常却 `dropped` | `duration` | `[segment] min_s` / `max_s`（0.15 / 3 秒） |

## 到货清单

1. 轴向标定后，上挑/下压/左挥/右挥各做 5 次，看 `cast` 日志：上挑 `pitch` 为正、左挥 `yaw` 为正。反了说明轴向标定那两步做错了，或者陀螺仪和加速度计的轴不一致，先别调阈值。
2. 磁力计标定后，把魔杖放平原地转一圈，按键几次看 `heading`：应当连续变化、转一圈约 360°。跳变或者只变几十度，说明磁力计轴和加速度计轴不一致，或者附近有铁件、马达。
3. 每种手势用 `record` 录 20 次，统计识别率，再调阈值。
