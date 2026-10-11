#!/usr/bin/env bash
# /ready-gated redeploy of a service. Builds, recreates, and WAITS for the backend's
# /ready probe (DB + Redis reachable) before declaring success — so a broken build or
# boot is caught immediately instead of silently serving errors.
#
# Usage:
#   scripts/redeploy.sh                 # backend (default)
#   scripts/redeploy.sh queue-worker
#   scripts/redeploy.sh dashboard
#
# Rollback if it fails: `git revert <commit> && scripts/redeploy.sh <service>`,
# or flip the relevant flag (WS_BACKPLANE_ENABLED / WEBHOOK_QUEUE_ENABLED / WEB_CONCURRENCY).
set -euo pipefail
cd "$(dirname "$0")/.."

SERVICE="${1:-backend}"
TIMEOUT="${READY_TIMEOUT:-90}"

if [ "$SERVICE" = "website-next" ]; then
  exec bash scripts/deploy-website-next.sh
fi

echo "==> Building ${SERVICE} ..."
docker compose build "${SERVICE}"

# Validate the immutable image, not a hot-patched running container. Scoped
# publishers must run the same checks before switching their image overrides.
if [ "$SERVICE" = "backend" ] || [ "$SERVICE" = "queue-worker" ] || [ "$SERVICE" = "scheduler" ]; then
  RELEASE_IMAGE="$(docker compose config --format json | python3 -c 'import json,sys; c=json.load(sys.stdin); s=sys.argv[1]; print(c["services"][s].get("image") or c["name"]+"-"+s)' "$SERVICE")"
  python3 scripts/check-release-schema.py "$RELEASE_IMAGE"
  python3 scripts/check-release-checkout.py "$RELEASE_IMAGE"
  python3 scripts/check-release-whatsapp-inbox.py "$RELEASE_IMAGE"
  python3 scripts/check-release-post-payment.py "$RELEASE_IMAGE"
fi

echo "==> Recreating ${SERVICE} ..."
docker compose up -d "${SERVICE}"

if [ "${SERVICE}" = "backend" ]; then
  echo "==> Waiting for backend /ready (DB + Redis) up to ${TIMEOUT}s ..."
  deadline=$(( $(date +%s) + TIMEOUT ))
  until docker exec carboncraft_backend curl -fs http://localhost:8000/ready >/dev/null 2>&1; do
    if [ "$(date +%s)" -ge "${deadline}" ]; then
      echo "!! /ready did not pass within ${TIMEOUT}s — recent logs:"
      docker logs carboncraft_backend --tail 40
      echo "!! Roll back: git revert <commit> && scripts/redeploy.sh backend"
      exit 1
    fi
    sleep 2
  done
  echo "==> backend /ready OK: $(docker exec carboncraft_backend curl -fs http://localhost:8000/ready)"
else
  echo "==> Waiting for ${SERVICE} container health ..."
  cid="$(docker compose ps -q "${SERVICE}")"
  for _ in $(seq 1 30); do
    hs="$(docker inspect -f '{{.State.Health.Status}}' "${cid}" 2>/dev/null || echo starting)"
    [ "${hs}" = "healthy" ] && break
    sleep 2
  done
  echo "==> ${SERVICE} health: $(docker inspect -f '{{.State.Health.Status}}' "${cid}" 2>/dev/null || echo unknown)"
fi
echo "==> Done."
