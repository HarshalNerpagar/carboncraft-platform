# Operational task execution and release compatibility

## Verified failure

The new combined order/receipt workflow attempted to save `orders.card_type = nfc`. The application enum has supported that value, but the production PostgreSQL enum had eight values without `nfc`; no migration ever added it. The transaction failed before receipt creation and rolled back. The reported customer had no new order, payment or notification from the failed attempt.

Separately, the screenshot matches the older dashboard renderer's fallback: any unknown operation was displayed as “Send card-details form.” The server accepted requests without evidence that the client had shown the full commercial review. Receipt inputs were validated after attempting order creation, so that older interface reached the enum error before the missing receipt attestation/reference check.

The prior release's fresh metadata-created database already contained `nfc`. Its read-only live preview did not insert an order. Both checks passed without testing the real database upgrade path. This was a release-validation gap, not a model reasoning failure.

## Changes

- Add migration `pilot_operations_nfc_001`, following the actual production revision `pilot_handback_001`. It adds the missing value without rewriting orders. Commit migration before using the value, as required by [PostgreSQL](https://www.postgresql.org/docs/15/sql-altertype.html).
- Check every mapped native enum column and its accepted values against the target database. Run the check from the exact release image before deployment and again during API startup. `scripts/check-release-schema.py IMAGE` is the read-only release preflight. Missing schema changes are release errors, never customer product substitutions.
- Version the task review contract. Older clients receive a visible reload explanation instead of a misleading executable card. Execution requires the current contract and a token bound to the saved entry, proposed operation and complete preview. Missing or changed reviews fail before mutation. This does not add another confirmation step.
- Explicitly handle unsupported/malformed task reviews. Never label an unknown operation as a details form. Reset receipt confirmation and reference when the review changes.
- Validate receipt attestation/reference before any order write or order-number allocation. Keep exact-money, authorization, existing-order checks, duplicate-receipt prevention, atomic audit and notification recovery.
- On an uncertain server response, tell staff to check the saved action status instead of blindly retrying. Show explicit reload guidance for version changes; don't automatically reload and discard unsaved input.

## Verification and release

The targeted contract/upgrade tests reproduce the old PostgreSQL type, its failed NFC insert, the additive migration (including repeat application), and all nine card types. HTTP tests exercise missing/unknown client versions, missing/incorrect/cross-entry/changed review tokens, missing receipt inputs before mutation, actual combined workflow execution, repeated approval and preserved human ownership.

Source validation: 129 PostgreSQL tests passed; 126 desktop/mobile browser checks passed; TypeScript and production build passed. The exact release backend was then tested against a **schema-only copy of the actual production database**, with synthetic customers and providers. Preflight detected the missing NFC value before migration; real Alembic upgrade succeeded; preflight and all 129 tests passed afterwards. No production customer data was copied into the test database.

Before deployment, validate the exact dashboard image, run live preflight, apply the tested migration, rerun preflight, and replace only API/dashboard. Production verification must confirm the actual reported task renders its combined action and receipt controls, version mismatches hide the old action card, services are healthy, and customer order/payment/ownership state is unchanged by verification. Customer notification providers are mocked or blocked in tests; provider delivery is not claimed from these tests.

Rollback checkpoint `3da079b`. Restore previous API/dashboard images together if necessary. Leave the additive enum value in place; the previous Python enum already accepts it. Never restore the whole database over new customer work or remove the enum value from existing orders. Private schema snapshots, image manifests, browser evidence and migration logs are under ignored `output/customer-support-pilot/operations-repair-2026-10-04/`.

Production rollout completed and verified **4 October 2026, 22:09 IST**, code `0a3ccc2`. Exact dashboard image passed all 126 browser checks. Live schema preflight failed on the known missing `nfc` before migration and passed after; API startup then passed the same check. Both containers are healthy, both host Mira workers remain active, all six backend file hashes and 22 dashboard asset hashes match. Live desktop/mobile checks confirmed the actual saved combined workflow, receipt controls and safe legacy-client response with zero page errors. Customer orders, payments and ownership were not changed by verification; no HTTP 500 or enum failure observed after deployment during verification. The failed task is preserved for its single admin review, not automatically replayed.
