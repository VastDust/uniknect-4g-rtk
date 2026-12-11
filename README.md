# 基于 4G/NTRIP 的车载 RTK 高精度定位系统

用 **Quectel UniKnect Gen1 Pro（NUCLEO-F413ZH + QADP-EC200U）** 提供 4G 链路，
配合 **LC29HDA** 接收机与 **NTRIP CORS** 差分服务，实现厘米级 RTK 定位，并支持断线自动重连。

```
LC29HDA ──串口(115200)──> 工控机 ──NTRIP/TCP──> CORS Caster
    ^                        │                        │
    └────── RTCM 差分数据 <───┴────── 4G (EC200U) <───┘
```

## 版本

- v1.1.0（2026-12-11）：补充测试方法与证据采集手段（证据脚本、录屏方案、断网模拟、统计脚本），演示视频合成现场实拍与终端录屏
- v1.0.0（2026-12-11）：全部验收项通过。`fix=4` 连续 30 分钟零掉线（173 次采样 170 次固定），静态精度 σ 4.5 mm / 3.7 mm、最大偏差 2.7 cm；断网 30 秒后 33 秒自动重连且固定解未丢失
- v0.9.5（2026-12-10）：差分注入闭环打通，`fix=4` 连续 225 秒，卫星 28~29，龄期 1.0 s，RTCM 274215 字节
- v0.9.0（2026-12-07）：4G 链路、NTRIP 拉流、GGA 上报、断线重连已验证

固定解原始记录见 [`evidence/20261210_RTK固定解达成.md`](evidence/20261210_RTK固定解达成.md)，30 分钟长测与断网恢复见 [`evidence/20261211_30分钟长测与断网恢复.md`](evidence/20261211_30分钟长测与断网恢复.md)，全部数据的采集方法见 [`docs/测试方法与证据采集.md`](docs/测试方法与证据采集.md)。

## 演示视频

3 分 37 秒，包含硬件实拍、现场一镜到底（天线布设 → 终端 `ICY 200 OK` / `fix=4`）、终端录屏、断网重连与实测数据汇总。

结构与素材说明见 [`docs/测试方法与证据采集.md`](docs/测试方法与证据采集.md) 第 6 节。

## 硬件

| 部件 | 说明 |
|---|---|
| UniKnect Gen1 Pro | NUCLEO-F413ZH + QADP-EC200U 扩展板 |
| EC200U | 4G Cat.1 模组，ECM 模式提供 USB 网卡 |
| LC29HDA | 双频 RTK 接收机，UART 115200 8N1，3.3V TTL |
| GNSS 天线 | 接 LC29HDA，室外开阔处使用 |
| 4G 天线 | 接 QADP 的 J101 |
| 电源 | J201 接 5V/2A，S201 拨到 DC/USB 侧 |
| USB 转串口 | LC29HDA 板载 CH340，`/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`；旧转接板单向，已更换新板恢复双工，外置 3.3V USB-TTL 为备用方案 |

### 接线

**EC200U（4G）**

```
J101        ← 4G 天线（先接天线再上电）
S501        → eSIM 或 Nano SIM
J201        ← 5V/2A
S201        → DC/USB 侧
J403/J401   → 工控机 USB（Type-C 数据线）
```

**LC29HDA（USB 直连）**

```
LC29HDA USB(CH340) → 工控机 /dev/serial/by-id/usb-1a86_USB_Serial-if00-port0
115200 8N1，NMEA 上行、RTCM 下行
```

> 2026-12-07 曾遇到旧转接板 USB→模组方向不通（`$PQTMVERNO` 零应答）；更换新转接板后同一指令立即返回版本号，双工恢复。若再遇到单向板，可改用外置 3.3V USB-TTL 直连模组 UART（TX/RX/GND，VCC 不接）。切勿把 5V 接到 3.3V 信号线。

## 依赖

- Linux 工控机（实测 Ubuntu 24.04.5 LTS，内核 7.0.0-44-generic；20.04+ 理论兼容）
- Python 3（实测 Python 3.12）
- `pyserial`（见 requirements.txt）
- EC200U 的 ECM 驱动（内核自带 `cdc_ether`）

```bash
python3 -m pip install -r requirements.txt
```

## 配置

复制示例并填入自己的账号：

```bash
cp config.example.json config.json
```

| 字段 | 含义 |
|---|---|
| `host` / `port` | CORS 服务地址与端口（8001 ITRF2008 / 8002 WGS84 / 8003 CGCS2000）|
| `mount` | 挂载点，需与套餐匹配 |
| `user` / `pass` | NTRIP 账号 |
| `serial` | LC29HDA 串口设备，如 `/dev/ttyUSB0` |
| `baud` | 115200 |
| `gga_interval` | GGA 上报周期（秒），VRS 必须上报 |
| `tls` | 是否走 SSL（明文 2101/8002 时为 false）|

## 运行

### 1. 启动 4G 数据链路

```bash
# 1) 确认模组被识别
ls /dev/ttyUSB*
ip -br link

# 2) 给 AT 串口权限（换用户/重插后需重复）
sudo chmod a+rw /dev/ttyUSB*

# 3) 配置 APN 并拨号
python3 tools/ec200u_setup.py --port /dev/ttyUSB1 setup --apn CMNET

# 4) 启用 ECM 网卡并获取地址
sudo ip link set <ECM网卡> up
sudo dhclient <ECM网卡>

# 5) 只让 CORS 走 4G，避免影响本机其他网络
CORS_IP=103.143.19.54
sudo ip route replace $CORS_IP/32 via <网关> dev <ECM网卡>

# 6) 验证路由与连通
ip route get $CORS_IP
curl --interface <ECM网卡> -s https://ifconfig.me
```

### 2. 启动 NTRIP 客户端

```bash
python3 src/ntrip_client.py          # 持续运行，Ctrl-C 停止
python3 src/ntrip_client.py 600      # 运行 600 秒
```

日志：`logs/ntrip_client.log`
证据 CSV：`logs/rtk_evidence.csv`（时间、fix、卫星数、HDOP、RTCM 字节）

### 3. 查看可用挂载点

```bash
python3 tools/list_mounts.py
```

## 测试步骤

| ID | 操作 | 通过标准 |
|---|---|---|
| AC-02 | `AT+CPIN?` | `READY` |
| AC-03 | `AT+CSQ` / `AT+CGREG?` / `AT+CGPADDR` | CSQ≥15，CGREG 1/5，有 IP |
| AC-04 | `curl --interface <4G网卡> https://ifconfig.me` | 60 秒内返回运营商 IP |
| AC-05 | 启动客户端 | 日志出现 `caster: ICY 200 OK` |
| AC-06 | 持续 30 分钟 | RTCM 字节持续增长，中断≤5 秒 |
| AC-07 | 室外读 NMEA | `fix=1`，卫星≥8，HDOP<2 |
| AC-08 | 差分注入后静置 | `fix=4`，卫星≥20，龄期<2 秒 |
| AC-09 | 断电重启 5 次 | 每次自动连上 |
| AC-10 | 断 4G 30 秒 | 60 秒内重连，120 秒内恢复 fix=4 |

### 测试手段原理

| 手段 | 原理 |
|---|---|
| `AT+CPIN?` / `AT+CSQ` / `AT+CGREG?` / `AT+CGPADDR` | 直接查询模组内部状态：SIM 是否就绪、信号强度、网络注册状态、PDP 地址，不经过任何中间层，结果不可伪造 |
| `curl --interface <4G网卡>` | 把请求源绑定到 4G 网卡发出，`ifconfig.me` 回显运营商出口 IP，证明流量真实经过 4G 而非本机 WiFi |
| NTRIP 握手 | 发送 `GET /<mount> HTTP/1.0` 与 `Ntrip-Version: Ntrip/2.0`，服务端返回 `ICY 200 OK` 表示鉴权通过并开始推送 RTCM 流 |
| RTCM 字节计数 | RTCM3 为持续二进制流，字节数单调增长且速率稳定（约 1 KB/s），可证明差分链路全程未断 |
| GGA 字段判读 | NMEA GGA 第 6 位为定位质量（4=RTK 固定、5=浮动、1=单点），第 7 位卫星数，第 8 位 HDOP，第 13 位差分龄期 |
| iptables REJECT | 在 TCP 层拒绝对 CORS 地址的出站连接，效果等价于运营商链路中断时连接被重置，用于复现断网而不影响本机其他网络 |

## 目录结构

```
uniknect-rtk/
├── README.md
├── requirements.txt
├── config.example.json
├── src/
│   └── ntrip_client.py      # NTRIP 客户端：拉 RTCM、转发串口、上报 GGA、断线重连
├── tools/
│   ├── list_mounts.py       # 列出账号可用挂载点
│   └── ec200u_setup.py      # EC200U AT 配置与拨号
├── firmware/
│   ├── rtk_main.py          # 备选路线：MicroPython 板端实现
│   └── gnss_nmea.py         # 备选路线：UART7 读 NMEA
├── docs/
│   ├── 项目文档.md
│   └── 接线与运行说明.md
├── evidence/
│   └── 实测记录.md
└── logs/                    # 运行日志与证据 CSV（不入库）
```

## 已知问题

1. **部分 LC29HDA 旧转接板的 USB 转 UART 为单向**：模组 → USB 可读 NMEA，但 USB → 模组 不通。2026-12-10 更换新转接板后已恢复双工（`$PQTMVERNO` 正常返回版本号）；若遇到同类单向板，改用外置 3.3V USB-TTL 直连模组 UART。
2. **TLS 端口**：若 CORS 要求 SSL，把 `tls` 设为 `true`，端口通常是 443。
3. **坐标框架**：端口 8002 为 WGS84，8003 为 CGCS2000，选错会出现固定解但坐标偏移。
4. 需要 root 权限启用网卡与修改默认路由；建议写 udev 规则或 sudoers 免密。

## 许可

代码以 [MIT License](LICENSE) 开源，Copyright (c) 2026 VastDust。

第三方服务（CORS 账号）请遵守各自服务条款；`config.json` 中的真实账号不会入库。

## 仓库

<https://github.com/VastDust/uniknect-4g-rtk>
