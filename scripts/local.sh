#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export RELAY_MODE=local
export RELAY_STATE="${RELAY_STATE:-$PWD/.local}"
port="${PORT:-8100}"
python="$PWD/backend/.venv/bin/python"
manage="$PWD/backend/manage.py"
mkdir -p "$RELAY_STATE"

stop() {
  local name pid file
  for name in web worker; do
    file="$RELAY_STATE/$name.pid"
    [[ -f "$file" ]] || continue
    pid=$(cat "$file")
    if [[ "$pid" =~ ^[0-9]+$ ]] && ps -p "$pid" -o command= | grep -Fq "$manage "; then
      kill "$pid" || true
      for _ in {1..50}; do kill -0 "$pid" 2>/dev/null || break; sleep .1; done
      if kill -0 "$pid" 2>/dev/null; then echo "$name did not stop" >&2; return 1; fi
    fi
    rm -f "$file"
  done
}

start() {
  local name=$1
  shift
  nohup "$python" "$manage" "$@" >"$RELAY_STATE/$name.log" 2>&1 </dev/null &
  echo "$!" >"$RELAY_STATE/$name.pid"
}

case "${1:-}" in
  down) stop; exit ;;
  up|serve) ;;
  *) echo 'Usage: local.sh up|down|serve' >&2; exit 2 ;;
esac
[[ -x "$python" && -f frontend/dist/index.html ]] || { echo 'Run make init first.' >&2; exit 1; }
[[ "$port" =~ ^[0-9]{1,5}$ ]] || exit 2
if curl --silent --max-time 2 -o /dev/null "http://127.0.0.1:$port/health/"; then
  echo 'Port already in use. Choose a different PORT or use make down.' >&2
  exit 1
fi
for file in "$RELAY_STATE"/*.pid; do
  if [[ -f "$file" ]] && kill -0 "$(cat "$file")" 2>/dev/null; then echo 'Already running. Use make down first.' >&2; exit 1; fi
done
"$python" "$manage" migrate --noinput
trap stop EXIT
trap 'exit 0' INT TERM
start worker worker
start web runserver "127.0.0.1:$port" --noreload
for _ in {1..100}; do
  kill -0 "$(cat "$RELAY_STATE/web.pid")" "$(cat "$RELAY_STATE/worker.pid")" 2>/dev/null || break
  if curl -fs "http://127.0.0.1:$port/health/" >/dev/null; then
    echo "Relay: http://127.0.0.1:$port"
    if [[ "$1" == serve ]]; then wait; else trap - EXIT; fi
    exit 0
  fi
  sleep .2
done
echo 'Startup failed. Check web.log and worker.log in the state directory.' >&2
exit 1
