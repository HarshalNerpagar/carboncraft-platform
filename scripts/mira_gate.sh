#!/usr/bin/env bash
# Mira replay gate (scripts/mira_gate.py) against a checkout's own prompt code. Sends nothing.
#
#   scripts/mira_gate.sh --set /var/lib/carboncraft-gate/sets/2026-11-23 --out /var/lib/carboncraft-gate/runs/NAME \
#       [--root CHECKOUT] [--runner fake|codex] [--codex-home DIR] [--allow-production-account] [--dry-run]
#       [-- extra mira_gate.py args, e.g. --only m001,m002 --cfg JSON --concurrency 2 --quota-stop 95]
#
# fake  (default): one backend-image container, --network none, assemble + fixture/live outputs + checks.
# codex: 1) assemble in the image (no network)  2) run on the host as carboncraft-pilot with the checkout's
#        customer-pilot/worker.py and the given CODEX_HOME  3) check in the image. The live worker's own home only
#        with --allow-production-account (founder ruling 2026-11-23), in place, as carboncraft-pilot; never copy auth.json.
# Mounts: CHECKOUT/backend at /src (read-only), CHECKOUT/scripts at /scripts (read-only), the uploads volume at
# /src/uploads (read-only, for the moments' pictures), the set at /set (read-only), OUT at /out.
# Extra args after -- go to every mira_gate.py step, e.g. -- --cfg '{"lessons":{"base_brain":true}}' --strict
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"; RUNNER=fake; SET=""; OUT=""; CODEX_HOME_DIR=""; DRY=0; PROD=(); EXTRA=()
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT="$2"; shift 2 ;;
    --set) SET="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --runner) RUNNER="$2"; shift 2 ;;
    --codex-home) CODEX_HOME_DIR="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    --allow-production-account) PROD=(--allow-production-account); shift ;;
    --) shift; EXTRA=("$@"); break ;;
    -h|--help) sed -n 2,14p "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown option $1 (see --help)" >&2; exit 2 ;;
  esac
done
[ -n "$SET" ] && [ -n "$OUT" ] || { echo "--set and --out are required" >&2; exit 2; }
[ -f "$SET/moments.jsonl" ] || { echo "$SET/moments.jsonl not found" >&2; exit 2; }
ROOT="$(cd "$ROOT" && pwd)"; SET="$(cd "$SET" && pwd)"
mkdir -p "$OUT" && OUT="$(cd "$OUT" && pwd)"
mkdir -p "$ROOT/backend/uploads"   # mount point for the read-only uploads volume (gitignored, like scripts/test.sh)
IMG="$(docker inspect carboncraft_backend --format '{{.Image}}')"
UPLOADS="$(docker volume inspect carboncraft_uploads --format '{{.Mountpoint}}')"
SHA="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"

in_image() {
  local cmd=(docker run --rm --user root --network none
    -v "$ROOT/backend":/src:ro -v "$ROOT/scripts":/scripts:ro -v "$UPLOADS":/src/uploads:ro
    -v "$SET":/set:ro -v "$OUT":/out -w /src
    -e PYTHONPATH=/src:/scripts -e PYTHONDONTWRITEBYTECODE=1 -e ENVIRONMENT=development
    -e DATABASE_URL="postgresql+asyncpg://nobody:nobody@127.0.0.1:5432/gate_unused"
    -e SECRET_KEY="testing-not-a-real-key-0123456789abcdef" -e REDIS_URL="redis://127.0.0.1:6379/15"
    -e GATE_SHA="$SHA" -e GATE_ROOT="$ROOT" --entrypoint python "$IMG" /scripts/mira_gate.py "$@")
  if [ "$DRY" = 1 ]; then printf '%q ' "${cmd[@]}"; echo; else "${cmd[@]}"; fi
}

case "$RUNNER" in
  fake)
    in_image all --set /set --out /out --runner fake "${EXTRA[@]}" ;;
  codex)
    [ -n "$CODEX_HOME_DIR" ] || { echo "--codex-home DIR is required (a dedicated account, never production)" >&2; exit 2; }
    case "$(readlink -f "$CODEX_HOME_DIR")" in
      /var/lib/carboncraft-pilot/.codex) [ ${#PROD[@]} -gt 0 ] || { echo "refusing the production Codex account (needs --allow-production-account)" >&2; exit 2; } ;;
    esac
    for path in "$OUT" "$(readlink -f "$CODEX_HOME_DIR")"; do  # the host step runs as carboncraft-pilot
      case "$path" in /var/lib/carboncraft-gate|/var/lib/carboncraft-gate/*)
        echo "$path is under the root-only /var/lib/carboncraft-gate; use a directory carboncraft-pilot can reach" >&2; exit 2 ;;
      esac
    done
    in_image assemble --set /set --out /out "${EXTRA[@]}" || true   # assembly errors are reported by check
    RUN=(runuser -u carboncraft-pilot -- env PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/scripts/mira_gate.py" run
         --jobs "$OUT/jobs.jsonl" --out "$OUT" --runner codex --codex-home "$CODEX_HOME_DIR" --root "$ROOT"
         "${PROD[@]}" "${EXTRA[@]}")
    if [ "$DRY" = 1 ]; then echo "chown -R carboncraft-pilot $OUT"; printf '%q ' "${RUN[@]}"; echo
    else chown -R carboncraft-pilot "$OUT"; "${RUN[@]}"; fi
    in_image check --jobs /out/jobs.jsonl --results /out/results.jsonl --out /out "${EXTRA[@]}" ;;
  *) echo "--runner must be fake or codex" >&2; exit 2 ;;
esac
