#!/bin/bash
# 证据采集：记录时间、设备、4G 路由，并运行 NTRIP 客户端
# 用法：bash tools/evidence_run.sh [运行秒数，默认 600]
set -u

REPO=$(cd "$(dirname "$0")/.." && pwd)
DUR=${1:-600}
STAMP=$(date +%Y%m%d_%H%M%S)
LOG="$REPO/logs/evidence_${STAMP}.log"
mkdir -p "$REPO/logs"

{
  echo "=== RTK 证据采集 $STAMP ==="
  date "+%F %T %Z"
  echo "[设备]"
  lsusb | grep -E "2c7c|1a86|10c4|quectel" || true
  ls -l /dev/serial/by-id/usb-1a86_USB_Serial-if00-port0 2>/dev/null || true
  echo "[4G 路由]"
  ip -br addr show enx024bb3b9ebe5 2>/dev/null || true
  ip route get 103.143.19.54 2>/dev/null | head -1 || true
  echo "[客户端启动]"
} | tee "$LOG"

cd "$REPO"
python3 src/ntrip_client.py "$DUR" 2>&1 | tee -a "$LOG"

echo "=== 结束 $(date '+%F %T') ===" | tee -a "$LOG"
echo "证据日志：$LOG"
