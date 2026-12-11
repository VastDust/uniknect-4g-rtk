# rtk_main.py — 板端 NTRIP RTK 主程序（MicroPython）
#
# 备选路线：当前主方案为 LC29HDA USB 直连 + 主机侧 NTRIP 客户端（src/ntrip_client.py）。
# 实测 UART7 未能与 LC29HDA 建立通信，本文件保留板端实现思路备查。
#
# 硬件：
#   LC29HDA TXD → PE7 (UART7 RX)
#   LC29HDA RXD → PE8 (UART7 TX)
#   LC29HDA GND → GND
#   EC200U 装在 QADP 上（USART6，由 quectel 库管理）
#
# 运行：
#   import rtk_main
#   Ctrl-C 退出
import machine
import time
import _thread
import usocket as socket
import ubinascii
import quectel

# ============ 配置 ============
HOST = "{host}"
PORT = 2101
MOUNT = "{mountpoint}"
USER = "{user}"
PASS = "{pass}"
APN = None                 # eSIM 通常免填
UART_ID = 7
BAUD = 115200
GGA_INTERVAL = 5           # 秒
LOG_PATH = "/flash/rtk.log"

_state = {
    "gga": None,
    "gga_sent": 0.0,
    "rtcm": 0,
    "nmea": 0,
    "running": True,
}
_lock = _thread.allocate_lock()


def log(msg):
    line = "%s %s" % (time.strftime("%H:%M:%S"), msg)
    print(line)
    try:
        f = open(LOG_PATH, "a")
        f.write(line + "\n")
        f.close()
    except Exception:
        pass


def checksum_ok(s):
    n = s.find(b"*")
    if n < 1 or len(s) < n + 3:
        return False
    c = 0
    for b in s[1:n]:
        c ^= b
    try:
        return c == int(s[n + 1:n + 3], 16)
    except Exception:
        return False


def gnss_reader(uart):
    """线程：持续读 UART7，保存最新 GGA"""
    buf = bytearray()
    while _state["running"]:
        try:
            d = uart.read(128)
        except Exception:
            d = None
        if not d:
            time.sleep(0.05)
            continue
        for b in d:
            if b == 10:
                if buf and checksum_ok(bytes(buf)):
                    typ = bytes(buf[1:6])
                    if typ.endswith(b"GGA"):
                        with _lock:
                            _state["gga"] = bytes(buf) + b"\r\n"
                    _state["nmea"] += 1
                buf = bytearray()
            elif b != 13:
                if len(buf) < 128:
                    buf.append(b)
                else:
                    buf = bytearray()


def connect_caster():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(15)
    addr = socket.getaddrinfo(HOST, PORT)[0][-1]
    s.connect(addr)
    token = ubinascii.b2a_base64(("%s:%s" % (USER, PASS)).encode()).strip().decode()
    req = (
        "GET /%s HTTP/1.0\r\n"
        "Host: %s:%d\r\n"
        "Ntrip-Version: Ntrip/2.0\r\n"
        "User-Agent: NTRIP UniKnectRTK/1.0\r\n"
        "Authorization: Basic %s\r\n"
        "Connection: close\r\n\r\n"
    ) % (MOUNT, HOST, PORT, token)
    s.send(req.encode())
    head = b""
    while b"\r\n\r\n" not in head and len(head) < 1024:
        d = s.recv(128)
        if not d:
            break
        head += d
    first = head.split(b"\r\n")[0].decode("utf-8", "ignore")
    log("caster: " + first)
    if "200" not in first and "ICY" not in first:
        s.close()
        raise OSError("rejected: " + first)
    rest = head.split(b"\r\n\r\n", 1)
    if len(rest) == 2 and rest[1]:
        uart_ctx["u"].write(rest[1])
        _state["rtcm"] += len(rest[1])
    s.settimeout(2)
    return s


uart_ctx = {}


def net_loop():
    """线程：连 Caster、发 GGA、收 RTCM 写串口"""
    while _state["running"]:
        try:
            sock = connect_caster()
        except Exception as e:
            log("connect fail: %s" % e)
            time.sleep(5)
            continue
        try:
            while _state["running"]:
                gga = _state["gga"]
                now = time.time()
                if gga and now - _state["gga_sent"] > GGA_INTERVAL:
                    sock.send(gga)
                    _state["gga_sent"] = now
                    log("GGA sent: " + gga.decode("ascii", "ignore").strip())
                try:
                    chunk = sock.recv(256)
                except OSError:
                    chunk = None
                if chunk:
                    uart_ctx["u"].write(chunk)
                    _state["rtcm"] += len(chunk)
                if chunk is None:
                    time.sleep(0.02)
        except Exception as e:
            log("stream error: %s" % e)
        finally:
            try:
                sock.close()
            except Exception:
                pass
        time.sleep(3)


def main():
    _thread.stack_size(4096)
    log("=== rtk_main start ===")
    net = quectel.Network()
    try:
        log("net init: %s" % net.init())
        log("usim: %s" % net.query_usim())
        net.attach()
        t0 = time.time()
        while not net.is_connected() and time.time() - t0 < 30:
            time.sleep(1)
        log("connected=%s ip=%s" % (net.is_connected(), net.get_ip()))
    except Exception as e:
        log("network EXC %s: %s" % (type(e).__name__, e))

    uart = machine.UART(UART_ID, BAUD, bits=8, parity=None, stop=1, rxbuf=1024)
    uart_ctx["u"] = uart
    log("uart%d open @ %d" % (UART_ID, BAUD))

    _thread.start_new_thread(gnss_reader, (uart,))
    _thread.start_new_thread(net_loop, ())

    try:
        while True:
            time.sleep(10)
            log("status nmea=%d rtcm=%d gga=%s" % (
                _state["nmea"], _state["rtcm"],
                "yes" if _state["gga"] else "no"))
    except KeyboardInterrupt:
        _state["running"] = False
        log("=== stopped by user ===")
        try:
            uart.deinit()
        except Exception:
            pass


main()
