#!/usr/bin/env bash
# Run one of the replay helpers inside the backend image against the worktree's backend code.
#
#   scripts/mira_replay_in_image.sh scripts/mira_replay_build.py --moments /in/moments.jsonl --out /out
#
# Mounts: this worktree's backend at /src (read-only), $REPLAY_IN at /in (read-only), $REPLAY_OUT at /out.
# No network and no database: the helpers only import the prompt code. Same image and env as
# scripts/run-backend-tests.sh, but --network none, so nothing can reach production or send.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMG="$(docker inspect carboncraft_backend --format '{{.Image}}')"
IN="${REPLAY_IN:?set REPLAY_IN to the moments directory}"; OUT="${REPLAY_OUT:?set REPLAY_OUT to the output directory}"
SCRIPT="$1"; shift
exec docker run --rm --user root --network none \
  -v "$ROOT/backend":/src:ro -v "$ROOT/scripts":/scripts:ro -v "$IN":/in:ro -v "$OUT":/out \
  -w /src -e PYTHONPATH=/src:/scripts -e ENVIRONMENT=development \
  -e DATABASE_URL="postgresql+asyncpg://nobody:nobody@127.0.0.1:5432/replay_unused" \
  -e SECRET_KEY="testing-not-a-real-key-0123456789abcdef" -e REDIS_URL="redis://127.0.0.1:6379/15" \
  --entrypoint python "$IMG" "/scripts/$(basename "$SCRIPT")" "$@"
