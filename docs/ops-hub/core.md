# Ops Hub, Stage 1 core: handoff (2026-11-23)

- **Branch:** `ops/core-20261123`, from `rollback/pre-opshub-20261123` (`dfeb668`).
- **Worktree:** `/opt/carboncraft-worktrees/ops-core`.
- **Contract:** `docs/ops-hub/ARCHITECTURE.md`. Code-level interfaces are in `docs/ops-hub/INTERFACES.md`.

## What was built
| File | What |
|---|---|
| `backend/app/models/ops.py` | The 10 §3 tables as `Mapped[]` models, registered in `app/models/__init__.py`. No PG enums |
| `backend/alembic/versions/20261123_ops_hub.py` | Revision **`ops_hub_001`**, down_revision **`owed_items_001`** (prod head verified read-only). Additive, with a clean downgrade |
| `services/ops/config.py` | `ops_config` get/set/patch, defaults, 30 s cache, typed `HubConfig`/`BrainConfig`, all dark |
| `services/ops/staff.py` | Identity lookup by telegram id / key / agent id, `can()` permission matrix + config overrides, idempotent `seed_staff()` (not auto-run) |
| `services/ops/stages.py` | Pure stage machine: 17 stages, 19 transitions, guards, resolvers, `orders.status` mapping, `infer_stage`, dashboard sync |
| `services/ops/engine.py` | `apply`, `undo`, `adopt`, `record`, `enqueue_outbox`, effect-hook registry + plugin loader, dashboard hook |
| `services/ops/actions.py` | Proposal lifecycle, 8-char base32 ids, expiry, executor registry (built-in `transition`) |
| `services/ops/queries.py` | `order_facts`, `find_orders` (code/phone/name), `queue`, `counts_by_stage`, `my_tasks`, `timeline` |
| `services/ops/cards.py` | Neutral `Card`/`Line`/`Button` + `example_order_card` |
| `services/ops/telegram/client.py` | httpx Bot API client, typed errors, token redaction |
| `services/ops/telegram/fake.py` | `FakeBot` |
| `services/ops/telegram/callbacks.py` | `t1`/`a1`/`n1` encode/decode with a ≤ 64-byte check |
| `services/order_service.py`, `api/admin/orders.py` | Small hunks (+14 lines). Status PATCH and tracking PATCH now write the missing `order_audit_logs status_changed` row and an `ops_order_events` row |

## OrderStatus reader audit and the mapping decision
I grepped every reader of `OrderStatus` in `backend/app` and `dashboard/src`. The question was whether the hub may
write `quality_check`, `ready_to_ship` or `refunded`. **Decision: conservative mapping.**
- `made`, `awaiting_balance`, `ready_to_ship`, `label_ready` and `packed` map to `in_production`.
- The `design*` stages map to `confirmed`.
- `quality_check`, `ready_to_ship`, `design_*` and `refunded` are never written.

The evidence that the unused values are not safe:
- **Dashboard next-status button:** `dashboard/src/components/orders/OrderDetails.tsx:216-222` has no entry for
  `quality_check` or `ready_to_ship`. Orders in those states would dead-end, with no "next status".
- **Dashboard filter tabs:** `dashboard/src/pages/Orders.tsx:443` lists
  `pending/advance_received/confirmed/in_production/shipped/delivered` only. Orders in those states would vanish from
  every tab except "all".
- **Stats disagree with each other:**
  - `api/admin/dashboard.py:358,441` counts `== IN_PRODUCTION` only;
  - `order_service.py:617-623` counts `DESIGN_APPROVED/IN_PRODUCTION/QUALITY_CHECK`, but not `READY_TO_SHIP`.

  `ready_to_ship` orders would disappear from the "in production" KPIs.
- **Shipments:** `shipment_service.py:51-57` `INELIGIBLE_STATUSES` excludes only
  pending/shipped/delivered/cancelled/refunded, so it would work. But Mira context (`customer_order_context.py:16-19`
  FULFILLMENT) and `customer_pilot_orders.context` expose the raw status value to the customer brain. New values would
  change what Mira says.
- **`refunded`:** treated as closed in about 20 places (`payment_approval.py:35`, `order_payment_proofs.py:24`,
  `upi.py:61-65`, `dtdc_service.py`, `mira_desk.py:71`, …). That is a money-semantics change, so it was not used.
  The hub's `cancel` writes `cancelled`, and refunds stay with `PaymentService`.
- **The AWB stays in `ops_order_state.flags.awb` until `shipped`.** `customer_pilot_orders.context` exposes
  `orders.tracking_number` to Mira, so writing it at booking would leak a tracking number before handover.

`orders.status` only moves forward by rank (`stages.status_after`), or to cancelled. Undo restores the exact previous
value and timestamps.

## Money fields (verified in code)
- `balance = amount − advance_paid − balance_paid`, the same as `Order.balance_due`.
- What `payment_service.py` writes:

  | Payment | Effect |
  |---|---|
  | FULL | `advance_paid = amount` (`:451-453`, `:616-618`, `:1157`) |
  | ADVANCE | sets `advance_paid` |
  | BALANCE | adds to `balance_paid` |
  | `record_cod` | `advance_paid = amount`, FULLY_PAID (`:974`) |

- COD orders (`payment_status='cod'`) may ship with a balance. This mirrors the PATCH guard at `orders.py:1014`.

## Dashboard status path
- `update_status(..., agent_id=None)` and `add_tracking(..., agent_id=None)` call
  `engine.record_dashboard_status_change` before their commit. Both admin routes pass `current_agent.id`.
- The audit row is always written when the status actually changes.
- The ops event and the stage sync run in a SAVEPOINT. If the ops tables are missing (code deployed before the
  migration) or anything fails, the PATCH still succeeds and logs a warning.
- Stage sync happens only for hub-live orders, and only when `hub.flags.dashboard_sync` is on (the default).
- No customer-visible change; WhatsApp sends are untouched.

## Flags and defaults
- `ops_config` has no rows, so everything falls back to `config.DEFAULTS`:
  - `hub.enabled=false`;
  - `brain.enabled=false`;
  - every `hub.flags.*` is false, except `dashboard_sync=true` (which only affects hub-live orders, of which there
    are none until adoption) and `ephemeral=true` (a UX preference).
- Env, read by gateway and not by core: `TELEGRAM_OPS_BOT_TOKEN`, `TELEGRAM_OPS_WEBHOOK_SECRET`.

## Tests
New tests, 560 in total, all passing:

| File | What it covers |
|---|---|
| `tests/test_ops_core_stages.py` | Pure. Every transition × every stage; the full role matrix (every transition and permission × every role); every guard and resolver; `status_after`; `infer_stage`; dashboard sync; callbacks; cards; query parsing; the plugin loader |
| `tests/test_ops_core_client.py` | httpx MockTransport + FakeBot. Request shape, all error classes, token redaction in errors, reprs and httpx logs, multipart, download |
| `tests/test_ops_core_postgres.py` | 16 tests. Migration up/down/up in a private schema, with a column-for-column match to the models; config; seed; apply, undo, stale, forbidden, guards; effect-failure rollback; outbox dedupe; dashboard audit + sync; search; queues; proposals |

Runs:
- Targeted: `scripts/test.sh tests/test_ops_core_*.py` gives **560 passed, 0 failed**.
- `scripts/test.sh --root /opt/carboncraft-worktrees/ops-core --changed`: base dfeb668, 136 files selected (models
  changed), **3711 passed, 0 failed, 0 skipped**, "no new failures".
- Baseline failures in that selection: none, so there was nothing to compare against.

## Deploy steps (orchestrator)
1. Merge, then build the backend release image as usual (`check-release-schema.py` and `check-release-checkout.py`).
2. **Migration before switching images:** `alembic upgrade ops_hub_001` against prod, from the release image. It only
   adds tables. Rollback: `alembic downgrade owed_items_001`, which drops only the 10 `ops_*` tables.

   The dashboard hook tolerates missing tables, so the order of these two steps is safe either way.
3. Restart the API, queue-worker and scheduler on the new image. Core adds no cron jobs and no routes.
4. Optional, when the founder is ready: seed the staff (idempotent), then confirm Kaka's real name and the roles.
   ```
   docker exec -i carboncraft_backend python - <<'EOF'
   import asyncio
   from app.core.database import async_session_maker
   from app.services.ops.staff import seed_staff
   async def main():
       async with async_session_maker() as db:
           print([s.key for s in await seed_staff(db)])
   asyncio.run(main())
   EOF
   ```
5. Nothing is visible until `ops_config.hub.enabled` is set.

## Verification after deploy
- `SELECT count(*) FROM ops_config;` returns 0. The 10 `ops_*` tables exist.
- Change one test order's status on the dashboard. This produces a new `order_audit_logs` `status_changed` row with the
  agent id, and an `ops_order_events` `kind='status_change'` row with `source='dashboard'`.

## Rollback
Revert the branch merge (the dashboard hunks are additive) and `alembic downgrade owed_items_001`.
Tag `rollback/pre-opshub-20261123` is the pre-hub state.

## Not done in core (owned by Stage 2)
- `shipment_service._mirror_shipped` reconciliation (AWB ⇒ `label_ready` for hub-live orders). This belongs to flows or
  bridges, using `queries.is_hub_live` plus `engine.apply(..., "book", Actor.system(), params={"awb": ...})`.
- Real card builders and render, the webhook, the outbox drain, setup, onboarding, the brain and the board.

## Open questions for the founder
1. Is "Kaka" (key `father`) Jitendra? Who is the workshop or dispatch person, and do they need an `ops_staff` row?
2. Seed roles: Sayali = sales + dispatch, Hitesh = sales, Piyush = production, Kaka = payments. Correct? And languages
   (mr/hi/en)?
3. Card-details reveal is founder + production by default. Should Sales also see it?
4. Should the shared `Admin` dashboard login count as the founder for attribution? It is currently not linked.
