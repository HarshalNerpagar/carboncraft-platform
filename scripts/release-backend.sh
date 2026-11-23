#!/usr/bin/env bash
# =============================================================================
# release-backend.sh — safe, repeatable backend release with automatic rollback
# =============================================================================
# Backend code is BAKED INTO THE IMAGE (there is no code mount), so a repo
# commit does not reach production until a new image is built and the container
# recreated. This script is the only supported way to do that.
#
# The three backend services (backend, scheduler, queue-worker) share one
# Dockerfile but DRIFT to different image digests because they are deployed
# separately. A shared rebuild therefore risks losing whatever is unique to one
# of them, so each service gets a scoped overlay built on ITS OWN current digest.
#
# Usage:
#   scripts/release-backend.sh <slug> [options]
#     --services "backend scheduler queue-worker"  subset to release
#     --skip-validate   skip the check-release-* validators (not advised)
#     --skip-tests      skip the scripts/test.sh --changed gate (logged loudly to
#                       output/releases/skipped-tests.log and the manifest)
#     --allow-dirty     permit uncommitted changes under backend/
#     --dry-run         build and validate only, do not cut over
#     --rollback FILE   restore the digests recorded in a release manifest
#
# Exit codes: 0 ok · 1 preflight/usage · 2 build · 3 validation/tests · 4 cutover
# =============================================================================
set -Eeuo pipefail

REPO=/opt/carboncraft
LOCK=/run/carboncraft-mira-release.lock
MANIFEST_DIR="$REPO/output/releases"
ALL_SERVICES="backend scheduler queue-worker"
TS="$(date +%Y%m%d-%H%M%S)"

SLUG=""; SERVICES="$ALL_SERVICES"; SKIP_VALIDATE=0; SKIP_TESTS=0; ALLOW_DIRTY=0; DRY_RUN=0; ROLLBACK_FILE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --services)      SERVICES="$2"; shift 2 ;;
    --skip-validate) SKIP_VALIDATE=1; shift ;;
    --skip-tests)    SKIP_TESTS=1; shift ;;
    --allow-dirty)   ALLOW_DIRTY=1; shift ;;
    --dry-run)       DRY_RUN=1; shift ;;
    --rollback)      ROLLBACK_FILE="$2"; shift 2 ;;
    -h|--help)       sed -n '2,25p' "$0"; exit 0 ;;
    *) if [ -z "$SLUG" ]; then SLUG="$1"; shift; else echo "unknown arg: $1" >&2; exit 1; fi ;;
  esac
done

log()  { printf '\n==> %s\n' "$*"; }
ok()   { printf '    ok    %s\n' "$*"; }
warn() { printf '    warn  %s\n' "$*"; }
die()  { printf '\nFAIL  %s\n' "$*" >&2; exit "${2:-1}"; }

container_of() {
  case "$1" in
    backend)      echo carboncraft_backend ;;
    scheduler)    echo carboncraft_scheduler ;;
    queue-worker) echo carboncraft_queue_worker ;;
    *) die "unknown service: $1" ;;
  esac
}
current_digest() { docker inspect "$(container_of "$1")" --format '{{.Image}}'; }

wait_healthy() {
  local c="$1" limit="${2:-120}" waited=0 state
  while [ "$waited" -lt "$limit" ]; do
    state="$(docker inspect "$c" --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || echo missing)"
    case "$state" in
      healthy)               echo "$state"; return 0 ;;
      running)               [ "$waited" -ge 9 ] && { echo "$state"; return 0; } ;;
      unhealthy|exited|dead) echo "$state"; return 1 ;;
    esac
    sleep 3; waited=$((waited+3))
  done
  echo timeout; return 1
}

write_override() { # $1 = name of assoc array holding digests/images
  local -n MAP="$1"
  { echo "services:"
    for svc in $SERVICES; do printf '  %s:\n    image: "%s"\n' "$svc" "${MAP[$svc]}"; done
  } > "$REPO/docker-compose.release.yml"
}

dc() { ( cd "$REPO" && docker compose -f docker-compose.yml -f docker-compose.release.yml "$@" ); }

# Recreate a service deterministically. `compose up` alone can fail with
# "cannot remove container: container is running", leaving a renamed orphan and
# a STOPPED service, so stop and remove explicitly before bringing it up.
# Returns non-zero unless a genuinely NEW container is running afterwards.
recreate() {
  local svc="$1" c before_id after_id
  c="$(container_of "$svc")"
  before_id="$(docker inspect "$c" --format '{{.Id}}' 2>/dev/null || echo none)"
  dc stop "$svc"   >/dev/null 2>&1 || true
  dc rm -f "$svc"  >/dev/null 2>&1 || true
  dc up -d --no-deps --no-build "$svc" || return 1
  after_id="$(docker inspect "$c" --format '{{.Id}}' 2>/dev/null || echo none)"
  if [ "$after_id" = none ] || [ "$after_id" = "$before_id" ]; then
    warn "$svc was not actually replaced (before=${before_id:0:12} after=${after_id:0:12})"
    return 1
  fi
  return 0
}

# Remove any orphaned "<hash>_<name>" container a previous failed compose run left.
clear_orphans() {
  local n
  for n in $(docker ps -a --format '{{.Names}}' | grep -E '^[0-9a-f]{12}_carboncraft_' || true); do
    docker rm -f "$n" >/dev/null 2>&1 && warn "removed orphan container $n"
  done
}

# =============================== rollback mode ===============================
if [ -n "$ROLLBACK_FILE" ]; then
  [ -f "$ROLLBACK_FILE" ] || die "manifest not found: $ROLLBACK_FILE"
  log "ROLLBACK from $ROLLBACK_FILE"
  SERVICES="$(python3 -c "import json,sys;print(' '.join(json.load(open(sys.argv[1]))['services']))" "$ROLLBACK_FILE")"
  declare -A PREV
  for svc in $SERVICES; do
    PREV[$svc]="$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['before'][sys.argv[2]])" "$ROLLBACK_FILE" "$svc")"
    ok "$svc -> ${PREV[$svc]:0:19}"
  done
  exec 9>"$LOCK"; flock -w 300 9 || die "could not take release lock" 4
  write_override PREV
  for svc in $SERVICES; do
    recreate "$svc" || warn "$svc recreate reported an error"
    st="$(wait_healthy "$(container_of "$svc")" 180)" && ok "$svc restored ($st)" || warn "$svc after rollback: $st"
  done
  rm -f "$REPO/docker-compose.release.yml"
  ok "rollback complete"; exit 0
fi

# ================================= preflight =================================
[ -n "$SLUG" ] || die "usage: release-backend.sh <slug> [--dry-run]"
echo "$SLUG" | grep -qE '^[a-z0-9][a-z0-9-]{1,40}$' || die "slug must be lowercase alphanumeric/dashes"

log "PREFLIGHT  slug=$SLUG  services=$SERVICES"
cd "$REPO"
command -v docker >/dev/null || die "docker missing"
[ -f backend/Dockerfile ] || die "backend/Dockerfile missing"

GIT_SHA="$(git rev-parse HEAD)"; GIT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [ -n "$(git status --porcelain backend/)" ]; then
  [ "$ALLOW_DIRTY" -eq 1 ] || die "backend/ has uncommitted changes — commit first, or pass --allow-dirty"
  warn "backend/ is dirty; releasing the WORKING TREE, not ${GIT_SHA:0:12}"
fi
ok "git $GIT_BRANCH @ ${GIT_SHA:0:12}"

# ================================ test gate ==================================
# Runs the backend tests related to what changed since the live release (the
# test.sh default base) against the tree that is about to be built. New failures,
# i.e. anything not in backend/tests/KNOWN_FAILURES.txt, stop the release before
# a rollback tag or image is made. test.sh never touches the production DB.
log "TESTS  scripts/test.sh --changed (base: live release)"
TESTS_STATUS="passed"
if [ "$SKIP_TESTS" -eq 1 ]; then
  TESTS_STATUS="skipped"
  printf '\n!!! ================================================================ !!!\n' >&2
  printf '!!!  TESTS SKIPPED (--skip-tests): %s @ %s is NOT test-gated\n' "$SLUG" "${GIT_SHA:0:12}" >&2
  printf '!!! ================================================================ !!!\n\n' >&2
  mkdir -p "$MANIFEST_DIR"
  printf '%s slug=%s sha=%s user=%s tests=SKIPPED\n' "$(date -Is)" "$SLUG" "$GIT_SHA" "${SUDO_USER:-$(id -un)}" \
    >> "$MANIFEST_DIR/skipped-tests.log"
  warn "test gate skipped by flag (recorded in $MANIFEST_DIR/skipped-tests.log)"
else
  TEST_OUT="/tmp/release-tests-${TS}.out"
  if "$REPO/scripts/test.sh" --root "$REPO" --changed >"$TEST_OUT" 2>&1; then
    ok "test gate passed ($(grep -m1 -E '^selected [0-9]+ test file' "$TEST_OUT" || echo 'no related tests'); full output $TEST_OUT)"
  else
    rc=$?
    tail -30 "$TEST_OUT" >&2
    [ "$rc" -eq 1 ] && die "test gate: NEW test failures (see $TEST_OUT); fix them, or add to KNOWN_FAILURES.txt with a reason" 3
    die "test gate could not run (test.sh exit $rc, see $TEST_OUT); fix the runner or pass --skip-tests" 3
  fi
fi

declare -A BEFORE
for svc in $SERVICES; do
  BEFORE[$svc]="$(current_digest "$svc")"
  ok "$svc currently ${BEFORE[$svc]:0:19}"
done

mkdir -p "$MANIFEST_DIR"
MANIFEST="$MANIFEST_DIR/${TS}-${SLUG}.json"
# Persist pre-release digests immediately — this record IS the rollback path.
BEFORE_JSON=/tmp/release-before-${TS}.json
{ printf '{'; first=1
  for svc in $SERVICES; do [ $first -eq 1 ] || printf ','; printf '"%s":"%s"' "$svc" "${BEFORE[$svc]}"; first=0; done
  printf '}\n'; } > "$BEFORE_JSON"
ok "pre-release digests -> $BEFORE_JSON"

# ============================== rollback point ===============================
log "ROLLBACK POINT"
TAG="rollback/pre-${SLUG}-${TS}"
git tag -a "$TAG" -m "Pre-release rollback point for '$SLUG'." >/dev/null 2>&1 && ok "tagged $TAG" || warn "tag already exists"
if [ -f /root/.ghtok ]; then
  git -c credential.helper='!f(){ echo username=x-access-token; echo password=$(cat /root/.ghtok); }; f' \
      push gh "$TAG" >/dev/null 2>&1 && ok "pushed $TAG to GitHub" || warn "could not push tag (continuing)"
else
  warn "/root/.ghtok absent; rollback tag is local only"
fi

# ================================== build ====================================
log "BUILD scoped overlays (each on its own current digest)"
declare -A CANDIDATE
for svc in $SERVICES; do
  img="carboncraft-${svc}:rel-${TS}-${SLUG}"
  # BuildKit cannot use a bare "FROM sha256:...", so give the current digest a
  # local tag first. That tag also survives as a named rollback image.
  base="carboncraft-${svc}:base-${TS}-${SLUG}"
  docker tag "${BEFORE[$svc]}" "$base" || die "could not tag base image for $svc" 2
  df="$(mktemp /tmp/overlay-XXXXXX.Dockerfile)"
  cat > "$df" <<DOCKER
FROM ${base}
USER root
COPY --chown=appuser:appgroup app /app/app
COPY --chown=appuser:appgroup scripts /app/scripts
COPY --chown=appuser:appgroup alembic /app/alembic
COPY --chown=appuser:appgroup alembic.ini /app/alembic.ini
USER appuser
DOCKER
  docker build -q -f "$df" -t "$img" "$REPO/backend" >/dev/null || { rm -f "$df"; die "build failed for $svc" 2; }
  rm -f "$df"
  CANDIDATE[$svc]="$img"
  ok "$svc -> $img"
done

# ================================= validate ==================================
log "VALIDATE"
# Import smoke test catches syntax/import errors before any cutover. Dummy
# values only satisfy config validation; no real credential enters this
# throwaway container, and it never reaches the network.
for svc in $SERVICES; do
  if docker run --rm --network none \
      -e ENVIRONMENT=development \
      -e DATABASE_URL="postgresql+asyncpg://u:p@127.0.0.1:5432/d" \
      -e SECRET_KEY="smoketest-not-a-real-key-0123456789abcdef" \
      -e REDIS_URL="redis://127.0.0.1:6379/0" \
      --entrypoint python "${CANDIDATE[$svc]}" \
      -c 'import app.main, app.queue.worker, app.scheduler_runner' >"/tmp/smoke-$svc.out" 2>&1; then
    ok "$svc imports cleanly"
  else
    tail -15 "/tmp/smoke-$svc.out" >&2
    die "$svc failed the import smoke test (see /tmp/smoke-$svc.out)" 3
  fi
done

FIRST_SVC="$(echo $SERVICES | awk '{print $1}')"
BACKEND_CANDIDATE="${CANDIDATE[backend]:-${CANDIDATE[$FIRST_SVC]}}"
if [ "$SKIP_VALIDATE" -eq 0 ]; then
  for v in check-release-schema check-release-checkout check-release-whatsapp-inbox check-release-post-payment; do
    [ -f "scripts/$v.py" ] || { warn "$v.py absent"; continue; }
    if python3 "scripts/$v.py" "$BACKEND_CANDIDATE" >"/tmp/$v.out" 2>&1; then
      ok "$v passed"
    else
      tail -15 "/tmp/$v.out" >&2
      die "$v FAILED against $BACKEND_CANDIDATE (see /tmp/$v.out)" 3
    fi
  done
else
  warn "validators skipped by flag"
fi

if [ "$DRY_RUN" -eq 1 ]; then
  log "DRY RUN — built and validated, not cutting over"
  for svc in $SERVICES; do echo "    $svc candidate: ${CANDIDATE[$svc]}"; done
  exit 0
fi

# ================================== cutover ==================================
log "CUTOVER (holding $LOCK)"
exec 9>"$LOCK"; flock -w 600 9 || die "could not take release lock within 600s" 4
clear_orphans
write_override CANDIDATE

FAILED=""
for svc in $SERVICES; do
  log "recreating $svc"
  recreate "$svc" || { FAILED="$svc"; break; }
  st="$(wait_healthy "$(container_of "$svc")" 180)" || { warn "$svc reported $st"; FAILED="$svc"; break; }
  ok "$svc $st"
done

# =================================== verify ==================================
if [ -z "$FAILED" ]; then
  log "VERIFY deployed code matches the repo"
  # Compare PER FILE, not whole-tree. An overlay COPY adds and overwrites but
  # never deletes, so a container legitimately retains .py files that have since
  # been removed from the repo. What must hold is: every file in the repo is
  # present in the container with an identical hash. Extra files are reported,
  # not treated as failure.
  ( cd "$REPO/backend" && find app -name '*.py' -type f -exec sha256sum {} + ) \
    | awk '{print $2" "$1}' | sort > /tmp/rel-repo-hashes.txt
  for svc in $SERVICES; do
    c="$(container_of "$svc")"
    docker exec "$c" sh -c "cd /app && find app -name '*.py' -type f -exec sha256sum {} +" 2>/dev/null \
      | awk '{print $2" "$1}' | sort > /tmp/rel-cont-hashes.txt
    if [ ! -s /tmp/rel-cont-hashes.txt ]; then warn "$svc: could not list code"; FAILED="$svc"; continue; fi
    differing="$(join -j1 /tmp/rel-repo-hashes.txt /tmp/rel-cont-hashes.txt | awk '$2!=$3' | wc -l)"
    absent="$(join -v1 -j1 /tmp/rel-repo-hashes.txt /tmp/rel-cont-hashes.txt | wc -l)"
    stale="$(join -v2 -j1 /tmp/rel-repo-hashes.txt /tmp/rel-cont-hashes.txt | wc -l)"
    if [ "$differing" -eq 0 ] && [ "$absent" -eq 0 ]; then
      ok "$svc: all $(wc -l < /tmp/rel-repo-hashes.txt) repo files deployed byte-identical$([ "$stale" -gt 0 ] && printf ' (%s stale file(s) retained from base image)' "$stale")"
    else
      warn "$svc: $differing file(s) differ, $absent missing"
      join -j1 /tmp/rel-repo-hashes.txt /tmp/rel-cont-hashes.txt | awk '$2!=$3{print "        differs: "$1}' | head -8 >&2
      join -v1 -j1 /tmp/rel-repo-hashes.txt /tmp/rel-cont-hashes.txt | awk '{print "        missing: "$1}' | head -8 >&2
      FAILED="$svc"
    fi
  done
  # Docker healthchecks are necessary but not sufficient — prove the API answers.
  if echo "$SERVICES" | grep -qw backend; then
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8001/health || echo 000)"
    if [ "$code" = "200" ]; then ok "backend /health responds 200"
    else warn "backend /health returned $code"; FAILED="backend"; fi
  fi
fi

# ============================= automatic rollback ============================
if [ -n "$FAILED" ]; then
  warn "release failed at $FAILED — rolling back automatically"
  clear_orphans
  write_override BEFORE
  for svc in $SERVICES; do
    recreate "$svc" || warn "rollback of $svc reported an error"
    st="$(wait_healthy "$(container_of "$svc")" 180)" && ok "$svc restored ($st)" || warn "$svc after rollback: $st"
  done
  rm -f "$REPO/docker-compose.release.yml"
  # Never exit claiming a clean rollback without proving the API is back up.
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8001/health || echo 000)"
  if [ "$code" = "200" ]; then ok "post-rollback /health 200 — production is serving"
  else printf '\n!!! ROLLBACK DID NOT RESTORE SERVICE (/health=%s) — MANUAL ACTION REQUIRED !!!\n' "$code" >&2; fi
  die "release aborted and rolled back (failing service: $FAILED)" 4
fi

# ================================== manifest =================================
rm -f "$REPO/docker-compose.release.yml"
python3 - "$MANIFEST" "$SLUG" "$GIT_SHA" "$GIT_BRANCH" "$SERVICES" "$BEFORE_JSON" "$TESTS_STATUS" <<'PY'
import json, sys, datetime, subprocess
manifest, slug, sha, branch, services, before_json, tests = sys.argv[1:8]
svcs = services.split()
cmap = {'backend':'carboncraft_backend','scheduler':'carboncraft_scheduler','queue-worker':'carboncraft_queue_worker'}
def dig(c): return subprocess.check_output(['docker','inspect',c,'--format','{{.Image}}'],text=True).strip()
json.dump({'slug': slug,
           'released_at': datetime.datetime.now().isoformat(timespec='seconds'),
           'git_sha': sha, 'git_branch': branch, 'services': svcs, 'tests': tests,
           'before': json.load(open(before_json)),
           'after': {s: dig(cmap[s]) for s in svcs}},
          open(manifest, 'w'), indent=2)
PY
ok "manifest $MANIFEST"
log "RELEASE COMPLETE — slug=$SLUG"
echo "    rollback:  scripts/release-backend.sh --rollback $MANIFEST"
echo "    git tag:   $TAG"
