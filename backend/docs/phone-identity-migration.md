# International customer phone identities

Incident: 2026-09-17. Incoming WhatsApp sender `6591919195` was stored unchanged,
then interpreted as an Indian local number and sent to `916591919195`. The mixed
storage convention could not distinguish ten-digit international identities from
Indian national numbers. The audit identified 13 affected contacts (Singapore,
Norway, Maldives), with no mixed identities or duplicate migration targets.

## Contract

- `customers.phone`: canonical `+` plus 7–15 international ASCII digits, or NULL
  for customers without a phone. PostgreSQL checks this and retains uniqueness.
- `normalize_whatsapp_id`: provider `from` / `wa_id` is already international;
  preserve every digit. Never apply a default country or suffix matching.
- `normalize_phone_for_db`: HUMAN input boundary only. Explicit `+` / `00`
  preserves country; Indian national input defaults to India. Legacy unprefixed
  international input longer than ten digits remains supported for API clients.
  Humans entering short international numbers must include the country prefix.
- `to_wa_send_number`: only canonical stored input; validates and removes `+`.
  Legacy ambiguous storage fails closed. Low-level WhatsApp transport accepts
  international API digits or canonical `+` format, never guesses a country.
- Display and customer matching use the full identity. Domestic courier fields
  are separate from the customer's WhatsApp identity.

Metadata/length alone cannot determine whether `6591919195` is a Singapore
identity or an Indian national input. Keep provenance at the boundary. Do not
introduce prefix heuristics to choose between them.

## Rollout

1. Preserve the pre-fix Git baseline (`9a656ee`) and running image IDs/tags.
2. Take a private PostgreSQL custom-format dump and verify its archive listing.
3. Run `python scripts/audit_phone_identities.py --backup /backup/phone-evidence-before.json`.
   This is read-only. Review `misrouted_count`, unresolved evidence, and collisions.
4. Run regression tests with mocked sends and migration tests against an isolated
   PostgreSQL container. Build the backend and dashboard images before stopping services.
5. Stop all three writers: backend, queue-worker, scheduler. Incoming WhatsApp
   webhook requests during downtime receive an error and are eligible for Meta retry;
   queued jobs remain in Redis. Keep this cutover brief.
6. Run `python -m alembic upgrade head` using the new backend image. It locks the customers
   table, derives identities from every inbound message, rejects conflicting or
   unrecognized evidence, updates in place, widens phone storage, and adds the
   constraint in one transaction. No customers are merged or messages replayed.
7. Start backend, queue-worker, scheduler on the new code and recreate dashboard.
   Audit again (zero planned updates), check health/logs, and read the actual CRM
   serialization and outbound conversion for repaired contacts.

Wamid decoding is used only to recover historical identities under strict format
checks. It is not the runtime identity contract; new traffic uses webhook `from`.
For legacy customers without inbound evidence, the migration preserves the old
storage meaning rather than inventing evidence. NULL Instagram identities stay NULL.

Historical failed messages retain their real failed status; the old misleading
131026 explanation is relabeled without changing delivery timestamps. Fixing an address does
not deliver them retroactively. Resend only deliberately; do not replay greetings,
payment messages, or agent replies automatically.

## Rollback

Code alone is not a sufficient rollback after changing stored identity format.
Do not run older workers against the migrated database. `alembic downgrade`
intentionally refuses to silently restore ambiguous identities.

Before production cutover the previous running images are tagged:
`carboncraft-{backend,queue-worker,scheduler,dashboard}:before-phone-identity-20260917`.
Private backups reside under `/opt/carboncraft/backups/phone-identity-20260917/`.

If migration fails, its transaction rolls back; restart the preserved old images.
If a post-migration rollback is required, stop writers and take a new backup first.
Prefer a forward repair. To restore the prior format, restore each existing
customer's original phone by ID from the evidence backup in a transaction after
dropping `ck_customers_phone_international`, and review any customers created after
cutover separately. Restore the original varchar width and Alembic revision only
when all rows fit the old format. Restore the previous image tags together. A full
pre-cutover database restore is a last resort because it discards newer activity.
Never merge colliding customers or replay sends as part of rollback.

## Validation

Unit/flow suite: `python -m unittest tests.test_phone_identity
 tests.test_greeting_sequence tests.test_whatsapp_welcome tests.test_greeting_single_attempt
 tests.test_outbound_brand_routing tests.test_order_confirmation_template tests.test_order_card_details`

Database suite: `tests.test_phone_migration_postgres` requires an explicit
`PHONE_MIGRATION_TEST_URL` pointing to `carboncraft_phone_identity_test_db`; it
refuses other hosts and rolls back fixtures. Tests cover in-place migration,
identity conflicts, maximum length, nullable phones, and constraint enforcement.

Pre-deployment validation on 2026-09-17: 116 unit/flow/database checks passed;
14 optional Redis integration cases were skipped because no disposable Redis
socket was configured. Backend image and dashboard TypeScript/Vite builds passed.

## Production result

Deployed 2026-09-17 at approximately 07:04 UTC (12:34 IST), application commit
`0819bab`. Baseline rollback commit: `9a656ee`. The fresh cutover audit covered
21,391 phone-bearing contacts; all were normalized, including the 13 previously
misrouted contacts. The 8,544 customers without phones were preserved. No identity
conflicts were found. Post-deployment audit: zero planned updates and zero
misrouted identities. The migration also corrected 25 misleading failure labels
without altering delivery status/timestamps.

The actual CRM conversation serializer now returns Varun's phone as `+6591919195`;
outbound conversion produces `6591919195`. His existing conversation ID and
message history were preserved. No test messages were sent to customers. Delivery
of a new reply still requires an actual send and its WhatsApp delivery receipt.

Backend, queue-worker, and scheduler run the same image:
`sha256:ca8efd9e9921fb4483d47396517f5f5f79f48dec52089073905cb91d714928b1`.
All four redeployed services, including the dashboard, passed health checks.
No application errors appeared in the initial post-deployment log inspection.

Backups (private, excluded from Git):
- `database-before.dump`: full PostgreSQL custom-format backup; archive listing verified.
- `phone-evidence-before.json`: first read-only identity audit.
- `phone-evidence-cutover.json`: exact identity evidence after writers stopped;
  use this version for a targeted identity rollback.

Use `python -m alembic ...` from `/app` so the application package is available to
Alembic, consistent with the application's existing migration environment.
