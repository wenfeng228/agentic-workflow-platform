#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
state=$(mktemp -d /tmp/relay-test.XXXXXXXX)
export RELAY_STORAGE=services RELAY_MODE=test RELAY_BEDROCK=off
export PGHOST="$state" PGUSER=relay PGDATABASE=postgres PGPORT=5432
export REDIS_URL="unix://$state/redis.sock"
unset PGPASSWORD PGSERVICE PGPASSFILE
cleanup() {
  if [[ -n "${redis_pid:-}" ]]; then kill "$redis_pid" || true; wait "$redis_pid" || true; fi
  pg_ctl -D "$state/data" -m fast -w stop
  if [[ "$state" == /tmp/relay-test.???????? ]]; then rm -rf -- "$state"; fi
}
initdb -D "$state/data" -U relay --auth-local=trust --auth-host=reject --no-locale -E UTF8 >/dev/null
pg_ctl -D "$state/data" -l "$state/pg.log" -o "-k $state -h ''" -w start
trap cleanup EXIT
redis-server --dir "$state" --port 0 --unixsocket "$state/redis.sock" --unixsocketperm 700 --save '' >"$state/redis.log" 2>&1 &
redis_pid=$!
cd backend
.venv/bin/pytest -q tests
