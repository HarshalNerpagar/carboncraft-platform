# Observed purchase journeys: backend implementation, 1 October 2026

This is additive evidence capture and checkout recovery. Existing orders, payments, ad referrals and `growth_measurement.py` remain the authoritative sources. Browser touches are observed URL lineage, not authenticated people, impressions or causal attribution. No ad settings, messaging sends, CAPI events or campaign pause policies change.

## Durable checkout contract

`journey_checkout_intents` records a validated private cart before a Razorpay order is created. It stores UUID `id`, `brand_id`, opaque `request_key`, SHA256 `cart_hash`, transaction-private `cart`, sanitized `context`, `context_status` (`valid`, `invalid`, `absent`), `session_id`, integer `amount_minor`, `currency`, `provider`, unique `provider_order_id`, nullable linked `order_id`, lifecycle `state`, server `created_at` and `updated_at`.

- `(brand_id, request_key)` is unique. A concurrent same-attempt request cannot create two provider orders. The cart is committed in `creating` state before the external call.
- A successful repeat returns its existing provider order. A changed cart using the same key is rejected. An uncertain provider create stays `creating` and the same key cannot automatically call the provider again.
- Provider notes contain the server intent UUID. A verified provider order can recover a binding after a process/network/database failure between external creation and local binding. Recovery requires exact intent, brand, amount and currency; an existing mapping cannot be rebound.
- New webhook recovery reads PostgreSQL first. Redis remains a legacy-cart compatibility path. A new intent does not need Redis locking or a 48-hour Redis TTL to recover.
- Browser and webhook finalizers retain existing order and payment uniqueness/locks. Both link the resulting source order to the intent, including the race where the order appeared between webhook checks.
- The callback uses the frozen cart's commercial selection and acquisition, including absent attribution. Contact completion and Razorpay verification identifiers may be supplied by the callback; original signature/provider checks still determine whether money is verified.
- A transient provider-order read raises into the existing webhook 503 retry path rather than being misclassified as a nonwebsite payment.

`state='order_linked'` does **not** mean paid. The reader must independently join the canonical first-advance evidence. Intent and order creation can precede payment verification.

## Browser context and events

The frontend/backend shared optional `journey_context` shape is:

```json
{"schema_version":1,"session_id":"UUID","checkout_key":"UUID","collection_mode":"session","truncated":false,"touches":[{"event_id":"UUID","occurred_at":"timezone-aware ISO timestamp","session_id":"same UUID","landing_path":"/designs","ad_id":"numeric Meta ID","utm_campaign":"bounded label"}]}
```

At most 40 touches; session and touch IDs must be UUIDs. Touches must belong to the declared session. Only public browsing routes are accepted; query/fragment data, checkout/order tokens and external URLs cannot be persisted in touch paths. Meta IDs are 5–32 digits and labels allow bounded alphanumeric, underscore, dot, space and hyphen. Duplicate touch IDs and invalid times are rejected. Unknown fields such as contacts/customer IDs are dropped. An invalid optional context is recorded as invalid while a valid transaction cart continues.

`website_events` gains nullable UUID `event_id` and nullable timezone-aware `occurred_at`; `created_at` stays server receipt time. Unique `(brand_id,event_id)` makes retries idempotent. Legacy events with null producer IDs remain distinct. Browser timestamps remain claims, not verified chronology. A sanitized context is stored at `meta.journey_context` and its status at `meta.journey_context_status`. Referrer capture keeps only its origin. Existing hash-derived visitor fields are for aggregates and must not join identities.

## Read-only projection interface

The growth collector may read these safe intent fields, scoped by brand and matched source order/provider ID. It must not export `cart`, which contains checkout contact/fulfilment information.

```sql
SELECT i.id, i.order_id, i.provider_order_id, i.session_id, i.context,
       i.context_status, i.state, i.amount_minor, i.currency,
       i.created_at, i.updated_at
FROM journey_checkout_intents i
JOIN orders o ON o.id=i.order_id AND o.brand_id=i.brand_id
             AND o.razorpay_order_id=i.provider_order_id
JOIN brands b ON b.id=i.brand_id
WHERE b.slug='carboncraft';
```

Join the above to the existing canonical first-advance projection, not to `state` or a browser `payment_success` flag. Session relations show observed participation; do not join by IP/UA or convert one shared token into proof of personal identity. Native referrals and staff/manual/native payment evidence retain their existing provenance.

## Verification and release

Migration `journey_checkout_001`, parent `pilot_collaboration_001`, adds one table and two nullable event columns with producer uniqueness. It was upgraded, downgraded and re-upgraded against an isolated production-schema copy containing **no copied customer data**. Isolated database: `cc_journey_backend_test_20261001`. Test execution copies code into `/tmp/cc_journey_backend_test` inside the backend container; it does not replace service code.

22 new PostgreSQL checks cover concurrent retries, changed carts, provider uniqueness, invalid amount/currency/brand/notes, >48-hour recovery, absent Redis, provider uncertainty, exact minor units, saved-source absence, frozen commercial selection, interleaved browser/webhook recovery, invalid context and event replay. 33 existing first-payment/UAE/UPI regressions passed; one existing opt-in integration test was skipped. Frontend-generated two-touch/two-event fixture passes backend validation. Independent source review corrected two edge cases before the final run.

The production release must apply the additive migration before enabling new event writes and before deploying the new backend/frontend. Build from a reviewed source snapshot and preserve unrelated working changes. Production rollback should restore prior service code **while retaining the additive tables/data**, not run destructive downgrade against collected evidence. Test-only downgrade validation is not an instruction to delete live intent records.

## Explicit limits

This change is not a durable raw webhook inbox, universal provider reconciliation worker or cross-device/customer identity system. Old nonwebsite/balance webhook paths still have historical error-acknowledgement behavior; those are not silently claimed repaired here. Legacy carts already lost from Redis cannot be recreated. Uncertain provider creation without any receipt can require a provider reconciliation review. The independent technical incident mechanism must report such failures without stopping advertisements. Persistent browser identity, signed WhatsApp bridges and outbound Meta feedback remain separately documented work. No unseen impression sequence or causal share is inferred from the ledger.

## Root production release, 1 October 16:05 IST

Migration journey_checkout_001 applied; eight reviewed backend files deployed and backend restarted healthy. Website image ff1252adda4b20ea29e1d0c03b12bd3c228d2e347fe1186ddd70cf1a37fdf9a0 switched independently and healthy. Public browser homepage/catalogue/product/synthetic checkout checks passed with writes intercepted; no live payment created. Root release and evidence are in `/opt/carboncraft-ads/docs/architecture/JOURNEY_IMPLEMENTATION_2026-10-01.md`. New natural checkout/payment remains the outcome checkpoint. Additive schema retained for rollback; no destructive production rollback.
