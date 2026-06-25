#!/usr/bin/env bash
# Watch Postgres connection usage during a load test (run alongside any k6 scenario).
# Confirms backend pool math stays safely under max_connections as workers scale.
set -euo pipefail
CONTAINER="${PG_CONTAINER:-carboncraft_postgres}"
DBUSER="${POSTGRES_USER:-carboncraft}"
DB="${POSTGRES_DB:-carboncraft_db}"
INTERVAL="${INTERVAL:-2}"

echo "Watching ${CONTAINER} (db=${DB}) every ${INTERVAL}s — Ctrl-C to stop"
printf "%-21s %-8s %-8s %-12s %-12s\n" "time" "total" "active" "idle_in_txn" "max_conns"
while true; do
  read -r total active idle maxc <<<"$(docker exec "$CONTAINER" psql -U "$DBUSER" -d "$DB" -tA -F' ' -c \
    "SELECT
       (SELECT count(*) FROM pg_stat_activity),
       (SELECT count(*) FROM pg_stat_activity WHERE state='active'),
       (SELECT count(*) FROM pg_stat_activity WHERE state='idle in transaction'),
       (SELECT setting FROM pg_settings WHERE name='max_connections');" 2>/dev/null)"
  printf "%-21s %-8s %-8s %-12s %-12s\n" "$(date +%H:%M:%S)" "${total:-?}" "${active:-?}" "${idle:-?}" "${maxc:-?}"
  sleep "$INTERVAL"
done
