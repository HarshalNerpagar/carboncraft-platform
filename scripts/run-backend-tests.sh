#!/usr/bin/env bash
# Run backend tests from the repo tree against the running image's dependencies.
# Prefer scripts/test.sh (parallel, private databases, --changed, known failures); this one shares one DB and is serial.
#
# Repo code is imported (not the baked image code), so this validates edits
# before a release. Postgres-backed pilot tests need a disposable database whose
# name ends in _customer_pilot_test; they skip otherwise. Never points at prod.
set -uo pipefail
IMG="$(docker inspect carboncraft_backend --format '{{.Image}}')"
DB="${TEST_DB:-mira_customer_pilot_test}"
case "$DB" in
  carboncraft_db|postgres) echo "refusing to run tests against $DB" >&2; exit 2 ;;
esac
ARGS=("$@"); [ ${#ARGS[@]} -eq 0 ] && ARGS=(tests)
exec docker run --rm --user root --network carboncraft_network \
  -v /opt/carboncraft/backend:/src:ro -w /src \
  -e PYTHONPATH=/src:/src/tests \
  -e ENVIRONMENT=development \
  -e DATABASE_URL="postgresql+asyncpg://carboncraft:${POSTGRES_PASSWORD:-}@carboncraft_postgres:5432/${DB}" \
  -e SECRET_KEY="testing-not-a-real-key-0123456789abcdef" \
  -e REDIS_URL="redis://carboncraft_redis:6379/15" \
  --entrypoint python "$IMG" -m pytest -p no:cacheprovider -q "${ARGS[@]}"
