#!/usr/bin/env bash
# Run each backend test file in its own process; the suite's shared event-loop
# fixture makes a single-process run report ~1,100 false failures.
# Usage: perfile.sh <backend-dir> <out.tsv>
set -uo pipefail
SRC="$1"; OUT="$2"
IMG="$(docker inspect carboncraft_backend --format '{{.Image}}')"
set -a; . /opt/carboncraft/.env; set +a
: > "$OUT"
cd "$SRC"
for f in $(find tests -name 'test_*.py' | sort); do
  case "$f" in tests/test_credit_assignment.py|tests/test_teacher_ai.py|tests/integration/test_learning_flow.py) continue;; esac
  line="$(docker run --rm --user root --network carboncraft_network -v "$SRC":/src -w /src \
    -e PYTHONPATH=/src:/src/tests -e ENVIRONMENT=development \
    -e DATABASE_URL="postgresql+asyncpg://carboncraft:${POSTGRES_PASSWORD}@carboncraft_postgres:5432/mira_customer_pilot_test" \
    -e SECRET_KEY="testing-not-a-real-key-0123456789abcdef" -e REDIS_URL="redis://carboncraft_redis:6379/15" \
    --entrypoint python "$IMG" -m pytest -p no:cacheprovider -q "$f" 2>&1 | grep -E '(passed|failed|error|skipped|no tests ran)' | tail -1)"
  printf '%s\t%s\n' "$f" "${line:-NO SUMMARY}" >> "$OUT"
done
echo DONE >> "$OUT"
