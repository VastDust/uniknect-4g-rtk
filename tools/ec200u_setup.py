# ec200u_setup.py — 把 EC200U 配成 ECM 网卡并激活 4G 数据链路
#
# 用法：
#   python3 ec200u_setup.py --port /dev/ttyUSB1 status
#   python3 ec200u_setup.py --port /dev/ttyUSB1 setup --apn CMNET
#   python3 ec200u_setup.py --port /dev/ttyUSB1 dial
#   python3 ec200u_setup.py --port /dev/ttyUSB1 hangup
#
# 依赖：pyserial
import argparse
import sys
import time

import serial


def at(ser, cmd, wait=1.0):
    ser.write((cmd + "\r\n").encode())
    time.sleep(wait)
    buf = b""
    t0 = time.time()
    while time.time() - t0 < wait + 0.6:
        d = ser.read(512)
        if d:
            buf += d
    return buf.decode("ascii", "replace").replace("\r", "").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyUSB1", help="EC200U 的 AT 串口")
    ap.add_argument("--baud", type=int, default=115200)
    sub = ap.add_subparsers(dest="action", required=True)

    p_setup = sub.add_parser("setup", help="配置 APN 并启动数据拨号")
    p_setup.add_argument("--apn", default="CMNET")

    sub.add_parser("status", help="查看模组与拨号状态")
    sub.add_parser("dial", help="启动数据拨号（需先 setup）")
    sub.add_parser("hangup", help="断开数据拨号")

    args = ap.parse_args()

    try:
        ser = serial.Serial(args.port, args.baud, timeout=0.3)
    except Exception as e:
        print("打开串口失败:", e)
        print("提示：先执行 sudo chmod a+rw %s" % args.port)
        sys.exit(1)

    try:
        ser.reset_input_buffer()
        r = at(ser, "AT")
        if "OK" not in r:
            print("模组无 AT 响应，输出:", repr(r))
            sys.exit(2)

        if args.action == "status":
            for c in ("ATI", "AT+CPIN?", "AT+CSQ", "AT+CGREG?",
                      'AT+QCFG="usbnet"', "AT+CGDCONT?", "AT+QNETDEVCTL?",
                      "AT+CGPADDR", "AT+QNWINFO"):
                print("[%s]" % c)
                print("   ", at(ser, c) or "(empty)")

        elif args.action == "setup":
            print(at(ser, 'AT+CGDCONT=1,"IP","%s"' % args.apn))
            print(at(ser, "AT+QNETDEVCTL=1,1,1", 1.5))
            print("等待 PDN 激活 …")
            time.sleep(8)
            print(at(ser, "AT+QNETDEVCTL?"))
            print(at(ser, "AT+CGPADDR"))

        elif args.action == "dial":
            print(at(ser, "AT+QNETDEVCTL=1,1,1", 1.5))
            time.sleep(8)
            print(at(ser, "AT+CGPADDR"))

        elif args.action == "hangup":
            print(at(ser, "AT+QNETDEVCTL=0,1,1", 1.5))
    finally:
        ser.close()

    print()
    print("主机侧还需执行：")
    print("  sudo ip link set <ECM网卡> up")
    print("  sudo dhclient <ECM网卡>")
    print("  sudo ip route replace default via <网关> dev <ECM网卡> metric 100")


if __name__ == "__main__":
    main()
