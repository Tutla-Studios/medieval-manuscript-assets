#!/usr/bin/env sh
# Serve the asset pack and open the browser. Usage: ./serve.sh [port]
cd "$(dirname "$0")" || exit 1
PORT="${1:-8000}"
URL="http://localhost:$PORT/browser/"
PY=python3; command -v python3 >/dev/null 2>&1 || PY=python
( sleep 1
  if command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL"
  elif command -v open >/dev/null 2>&1; then open "$URL"
  else echo "Open $URL in your browser"; fi ) >/dev/null 2>&1 &
echo "Serving $(pwd) at $URL  (Ctrl+C to stop)"
exec "$PY" -m http.server "$PORT" --bind 127.0.0.1
