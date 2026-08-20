#!/bin/sh
# Supervisor for the read-only market collector.
#
# Restarts the collector on two different failures, because they look nothing alike:
#
#   1. The process exits — crash, OOM, kill. The outer loop restarts it.
#   2. The process lives but stops collecting. On 2026-08-12 a driver error killed the collector
#      task while uvicorn kept answering 200 with seven "healthy" venues from memory. Nothing
#      exited, so a process-liveness check saw a perfectly fine service for 25 minutes.
#      The watchdog below polls /api/v1/readiness, which goes 503 once the last collection cycle
#      is older than MAX_COLLECTION_AGE_SECONDS, and kills the process so case 1 handles it.
#
# Why a shell loop and not launchd: the project lives under ~/Documents, which macOS TCC
# protects. A launchd agent cannot even read .venv/pyvenv.cfg there and dies with
# "Operation not permitted" before Python starts. A process launched from a terminal inherits
# the terminal's file access, so this works with no permission changes. To use launchd instead,
# grant Full Disk Access to .venv/bin/python and install deploy/com.arbiscope.collector.plist.
#
# Start (from a terminal, survives that terminal closing):
#     cd <repo>/backend
#     nohup sh scripts/run_collector.sh >> supervisor.log 2>&1 < /dev/null & disown
#
# Stop — the supervisor first, or it will just restart the collector:
#     pkill -f run_collector.sh && pkill -f "uvicorn arbiscope.main:app"

set -u

# Derived, not hardcoded, so the script works from any checkout.
ROOT=$(cd "$(dirname "$0")/.." && pwd)
LOG="$ROOT/collector.log"
READINESS="http://127.0.0.1:8000/api/v1/readiness"
RESTART_DELAY=10
HEALTH_INTERVAL=30
# Consecutive bad probes before restarting. Four at 30s is two minutes of confirmed failure,
# so a single slow response or a brief dependency blip never triggers a restart.
HEALTH_FAILURES=4

cd "$ROOT" || exit 1

log() {
    echo "[supervisor] $1 $(date '+%Y-%m-%d %H:%M:%S%z')" >> "$LOG"
}

log "started pid $$"

while true; do
    DATABASE_URL="postgresql+asyncpg://arbiscope:arbiscope@127.0.0.1:5432/arbiscope" \
    REDIS_URL="redis://127.0.0.1:6379/0" \
    DATABASE_HOST=127.0.0.1 \
    DATABASE_PORT=5432 \
    REDIS_HOST=127.0.0.1 \
    REDIS_PORT=6379 \
    PUBLIC_MARKET_DATA_ENABLED=true \
    PUBLIC_MARKET_WEBSOCKET_ENABLED=false \
    PUBLIC_FUNDING_DATA_ENABLED=true \
    MIN_HEALTHY_COLLECTORS=4 \
    MAX_COLLECTION_AGE_SECONDS=120 \
    AUTH_MODE=none \
    PUBLIC_EXPOSURE=false \
    TRADING_ENABLED=false \
    WITHDRAWAL_ENABLED=false \
    EMERGENCY_STOP=true \
    "$ROOT/.venv/bin/uvicorn" arbiscope.main:app --host 127.0.0.1 --port 8000 >> "$LOG" 2>&1 &
    collector=$!

    failures=0
    while kill -0 "$collector" 2>/dev/null; do
        # Sleeping first doubles as the startup grace period.
        sleep "$HEALTH_INTERVAL"
        code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$READINESS" 2>/dev/null)
        if [ "$code" = "200" ]; then
            failures=0
            continue
        fi
        failures=$((failures + 1))
        log "readiness=$code ($failures/$HEALTH_FAILURES)"
        if [ "$failures" -ge "$HEALTH_FAILURES" ]; then
            log "pipeline stalled, killing collector pid $collector"
            kill "$collector" 2>/dev/null
            break
        fi
    done

    wait "$collector" 2>/dev/null
    status=$?
    log "collector exited status=$status, restarting in ${RESTART_DELAY}s"
    # Spacing matters after a reboot: Postgres and Redis are in Docker Desktop, which starts
    # later than anything else, so the first few attempts are expected to fail.
    sleep "$RESTART_DELAY"
done
