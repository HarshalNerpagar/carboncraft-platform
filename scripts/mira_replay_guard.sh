#!/usr/bin/env bash
# Root-side watchdog for scripts/mira_replay_run.py: writes OUT/STOP the moment the live
# worker's journal shows model_usage_limit, so the replay yields to live chats.
#   scripts/mira_replay_guard.sh /var/lib/carboncraft-pilot/mira2-replay &
set -u
OUT="${1:?output dir}"; SINCE="$(date -Is)"
while sleep 20; do
  if journalctl -u carboncraft-pilot --since "$SINCE" --no-pager -q 2>/dev/null | grep -q model_usage_limit; then
    touch "$OUT/STOP"; echo "$(date -Is) model_usage_limit seen in carboncraft-pilot journal: STOP written"; exit 0
  fi
  [ -e "$OUT/DONE" ] && exit 0
done
