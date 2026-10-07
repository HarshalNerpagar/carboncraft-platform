#!/usr/bin/env bash
# Production website entrypoint: build -> immutable candidate probe -> cutover -> live probe.
# No ads, schedulers, backend services, or customer messages are touched.
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>/run/carboncraft-mira-release.lock
flock -x 9
umask 077
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
docker compose config --format json > "$work/compose.json"
old_id="$(docker compose ps -q website-next)"
if [ -z "$old_id" ]; then echo 'No current website container; bootstrap requires explicit release review.' >&2; exit 1; fi
old_image="$(docker inspect --format '{{.Image}}' "$old_id")"
# Preserve deployed runtime settings even if a concurrent host .env has drifted.
# Build args are separately frozen from the current explicitly reviewed compose.
docker inspect --format '{{json .Config.Env}}' "$old_id" > "$work/runtime-env.json"
python3 - "$work" <<'PY'
import json,pathlib,sys
p=pathlib.Path(sys.argv[1]); c=json.loads((p/'compose.json').read_text())
s=c['services']['website-next']; s['environment']=dict(x.split('=',1) for x in json.loads((p/'runtime-env.json').read_text()))
s.pop('env_file',None)
(p/'compose.json').write_text(json.dumps(c))
PY
compose=(docker compose --project-directory "$PWD" -f "$work/compose.json")
"${compose[@]}" build website-next
built_tag="$(python3 -c 'import json,sys;c=json.load(open(sys.argv[1]));s=c["services"]["website-next"];print(s.get("image") or c["name"]+"-website-next")' "$work/compose.json")"
new_image="$(docker image inspect --format '{{.Id}}' "$built_tag")"
receipt="$PWD/output/website-releases/$(date -u +%Y%m%dT%H%M%SZ)-$$"
mkdir -p "$receipt"
if ! python3 scripts/check-release-website.py "$new_image" | tee "$receipt/candidate.json"; then
  if [[ "$built_tag" != sha256:* ]]; then docker tag "$old_image" "$built_tag"; fi
  printf '{"status":"blocked_before_cutover","retained_image":"%s","rejected_image":"%s"}\n' "$old_image" "$new_image" > "$receipt/result.json"
  exit 1
fi
python3 - "$work" "$new_image" "$old_image" <<'PY'
import json,pathlib,sys
for name,image in [('candidate',sys.argv[2]),('rollback',sys.argv[3])]:
    pathlib.Path(sys.argv[1],name+'.json').write_text(json.dumps({'services':{'website-next':{'image':image}}}))
PY
rollback() {
  echo 'Website release failed; restoring previous immutable image.' >&2
  "${compose[@]}" -f "$work/rollback.json" up -d --no-deps --no-build website-next
  if [[ "$built_tag" != sha256:* ]]; then docker tag "$old_image" "$built_tag"; fi
  if ! wait_healthy "$old_image"; then echo 'Rollback failed verification; operator intervention required.' >&2; return 1; fi
  printf '{"status":"rolled_back","restored_image":"%s","rejected_image":"%s"}\n' "$old_image" "$new_image" > "$receipt/result.json"
}
wait_healthy() {
  local expected="$1" current health actual
  for _ in $(seq 1 45); do
    current="$("${compose[@]}" ps -q website-next)"
    health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}' "$current" 2>/dev/null || true)"
    actual="$(docker inspect --format '{{.Image}}' "$current" 2>/dev/null || true)"
    if [ "$health" = healthy ] && [ "$actual" = "$expected" ]; then return 0; fi
    sleep 2
  done
  return 1
}
if ! "${compose[@]}" -f "$work/candidate.json" up -d --no-deps --no-build website-next; then rollback; exit 1; fi
if ! wait_healthy "$new_image"; then rollback; exit 1; fi
if ! node scripts/website-release/check-tracking.cjs https://carboncraft.in | tee "$receipt/production.json"; then rollback; exit 1; fi
if ! node scripts/check-website-funnel.cjs --url https://carboncraft.in --pixel-id 957103396186636 | tee "$receipt/production-funnel.json"; then rollback; exit 1; fi
printf '{"status":"verified","image":"%s","previous_image":"%s"}\n' "$new_image" "$old_image" > "$receipt/result.json"
echo "Website release verified: $new_image"
