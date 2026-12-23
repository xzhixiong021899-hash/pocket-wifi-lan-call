# 随身WiFi局域网电话（pocket-wifi-lan-call）

把随身 WiFi 里的 SIM 卡变成局域网电话：手机连同一个 WiFi，浏览器打开网页就能拨号、接听、发短信、看通话记录，不用装 App。

灵感来自抖音上「随身 WiFi 接打电话」的玩法（中兴 U30 Pro 插 SIM + 局域网通信服务 + 手机 App 拨号）。本项目是开源原型复刻：用网页代替 App，Python 标准库零依赖，适合跑在 OpenWrt / 随身 WiFi 这类小设备上。

## ⚠️ 先说清限制（诚实标注）

- **双向音频桥接未实现**：现在能做的是信令（拨号/接听/挂断）、短信、通话记录。真要听到对方声音，需要把调制解调器的语音通道（USB Audio / PCM 接口）桥接到手机浏览器，计划用 WebSocket 传 PCM 8kHz 或 WebRTC，接口占位在 `/api/audio`（返回 501）。**不要指望现在就能真通话说话。**
- mock 模式是模拟演示，不连真机、不产生话费。
- 真机 AT 模式需要设备把调制解调器串口暴露出来（如 `/dev/ttyUSB2`），且 SIM 卡支持语音通话（很多纯流量卡不支持打电话！先确认你的卡能打电话）。

## 原理

```
手机浏览器 ──局域网HTTP──> 随身WiFi上的本服务 ──AT指令串口──> 调制解调器/SIM ──运营商网络──> 对方电话
                              │
                              └─ 网页拨号界面 + API + 通话记录
```

- 拨号：`ATD号码;`　接听：`ATA`　挂断：`ATH`
- 短信：`AT+CMGF=1` 文本模式，`AT+CMGS` 发送，`AT+CMGL` 读取

## 适用设备

- 中兴 U30 Pro / F50 等随身 WiFi（需能跑 Python3、能访问调制解调器串口）
- OpenWrt 路由器 + USB 4G 模块
- 任何 Linux 小主机 + 4G 模块
- 先在电脑上 mock 演示，再上真机

## 快速开始（mock 演示，电脑上）

```bash
git clone <本仓库>
cd pocket-wifi-lan-call
LAN_CALL_TOKEN=自己设一个口令 python3 server.py
```

手机连同一 WiFi，浏览器打开 `http://电脑局域网IP:8765/?token=你的口令`，
点「模拟来电」→「接听」→「挂断」，或输入号码点「拨号」（2 秒后模拟接通）。

## 真机 AT 模式

```bash
pip install pyserial   # 唯一可选依赖
LAN_CALL_TOKEN=你的口令 LAN_CALL_MODE=at LAN_CALL_PORT=/dev/ttyUSB2 python3 server.py
```

串口号怎么找：`ls /dev/ttyUSB* /dev/ttyACM*`，逐个试，能回 `OK` 的就是 AT 口。
OpenWrt 上装 Python3：`opkg update && opkg install python3`（空间小的设备注意 overlay 容量）。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 网页拨号界面 |
| GET | `/api/status` | 状态/信号/运营商 |
| POST | `/api/dial` | `{"number":"10086"}` 拨号 |
| POST | `/api/answer` | 接听 |
| POST | `/api/hangup` | 挂断 |
| POST | `/api/simulate_incoming` | 模拟来电（仅 mock） |
| GET/POST | `/api/sms` | 读短信 / 发短信 `{"number","text"}` |
| GET | `/api/log` | 通话记录 |
| GET | `/api/audio` | 音频桥接占位（501，未实现） |

鉴权：请求头 `X-Token: 口令` 或网址 `?token=口令`。

## 安全警告

- **必须设置 `LAN_CALL_TOKEN`**，否则局域网内任何人都能用你的 SIM 卡打电话发短信。
- **只在局域网用，绝对不要端口映射/穿透到公网**，否则等于把电话卡送给全世界。
- 通话和短信走运营商网络，产生真实话费，确认套餐资费再用。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

## 路线图

- [ ] 双向音频：调制解调器 PCM/USB Audio → WebSocket → 浏览器 WebAudio
- [ ] 来电推送（WebSocket / 通知）
- [ ] 通话记录持久化（SQLite）
- [ ] HTTPS（局域网自签证书，浏览器麦克风需要安全上下文）

## License

MIT

## F50 实机说明（2026-12-23 实测更新）
中兴 F50 / MU300 无扬声器、无麦克风，双向说话的音频桥尚未实现（等 mu300 音频驱动成熟）。
但 2026-12-23 实机验证：广电卡 IMS 已注册（VoLTE），`mu300-at 'ATD号码;'` 能真拨出、对方手机响铃显示广电号。所以拨号控制、来电提示、短信、通话记录现在就能用。

### F50 启动（mu300 模式）
前提：F50 跑 mu300-linux OpenWrt，已装 python3（`apk add python3`），代码在 /root/pocket-wifi-lan-call。
不要直接抢 /dev/stty_nr* 串口，mu300-at 服务在管，本模式走 mu300-at / mu300-sms 命令。

```bash
cd /root/pocket-wifi-lan-call
LAN_CALL_TOKEN=自己设口令 LAN_CALL_MODE=mu300 python3 server.py
```

手机连 F50 WiFi，浏览器打开 `http://192.168.77.1:8765/?token=你的口令`。
拨号/接听/挂断走 `mu300-at ATD号码; / ATA / ATH`；来电状态轮询 `AT+CLCC` 并读 `/run/mu300-at/urc/*.log` 的 RING/+CLIP，网页每 2 秒刷新状态即来电提示；短信走 `mu300-sms list` 与 `mu300-sms send --stdin 号码`。
注意：真拨号真发短信产生话费；口令必须设；不要把 8765 映射到公网。
