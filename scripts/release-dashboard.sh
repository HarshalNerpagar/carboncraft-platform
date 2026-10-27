#!/usr/bin/env bash
# Release the dashboard as an overlay on the running image.
#
#   scripts/release-dashboard.sh <slug>            build, validate, cut over, verify
#   scripts/release-dashboard.sh --rollback FILE   restore a recorded compose file
#
# The overlay keeps every previously built hashed asset, so tabs opened before
# the release keep loading. The build uses the API address of the running
# image; the cutover reuses the running container's own compose file with only
# the dashboard image changed, under the shared release lock, and verifies
# file hashes, health and the public page before declaring success.
set -euo pipefail
REPO=/opt/carboncraft
LOCK=/run/carboncraft-mira-release.lock
C=carboncraft_dashboard
ok()   { printf '    ok    %s\n' "$*"; }
die()  { printf '    FAIL  %s\n' "$*" >&2; exit "${2:-1}"; }
step() { printf '\n==> %s\n' "$*"; }
up()   { docker compose -p carboncraft --project-directory "$REPO" -f "$1" up -d --no-deps --no-build dashboard; }
healthy() {
  for _ in $(seq 1 40); do
    [ "$(docker inspect "$C" --format '{{.State.Health.Status}}' 2>/dev/null)" = healthy ] && return 0; sleep 3
  done; return 1
}

if [ "${1:-}" = --rollback ]; then
  FILE="${2:?usage: --rollback FILE}"; step "ROLLBACK to $FILE"
  exec 9>"$LOCK"; flock -w 600 9 || die "release lock busy"
  up "$FILE" && healthy && ok "dashboard restored and healthy" || die "rollback did not become healthy" 4
  exit 0
fi

SLUG="${1:?usage: release-dashboard.sh <slug>}"
TS="$(date +%Y%m%d-%H%M%S)"
OUT="$REPO/output/releases"; mkdir -p "$OUT"

step "PREFLIGHT"
[ -z "$(git -C "$REPO" status --porcelain dashboard/)" ] || die "uncommitted changes under dashboard/"
LIVE_JSON="$(docker inspect "$C" --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}')"
[ -f "$LIVE_JSON" ] || die "running container's compose file is missing: $LIVE_JSON"
BEFORE="$(docker inspect "$C" --format '{{.Image}}')"
BEFORE_ID="$(docker inspect "$C" --format '{{.Id}}')"
API="$(docker exec "$C" cat /usr/share/nginx/html/build-config.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["api_url"])')"
ok "running image ${BEFORE:7:12} from $(basename "$LIVE_JSON"); api $API"
cp "$LIVE_JSON" "$OUT/dashboard-$TS-$SLUG.rollback.json"
docker tag "$BEFORE" "carboncraft-dashboard:rollback-$TS"
ok "rollback: image carboncraft-dashboard:rollback-$TS, compose $OUT/dashboard-$TS-$SLUG.rollback.json"

step "BUILD"
( cd "$REPO/dashboard" && VITE_API_URL="$API" VITE_ENVIRONMENT=production npm run build >/tmp/dash-build-$TS.log 2>&1 ) || die "npm run build failed (see /tmp/dash-build-$TS.log)" 2
( cd "$REPO/dashboard" && npm run test:build-config >/dev/null 2>&1 ) || die "build-config check failed" 2
CTX="/tmp/dash-release-$TS"; rm -rf "$CTX"; mkdir -p "$CTX"; cp -a "$REPO/dashboard/dist" "$CTX/dist"
docker tag "$BEFORE" "carboncraft-dashboard:base-$TS"
printf 'FROM carboncraft-dashboard:base-%s\nCOPY dist/ /usr/share/nginx/html/\n' "$TS" > "$CTX/Dockerfile"
IMAGE="carboncraft-dashboard:rel-$TS-$SLUG"
docker build -q -t "$IMAGE" "$CTX" >/dev/null || die "overlay build failed" 2
ok "built $IMAGE (overlay on ${BEFORE:7:12})"

step "VALIDATE"
python3 "$REPO/scripts/check-release-dashboard.py" "$IMAGE" >/tmp/dash-check-$TS.log 2>&1 || die "check-release-dashboard failed (see /tmp/dash-check-$TS.log)" 3
ok "check-release-dashboard passed"

NEW_JSON="$OUT/dashboard-$TS-$SLUG.compose.json"
python3 - "$LIVE_JSON" "$NEW_JSON" "$IMAGE" <<'PY'
import json, sys
src, dst, image = sys.argv[1:]
data = json.load(open(src))
data['services']['dashboard']['image'] = image
data['services']['dashboard'].pop('build', None)
json.dump(data, open(dst, 'w'), indent=2)
PY
chmod 600 "$NEW_JSON" "$OUT/dashboard-$TS-$SLUG.rollback.json"

step "CUT OVER"
exec 9>"$LOCK"; flock -w 600 9 || die "release lock busy" 4
rollback() { printf '    ...   rolling back\n'; up "$OUT/dashboard-$TS-$SLUG.rollback.json" >/dev/null 2>&1 && healthy && ok "rolled back" || printf '    FAIL  rollback unhealthy: inspect %s now\n' "$C" >&2; exit 4; }
up "$NEW_JSON" >/tmp/dash-up-$TS.log 2>&1 || { cat /tmp/dash-up-$TS.log >&2; rollback; }
[ "$(docker inspect "$C" --format '{{.Id}}' 2>/dev/null)" != "$BEFORE_ID" ] || { printf '    FAIL  container was not replaced\n' >&2; rollback; }
healthy || { printf '    FAIL  not healthy\n' >&2; rollback; }
ok "dashboard replaced and healthy"

step "VERIFY"
( cd "$REPO/dashboard/dist" && find . -type f -exec sha256sum {} + | sort -k2 ) > /tmp/dash-want-$TS.txt
docker exec "$C" sh -c 'cd /usr/share/nginx/html && find . -type f -exec sha256sum {} + | sort -k2' > /tmp/dash-have-$TS.txt
missing="$(join -1 2 -2 2 -v1 <(sort -k2 /tmp/dash-want-$TS.txt) <(sort -k2 /tmp/dash-have-$TS.txt) | wc -l)"
differ="$(join -1 2 -2 2 <(sort -k2 /tmp/dash-want-$TS.txt) <(sort -k2 /tmp/dash-have-$TS.txt) | awk '$2!=$3' | wc -l)"
[ "$missing" = 0 ] && [ "$differ" = 0 ] || { printf '    FAIL  %s missing, %s differing files\n' "$missing" "$differ" >&2; rollback; }
ok "all $(wc -l < /tmp/dash-want-$TS.txt) built files served byte-identical"
code="$(curl -s -o /tmp/dash-index-$TS.html -w '%{http_code}' https://dashboard.carboncraft.in/agent-pilot)"
bundle="$(grep -oE 'assets/[A-Za-z0-9_.-]+\.js' "$REPO/dashboard/dist/index.html" | head -1)"
[ "$code" = 200 ] && grep -q "$bundle" /tmp/dash-index-$TS.html || { printf '    FAIL  public page %s or bundle %s not served\n' "$code" "$bundle" >&2; rollback; }
ok "public /agent-pilot 200 and serves $bundle"
python3 "$REPO/scripts/check-release-dashboard.py" "$IMAGE" >/dev/null 2>&1 && ok "post-release dashboard check passed" || printf '    warn  post-release check failed; investigate\n'

step "RELEASE COMPLETE — slug=$SLUG"
echo "    rollback:  scripts/release-dashboard.sh --rollback $OUT/dashboard-$TS-$SLUG.rollback.json"
