#!/bin/bash
# One-shot off-hours deploy of the website-next service (built at low priority
# so a scheduled build can never starve the live panel). Logs to logs/.
set -uo pipefail
cd /opt/carboncraft
LOG=/opt/carboncraft/logs/offhours-deploy-$(date +%Y%m%d_%H%M).log
{
  echo "[$(date)] off-hours website-next deploy starting"
  nice -n 19 ionice -c3 bash scripts/deploy-website-next.sh
} >> "$LOG" 2>&1
