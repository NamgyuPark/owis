#!/bin/sh
# Start the local workshop screen. It watches for a CANable and serves http://127.0.0.1:8765/
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
if [ -z "$PY" ]; then
  echo "Python 3이 필요합니다. 설치한 뒤 다시 실행하세요."
  exit 1
fi
PORT="${OWIS_WEB_PORT:-8765}"
URL="http://127.0.0.1:${PORT}/"
if command -v lsof >/dev/null 2>&1 && lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "이미 실행 중입니다.  ${URL}"
  command -v open >/dev/null 2>&1 && open "$URL"
  exit 0
fi
echo "OWIS workshop UI  ${URL}"
if command -v open >/dev/null 2>&1; then
  (sleep 0.4 && open "$URL") &
fi
exec "$PY" web/server.py
