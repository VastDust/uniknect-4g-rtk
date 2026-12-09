# ntrip_list_mounts.py — 用配置里的账号向 Caster 请求源列表，列出可用挂载点
import os
import socket
import base64
import json
import sys

CFG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")
if not os.path.exists(CFG):
    CFG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.example.json")
with open(CFG) as f:
    cfg = json.load(f)

host, port = cfg["host"], int(cfg["port"])
user, pwd = cfg["user"], cfg["pass"]

if not user or not pwd:
    print("请先在 ntrip_config.json 里填写 user / pass")
    sys.exit(1)

token = base64.b64encode(("%s:%s" % (user, pwd)).encode()).decode()
req = (
    "GET / HTTP/1.0\r\n"
    "Host: %s:%d\r\n"
    "Ntrip-Version: Ntrip/2.0\r\n"
    "User-Agent: NTRIP MountLister/1.0\r\n"
    "Authorization: Basic %s\r\n"
    "Connection: close\r\n\r\n"
) % (host, port, token)

s = socket.create_connection((host, port), timeout=10)
s.sendall(req.encode())
s.settimeout(8)
buf = b""
while len(buf) < 200000:
    try:
        d = s.recv(8192)
    except socket.timeout:
        break
    if not d:
        break
    buf += d
s.close()

txt = buf.decode("utf-8", "replace")
first = txt.split("\r\n")[0]
print("STATUS:", first)

mounts = []
for line in txt.splitlines():
    if line.startswith("STR;"):
        f = line.split(";")
        if len(f) > 4:
            mounts.append((f[1], f[2], f[4]))

print("MOUNTPOINTS:", len(mounts))
for name, ident, fmt in mounts[:40]:
    print("  %-24s %-24s %s" % (name, ident, fmt))
