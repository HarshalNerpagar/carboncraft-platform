#!/usr/bin/env bash
# Fast, isolated backend test runner.  Read backend/tests/README.md.
#
#   scripts/test.sh --changed [BASE]    tests related to what you changed (default base: live release)
#   scripts/test.sh tests/a.py tests/b.py   explicit files
#   scripts/test.sh --all               everything
#   options: --root PATH (worktree to test; default git toplevel of cwd)   -j N (workers, max 4)
#            --list (print selection, do not run)   --keep (keep DBs and logs)   -v (show tracebacks of new failures)
#            -- <extra pytest args>
#
# Runs pytest inside the running backend image (never changed) with THIS tree mounted read-only.
# Every run creates its own throwaway databases <run-id>_w<N>_<profile> and drops them on exit, so concurrent
# sessions never share state. Never touches the production database.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE=""; BASE=""; ROOT=""; JOBS=4; LIST=0; KEEP=0; VERBOSE=0; FILES=(); EXTRA=()
while [ $# -gt 0 ]; do
  case "$1" in
    --changed) MODE=changed; shift
               if [ $# -gt 0 ] && [[ "$1" != -* ]] && [[ "$1" != *.py ]] && git rev-parse -q --verify "$1^{commit}" >/dev/null 2>&1; then BASE="$1"; shift; fi ;;
    --all) MODE=all; shift ;;
    --root) ROOT="$2"; shift 2 ;;
    -j|--jobs) JOBS="$2"; shift 2 ;;
    --list) LIST=1; shift ;;
    --keep) KEEP=1; shift ;;
    -v|--verbose) VERBOSE=1; shift ;;
    --) shift; EXTRA=("$@"); break ;;
    -h|--help) sed -n 2,14p "${BASH_SOURCE[0]}"; exit 0 ;;
    -*) echo "unknown option $1 (see --help)" >&2; exit 2 ;;
    *) MODE=${MODE:-files}; FILES+=("$1"); shift ;;
  esac
done
[ -z "$MODE" ] && { echo "usage: scripts/test.sh --changed [BASE] | --all | FILE... (see --help)" >&2; exit 2; }
[ "$JOBS" -gt 4 ] && JOBS=4
[ "$JOBS" -lt 1 ] && JOBS=1

[ -z "$ROOT" ] && ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"
[ -z "$ROOT" ] && { echo "run inside a checkout or pass --root PATH" >&2; exit 2; }
ROOT="$(cd "$ROOT" && pwd)"
[ -d "$ROOT/backend/tests" ] || { echo "$ROOT has no backend/tests" >&2; exit 2; }

# ---- credentials: read one variable from the main checkout's .env, never print it
COMMON="$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"
ENVFILE=""
for c in "$ROOT/.env" "$(dirname "${COMMON:-/nonexistent}")/.env" /opt/carboncraft/.env; do [ -f "$c" ] && { ENVFILE="$c"; break; }; done
[ -z "$ENVFILE" ] && { echo "no .env found for the database password" >&2; exit 2; }
POSTGRES_PASSWORD="$(grep -m1 '^POSTGRES_PASSWORD=' "$ENVFILE" | cut -d= -f2- | tr -d '"'"'"'\r')"
export POSTGRES_PASSWORD
PG="docker exec carboncraft_postgres psql -U carboncraft -d postgres -qAt"

# ---- selection
SEL=$(mktemp)
case "$MODE" in
  changed) python3 "$HERE/test_tools.py" select --root "$ROOT" ${BASE:+--base "$BASE"} >"$SEL" || exit 2 ;;
  all)     (cd "$ROOT/backend" && find tests -name 'test_*.py' | sort) | python3 -c "
import sys,json; f=[l.strip() for l in sys.stdin if l.strip()]; print(json.dumps({'files':f,'reasons':{x:['--all'] for x in f},'notes':[],'all':True}))" >"$SEL" ;;
  files)   for i in "${!FILES[@]}"; do f="${FILES[$i]#backend/}"; f="${f#./}"; f="${f%/}"
             if [ -d "$ROOT/backend/$f" ]; then FILES[$i]="$(cd "$ROOT/backend" && find "$f" -name 'test_*.py' | sort)"; else FILES[$i]="$f"; fi
           done
           printf '%s\n' "${FILES[@]}" | python3 -c "
import sys,json; f=[l.strip() for l in sys.stdin if l.strip()]; print(json.dumps({'files':f,'reasons':{x:['explicit'] for x in f},'notes':[],'all':False}))" >"$SEL" ;;
esac
mapfile -t TESTS < <(python3 -c "import json,sys; print('\n'.join(json.load(open(sys.argv[1]))['files']))" "$SEL")
python3 - "$SEL" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for n in d["notes"]:
    print("  " + n)
files = d["files"]
print("selected %d test file(s)%s" % (len(files), " (everything)" if d.get("all") and len(files) > 100 else ""))
if len(files) <= 40:
    for f in files:
        print("  %-62s %s" % (f, d["reasons"][f][0][:110]))
else:
    for f in files[:6]:
        print("  %-62s %s" % (f, d["reasons"][f][0][:110]))
    print("  ... %d more (use --list for all)" % (len(files) - 6))
PY
[ ${#TESTS[@]} -eq 0 ] && { echo "nothing to run: no backend test relates to this change (use --all to be sure)"; exit 0; }
for t in "${TESTS[@]}"; do [ -f "$ROOT/backend/$t" ] || { echo "no such test file: $t" >&2; exit 2; }; done
if [ $LIST -eq 1 ]; then python3 -c "
import json,sys; d=json.load(open(sys.argv[1]))
for f in d['files']: print(f, '|', '; '.join(d['reasons'][f])[:200])" "$SEL"; rm -f "$SEL"; exit 0; fi

# ---- run directory, ids
RUN_ID="t$(date +%m%d%H%M%S)$(printf '%04d' $((RANDOM % 10000)))"
OUT="/tmp/cc-test-$RUN_ID"; mkdir -p "$OUT"; chmod 777 "$OUT"
DURATIONS="${CC_TEST_DURATIONS:-/var/tmp/carboncraft-test-durations.json}"
IMG="$(docker inspect carboncraft_backend --format '{{.Image}}')" || { echo "backend container not found" >&2; exit 2; }
mkdir -p "$ROOT/backend/uploads"       # app.main mounts ./uploads at import; gitignored, empty is fine

python3 "$HERE/test_tools.py" plan --root "$ROOT" --workers "$JOBS" --durations "$DURATIONS" --run-id "$RUN_ID" "${TESTS[@]}" >"$OUT/plan.json" || exit 2
mapfile -t DBS < <(python3 -c "
import json,sys
for w in json.load(open(sys.argv[1])):
    for g in w['groups']: print(g['db'])" "$OUT/plan.json")
NW=$(python3 -c "import json,sys; print(len(json.load(open(sys.argv[1]))))" "$OUT/plan.json")

cleanup() {
  trap - EXIT INT TERM
  docker ps -q --filter "name=cc-test-$RUN_ID" | xargs -r docker kill >/dev/null 2>&1
  if [ $KEEP -eq 0 ]; then
    for db in "${DBS[@]:-}"; do [ -n "$db" ] && $PG -c "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)" >/dev/null 2>&1; done
    rm -rf "$OUT"
  fi
  rm -f "$SEL"
}
trap cleanup EXIT INT TERM
trap 'exit 130' INT TERM

for db in "${DBS[@]}"; do
  case "$db" in carboncraft_db|postgres) echo "refusing $db" >&2; exit 2 ;; esac
  $PG -c "CREATE DATABASE \"$db\"" -c "ALTER DATABASE \"$db\" SET synchronous_commit = off" >/dev/null \
    || { echo "could not create $db" >&2; exit 2; }     # synchronous_commit is set on this throwaway DB only, never server-wide
done

echo "run $RUN_ID: $NW worker(s), databases: ${#DBS[@]}"
START=$(date +%s)
MODE_ISO="${CC_TEST_ISOLATION:-group}"       # group = one pytest process per worker/DB; file = one per file
pids=()
for ((w = 1; w <= NW; w++)); do
  { nice -n 10 docker run --rm --name "cc-test-$RUN_ID-w$w" --user root --network carboncraft_network \
    --memory 3g --cpus 1.5 --cpu-shares 128 \
    -v "$ROOT:/repo:ro" -v "$HERE:/tools:ro" -v "$OUT:/out" --tmpfs /repo/backend/uploads:rw,size=256m -w /repo/backend \
    -e RAZORPAY_KEY_ID=rzp_test_notreal -e RAZORPAY_KEY_SECRET=notreal-secret -e RAZORPAY_WEBHOOK_SECRET=notreal-webhook \
    -e PYTHONPATH=/repo/backend:/repo/backend/tests -e PYTHONDONTWRITEBYTECODE=1 -e ENVIRONMENT=development \
    -e POSTGRES_PASSWORD -e SECRET_KEY="testing-not-a-real-key-0123456789abcdef" \
    -e REDIS_URL="redis://carboncraft_redis:6379/15" ${CC_TEST_TIMEOUT:+-e CC_TEST_TIMEOUT} \
    --entrypoint python "$IMG" /tools/test_worker.py --plan /out/plan.json --worker "$w" --isolation "$MODE_ISO" \
      -- "${EXTRA[@]}" >"$OUT/w$w.log" 2>&1; date +%s >"$OUT/w$w.end"; } &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
ELAPSED=$(( $(date +%s) - START ))
ENDS=""; for ((w = 1; w <= NW; w++)); do [ -f "$OUT/w$w.end" ] && ENDS="$ENDS $(( $(cat "$OUT/w$w.end") - START ))s"; done

python3 "$HERE/test_tools.py" report --out "$OUT" --known "$ROOT/backend/tests/KNOWN_FAILURES.txt" --elapsed "$ELAPSED" \
  --info "$NW workers finished after${ENDS}, run $RUN_ID" --durations "$DURATIONS" $([ $VERBOSE -eq 1 ] && echo --verbose) "${TESTS[@]}"
RC=$?
for ((w = 1; w <= NW; w++)); do
  grep -qE "Traceback|crashed|Killed" "$OUT/w$w.log" 2>/dev/null && ! ls "$OUT"/w${w}_*.xml >/dev/null 2>&1 && \
    { echo "worker $w produced no results; log tail:"; tail -15 "$OUT/w$w.log" | sed "s/${POSTGRES_PASSWORD//\//\\/}/***/g"; }
done
[ $KEEP -eq 1 ] && echo "kept: $OUT (databases: ${DBS[*]})"
exit $RC
