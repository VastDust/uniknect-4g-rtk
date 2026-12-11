# ntrip_rtk.py — NTRIP 客户端：拉 RTCM 转发给 LC29HDA，同时上传 GGA
#
# 用法：
#   python3 ntrip_rtk.py
# 配置：改下面 CONFIG 里的 host/port/mountpoint/user/pass
#
# 链路：NTRIP Caster --TCP--> 本程序 --串口--> LC29HDA(RXD)
#       LC29HDA --串口--> 本程序(GGA) --TCP--> NTRIP Caster
import socket
import time
import base64
import os
import serial
import sys

CONFIG = {
    "host": "{host}",
    "port": 2101,              # 明文 2101；TLS 一般 443
    "mount": "{mountpoint}",
    "user": "{user}",
    "pass": "{pass}",
    "serial": "/dev/ttyUSB7",  # LC29HDA 的 CH340
    "baud": 115200,
    "gga_interval": 5.0,       # 每隔几秒向 Caster 上报一次 GGA（VRS 必须）
    "tls": False,              # True 时走 SSL
}

# 配置查找顺序：仓库根目录 config.json → 仓库根目录 config.example.json
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_cfg_path = os.path.join(_ROOT, "config.json")
if not os.path.exists(_cfg_path):
    _cfg_path = os.path.join(_ROOT, "config.example.json")
if os.path.exists(_cfg_path):
    try:
        import json
        with open(_cfg_path) as _f:
            CONFIG.update(json.load(_f))
        print("config loaded:", _cfg_path)
    except Exception as _e:
        print("config load fail:", _e)

# 运行日志输出到仓库 logs/ 目录
_log_dir = os.path.join(_ROOT, "logs")
os.makedirs(_log_dir, exist_ok=True)
LOG_PATH = os.path.join(_log_dir, "ntrip_client.log")
CSV_PATH = os.path.join(_log_dir, "rtk_evidence.csv")


def log(msg):
    line = "%s %s" % (time.strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


def nmea_checksum(body):
    c = 0
    for b in body.encode("ascii", "ignore"):
        c ^= b
    return "%02X" % c


class NtripClient(object):
    def __init__(self, cfg):
        self.cfg = cfg
        self.sock = None
        self.rx_rtcm = 0
        self.last_gga = None
        self.last_gga_sent = 0.0

    def connect(self):
        cfg = self.cfg
        log("connecting %s:%d mount=%s" % (cfg["host"], cfg["port"], cfg["mount"]))
        s = socket.create_connection((cfg["host"], cfg["port"]), timeout=10)
        if cfg["tls"]:
            import ssl
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            s = ctx.wrap_socket(s)
        token = base64.b64encode(
            ("%s:%s" % (cfg["user"], cfg["pass"])).encode()
        ).decode()
        req = (
            "GET /%s HTTP/1.0\r\n"
            "Host: %s:%d\r\n"
            "Ntrip-Version: Ntrip/2.0\r\n"
            "User-Agent: NTRIP MicroPythonRTK/1.0\r\n"
            "Authorization: Basic %s\r\n"
            "Connection: close\r\n\r\n"
        ) % (cfg["mount"], cfg["host"], cfg["port"], token)
        s.sendall(req.encode())
        s.settimeout(15)
        head = b""
        while b"\r\n\r\n" not in head and len(head) < 2048:
            d = s.recv(256)
            if not d:
                break
            head += d
        status = head.split(b"\r\n")[0].decode("utf-8", "replace")
        log("caster: %s" % status)
        if "200" not in status and "ICY" not in status:
            s.close()
            raise OSError("caster rejected: %s" % status)
        tail = head.split(b"\r\n\r\n", 1)
        if len(tail) == 2 and tail[1]:
            self._forward(tail[1])
        s.settimeout(1.0)
        self.sock = s
        log("connected, streaming RTCM")

    def _forward(self, data):
        if not data:
            return
        self.rx_rtcm += len(data)
        try:
            # CH340 连续大块写入会触发读返回 0，分块加小延时保持稳定
            for _i in range(0, len(data), 64):
                self.ser.write(data[_i:_i+64])
                time.sleep(0.002)
        except Exception as e:
            log("serial write fail: %s" % e)

    def feed_gga(self, sentence):
        self.last_gga = sentence
        # 解析 fix quality / 卫星数 / HDOP，用于验收记录
        try:
            txt = sentence.decode("ascii", "ignore").strip()
            body = txt.split("*")[0]
            f = body.split(",")
            if len(f) >= 9:
                fix = int(f[6]) if f[6] else 0
                sats = int(f[7]) if f[7] else 0
                hdop = f[8]
                if fix != getattr(self, "fix", None):
                    log("FIX_QUALITY %s -> %d (sats=%d)" %
                        (getattr(self, "fix", None), fix, sats))
                    self.fix = fix
                self.sats = sats
                self.hdop = hdop
        except Exception:
            pass

    def write_csv(self):
        try:
            new = not os.path.exists(CSV_PATH)
            with open(CSV_PATH, "a") as f:
                if new:
                    f.write("time,fix,sats,hdop,rtcm_bytes\n")
                f.write("%s,%s,%s,%s,%d\n" % (
                    time.strftime("%H:%M:%S"), getattr(self, "fix", ""),
                    getattr(self, "sats", ""), getattr(self, "hdop", ""),
                    self.rx_rtcm))
        except Exception:
            pass

    def status_line(self):
        s = "status fix=%s sats=%s hdop=%s rtcm=%d" % (
            getattr(self, "fix", "-"), getattr(self, "sats", "-"),
            getattr(self, "hdop", "-"), self.rx_rtcm)
        log(s)
        self.write_csv()

    def maybe_send_gga(self):
        if not self.sock or not self.last_gga:
            return
        now = time.time()
        if now - self.last_gga_sent < self.cfg["gga_interval"]:
            return
        try:
            self.sock.sendall(self.last_gga)
            self.last_gga_sent = now
            log("GGA sent: %s" % self.last_gga.strip().decode("ascii", "replace"))
        except Exception as e:
            log("GGA send fail: %s" % e)

    def open_serial(self):
        self.ser = serial.Serial(
            self.cfg["serial"], self.cfg["baud"], timeout=0.2, write_timeout=2)
        log("serial open %s @ %d" % (self.cfg["serial"], self.cfg["baud"]))

    def run(self, duration=None):
        self.open_serial()
        t_start = time.time()
        last_status = 0.0
        try:
            while duration is None or time.time() - t_start < duration:
                if time.time() - last_status >= 10:
                    self.status_line()
                    last_status = time.time()
                if self.sock is None:
                    try:
                        self.connect()
                    except Exception as e:
                        log("connect fail: %s, retry in 5s" % e)
                        time.sleep(5)
                        continue
                try:
                    data = self.ser.read(256)
                except (serial.SerialException, OSError) as e:
                    # 串口掉线：只重开串口，不动网络连接
                    log("serial error: %s, reopen in 1s" % e)
                    try:
                        self.ser.close()
                    except Exception:
                        pass
                    self.last_gga = None
                    time.sleep(1)
                    try:
                        self.open_serial()
                    except Exception as e2:
                        log("serial reopen fail: %s, retry in 3s" % e2)
                        time.sleep(3)
                    continue
                if data:
                    for line in data.split(b"\n"):
                        line = line.strip()
                        if line.endswith(b"GGA") or b"GGA," in line:
                            if line.startswith(b"$"):
                                self.feed_gga(line + b"\r\n")
                self.maybe_send_gga()
                try:
                    chunk = self.sock.recv(1024)
                    if chunk:
                        self._forward(chunk)
                    else:
                        log("caster closed stream")
                        raise OSError("closed")
                except socket.timeout:
                    continue
                except Exception as e:
                    log("stream error: %s, reconnect" % e)
                    try:
                        self.sock.close()
                    except Exception:
                        pass
                    self.sock = None
                    time.sleep(3)
        finally:
            try:
                if self.sock:
                    self.sock.close()
            except Exception:
                pass
            try:
                self.ser.close()
            except Exception:
                pass
            log("stopped, rtcm_bytes=%d" % self.rx_rtcm)


if __name__ == "__main__":
    dur = float(sys.argv[1]) if len(sys.argv) > 1 else None
    NtripClient(CONFIG).run(dur)
