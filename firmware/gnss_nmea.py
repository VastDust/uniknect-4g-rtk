# gnss_nmea.py — 阶段A：读取 LC29HDA 的 NMEA（UART7: PE8=TX / PE7=RX, 115200 8N1）
# 运行方式：在 REPL 中执行本文件；Ctrl-C 停止。
# 备选路线：实测 UART7 未能与 LC29HDA 通信，主方案已改为 USB 直连，本文件保留备查。
import machine
import time

UART_ID  = 7
BAUD     = 115200
RXBUF    = 512
MAX_LINE = 128          # NMEA 单句 <= 82 字节，留余量；超长句丢弃，避免无界增长
SHOW_RAW = False        # True 时额外打印所有校验通过的句子

FIX = {0: '无效', 1: '单点SPS', 2: 'DGPS', 4: 'RTK固定', 5: 'RTK浮点', 6: '估计'}


def checksum_ok(s):
    # s: bytes，不含 CR/LF
    n = s.find(b'*')
    if not s.startswith(b'$') or n < 1 or len(s) < n + 3:
        return False
    c = 0
    for b in s[1:n]:
        c ^= b
    try:
        return c == int(s[n + 1:n + 3], 16)
    except Exception:
        return False


def show_gga(text):
    f = text.split(',')
    if len(f) < 10:
        print('GGA 字段不足:', text)
        return
    try:
        q = int(f[6] or -1)
        ns = int(f[7] or 0)
    except Exception:
        q, ns = -1, 0
    print('GGA utc=%s lat=%s%s lon=%s%s q=%d(%s) sat=%d hdop=%s alt=%sm'
          % (f[1], f[2], f[3], f[4], f[5], q, FIX.get(q, '未知'), ns, f[8], f[9]))


def main():
    try:
        u = machine.UART(UART_ID, BAUD, bits=8, parity=None, stop=1, rxbuf=RXBUF)
    except Exception as e:
        print('UART 初始化失败: %s: %s' % (type(e).__name__, e))
        return

    print('UART%d @ %d 已打开 (rxbuf=%d)，Ctrl-C 停止' % (UART_ID, BAUD, RXBUF))
    line = bytearray()
    ok = bad = gga = 0
    last_rx = time.time()
    try:
        while True:
            data = u.read(64)          # 非阻塞读，无数据返回 None
            if not data:
                if time.time() - last_rx > 5.0:
                    print('…5s 无数据：检查 TX/RX 是否交叉、波特率、GNSS 是否已上电')
                    last_rx = time.time()
                time.sleep(0.02)
                continue
            last_rx = time.time()
            for b in data:
                if b == 10:            # '\n' 断句
                    if line:
                        s = bytes(line)
                        line = bytearray()
                        if checksum_ok(s):
                            ok += 1
                            if SHOW_RAW:
                                print(s.decode())
                            if s[1:6].endswith(b'GGA'):
                                gga += 1
                                show_gga(s.decode())
                        else:
                            bad += 1
                    continue
                if b == 13:            # 忽略 '\r'
                    continue
                if len(line) < MAX_LINE:
                    line.append(b)
                else:
                    line = bytearray()  # 超长句丢弃
                    bad += 1
    except KeyboardInterrupt:
        print('已停止：合法句=%d 非法句=%d GGA=%d' % (ok, bad, gga))
    finally:
        try:
            u.deinit()
        except Exception:
            pass


main()
