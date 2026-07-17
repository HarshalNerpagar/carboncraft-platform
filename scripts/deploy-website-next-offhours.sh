#!/bin/bash
# One-shot off-hours deploy of the website-next service (built at low priority
# so a scheduled build can never starve the live panel). Logs to logs/.
set -uo pipefail
cd /opt/carboncraft
LOG=/opt/carboncraft/logs/offhours-deploy-$(date +%Y%m%d_%H%M).log
{
  echo "[$(date)] off-hours website-next deploy starting"
  nice -n 19 ionice -c3 docker compose build website-next && \
  docker compose up -d website-next && \
  sleep 20 && \
  code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 15 https://carboncraft.in/api/health) && \
  echo "[$(date)] deploy done, health=$code"
  docker ps --format '{{.Names}} {{.Status}}' | grep website_next
} >> "$LOG" 2>&1
