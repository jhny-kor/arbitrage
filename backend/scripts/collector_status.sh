#!/bin/sh
# Collector health at a glance, for the multi-day observation run.
#
# Uses jq (/usr/bin/jq, ships with macOS) rather than python3, which lives in Homebrew and is
# not on PATH in every shell.
#
# Usage:  sh backend/scripts/collector_status.sh [hours]

set -u
HOURS="${1:-24}"
API="http://localhost:8000/api/v1"
PG="docker exec arbitrage-postgres-1 psql -U arbiscope -d arbiscope -t -A"

printf '=== process ===\n'
if pgrep -f "uvicorn arbiscope.main:app" > /dev/null 2>&1; then
    pid=$(pgrep -f "uvicorn arbiscope.main:app" | head -1)
    printf 'collector   RUNNING  pid %s  up %s\n' "$pid" "$(ps -o etime= -p "$pid" | tr -d ' ')"
else
    printf 'collector   NOT RUNNING\n'
fi

printf '\n=== market ===\n'
snapshot=$(curl -s --max-time 5 "$API/markets/latest?symbol=BTC/USDT")
if [ -z "$snapshot" ]; then
    printf 'api         NO RESPONSE on :8000\n'
else
    printf 'venues      %s\n' "$(echo "$snapshot" | jq -r '[.data.items[].exchange] | unique | join(", ")')"
    printf 'count       %s of 7\n' "$(echo "$snapshot" | jq -r '[.data.items[].exchange] | unique | length')"
    printf 'fx rate     %s\n' "$(echo "$snapshot" | jq -r '.data.fx_rate.rate // "MISSING — KRW pairs cannot be priced"')"
    # Venue status stays HEALTHY when the collector task dies, so read this line, not that one.
    health=$(curl -s --max-time 5 "$API/health")
    printf 'pipeline    %s (last cycle %ss ago)\n' \
        "$(echo "$health" | jq -r '.data.status')" \
        "$(echo "$health" | jq -r '.data.collection_age_seconds')"
fi

printf '\n=== storage ===\n'
$PG -c "SELECT 'snapshot lag   ' || COALESCE(date_trunc('second', now() - max(received_timestamp))::text, 'no data') FROM market_snapshots;"
$PG -c "SELECT 'rollup rows    ' || count(*) || '  (lag ' || COALESCE(date_trunc('second', now() - max(bucket))::text, 'n/a') || ')' FROM premium_minutes;"
$PG -c "SELECT 'database size  ' || pg_size_pretty(pg_database_size('arbiscope'));"
docker exec arbitrage-postgres-1 df -h /var/lib/postgresql/data 2>/dev/null |
    awk 'NR==2 {printf "disk free      %s (%s used)\n", $4, $5}'

printf '\n=== coverage, last %s h ===\n' "$HOURS"
# Below ~95%% means collection stopped at some point in the window; the gap list says when.
$PG -c "SELECT 'observed       ' || count(*) || ' of ' || ($HOURS * 60) ||
        ' min  (' || round(100.0 * count(*) / ($HOURS * 60.0), 2) || '%)'
        FROM premium_minutes
        WHERE base_asset = 'BTC' AND bucket > now() - interval '$HOURS hours';"
$PG -c "WITH ordered AS (
            SELECT bucket, lag(bucket) OVER (ORDER BY bucket) AS previous
            FROM premium_minutes
            WHERE base_asset = 'BTC' AND bucket > now() - interval '$HOURS hours'
        )
        SELECT 'gap            ' || previous || ' -> ' || bucket || '  (' || (bucket - previous) || ')'
        FROM ordered
        WHERE previous IS NOT NULL AND bucket - previous > interval '3 minutes'
        ORDER BY bucket - previous DESC LIMIT 5;"
