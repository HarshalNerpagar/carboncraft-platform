# Pickup and fulfilment integration audit

29 September 2026. Read-only source audit; no provider calls, database writes, customer messages, or configuration changes. This adds detail to the original customer-support audit. Findings describe inspected code, not a successful live courier booking or proof of provider-account settings.

## Finding

The Shiprocket integration exists, but **address submission is not connected to a complete, order-bound pickup workflow**. There are two distinct paths: standalone customer shipping forms and dashboard-managed outbound shipments. Connecting them requires an explicit inbound shipment lifecycle, payment/entitlement checks, and durable scheduling; it does not require rebuilding the courier integration.

## What is connected today

| Step | Observed behavior | Source |
|---|---|---|
| Buy optional pickup | Website checkout receives `needsPickup`; the mapper adds the brand pickup fee to subtotal and, for tiered advance/COD, upfront amount. | `backend/app/api/website/orders.py:750`, `:783`, `:789` |
| Record pickup entitlement | The mapper does **not** pass a dedicated pickup entitlement/fee line into `OrderCreate`. A `shipping_mode` column exists, but this checkout mapper does not populate it. Temporary checkout payload storage is not a durable fulfilment entitlement. Do not infer entitlement solely from the paid amount. | `backend/app/api/website/orders.py:795`; `backend/app/models/order.py:409` |
| Complete checkout address | Token- and brand-bound `/orders/complete-details` updates address/engraving fields and may send email. No Shiprocket create or queued booking follows. | `backend/app/api/website/orders.py:1167` |
| Complete secure details | `/orders/card-details` saves address plus encrypted engraving fields; a paid pending order may become confirmed. No pickup booking follows. The agent should receive completion flags, not sensitive engraving contents. | `backend/app/api/website/orders.py:1336` |
| Customer `/pickup` and `/delivery` forms | Review-before-submit form posts to `/api/shipping/create`. Next.js validates input, rate-limits, and proxies with the website API key. The body contains address/contact/mode, **no order ID, buyer token, paid entitlement, or idempotency key**. | `new-website/components/shipping/ShipmentForm.tsx:134`; `new-website/app/api/shipping/create/route.ts:13`, `:70` |
| Standalone pickup form backend | Registers customer address as a pickup location, then creates a forward Shiprocket order from customer to workshop. It does **not** persist an application `Shipment` or link an application order; it does not call serviceability, AWB assignment, or pickup scheduling. | `backend/app/services/shipping_service.py:46`, `:136` |
| Standalone delivery form | Creates a forward provider order from the configured workshop to customer, with hardcoded item/value defaults. Same missing application linkage and later booking steps. | `backend/app/services/shipping_service.py:86` |
| Dashboard outbound shipment | Authenticated staff choose eligible order(s), see grouped preview, and receive courier rates. UI selects the cheapest returned courier by default. Clicking create performs provider order → AWB → label. | `dashboard/src/components/orders/CreateShipmentDialog.tsx:45`, `:91`; `backend/app/api/admin/shipments.py:222`, `:247`; `backend/app/services/shipment_service.py:464`, `:547` |
| Schedule courier collection | A separate dashboard action calls `generate_pickup`; here collection is **from the warehouse**, not collection of the customer's original card. | `dashboard/src/components/orders/ShipmentPanel.tsx:165`; `backend/app/services/shipment_service.py:697` |
| Tracking | Application-linked shipments accept provider webhook events, with polling every two hours as fallback. Unknown provider orders/AWBs are logged and ignored. A standalone form shipment is therefore not automatically reconciled into an app order by these handlers. | `backend/app/api/webhooks/shiprocket.py:48`; `backend/app/services/shipment_service.py:776`; `backend/app/services/scheduler.py:213` |
| Customer tracking message | After AWB/label fulfilment, an optional configured task sends a brand-routed WhatsApp template, with a Redis per-shipment guard. Runtime feature flag and template approval were not verified here. | `backend/app/services/shipment_service.py:606`; `backend/app/queue/tasks.py:70` |

The public form's success text promises updates; its service generates an estimated date as current date plus five days, rather than a courier estimate (`shipping_service.py:75`). Provider order creation alone is not evidence that a courier collection has been scheduled. Account-side automation may exist, but was not inspected.

## Gaps that matter for autonomous operation

### Inbound and outbound need separate records

An order currently has one `shipment_id` for consolidated shipping. The managed service resolves a brand warehouse pickup location and mirrors AWB assignment into order status `SHIPPED` (`shipment_service.py:247`, `:669`). Reusing this unchanged for the customer's inbound plastic card would incorrectly describe the finished product as shipped.

Track at least `customer_to_workshop` and `workshop_to_customer` legs, with separate origin/destination, address version, parcel contents, provider reference, booking, collection, and delivery states. Customer self-courier tracking is a third intake method that can feed the same workshop-receipt milestone without charging pickup.

### Existing “ready to ship” is an operational suggestion, not a production gate

Hard exclusions are pending, shipped, delivered, cancelled and refunded. Other states, including design pending/in production, can be structurally eligible. Balance due and awaiting-payment-verification are warnings; they do not independently hard-block booking (`shipment_service.py:51`, `:175`, `:198`). The default ready queue includes dashboard-source orders only (`:1003`), so new website orders can be omitted by default.

Status enums include design approval, production, quality check and ready to ship, but the general status updater assigns a requested status without enforcing a complete transition graph (`backend/app/models/order.py:33`; `backend/app/services/order_service.py:512`). For agent actions, introduce explicit authoritative readiness checks. Customer address completion is sufficient to evaluate inbound pickup eligibility; it is not sufficient to dispatch the manufactured card.

### Useful retry protection exists, with limits

- Managed shipment creation has a unique optional idempotency key, locks selected order rows, claims them before provider calls, and uses a stable provider order reference containing the shipment UUID. Completed provider steps persist and can resume (`shipment_service.py:160`, `:480`, `:537`, `:547`, `:626`; `backend/app/models/shipment.py:155`). Preserve these foundations.
- Standalone forms use a seconds-resolution reference, have no persistent request ledger, and cannot safely identify a repeat submission as the same business action (`shipping_service.py:266`). Their customer pickup-location name uses name/phone rather than address version; an “already exists” response is reused without checking an updated address (`:196`, `:252`).
- The shared provider client retries transport errors and rate limits for requests, including mutations (`backend/app/integrations/shiprocket_client.py:167`). A timeout can mean an accepted booking whose response was lost. Reconciliation of provider references and explicit unknown outcomes are required before treating retries as harmless. Managed stable references help, but are not a complete uncertain-result workflow.
- Pickup scheduling is a separate call with no persisted attempt/unknown-state ledger. A UI-disabled button after receiving a pickup token is not sufficient protection against concurrent workers or timeouts (`shipment_service.py:697`).
- AWB assignment immediately marks the application order shipped; it does not prove physical handover. Tracking updates directly apply provider statuses without an explicit stale-event ordering guard (`:669`, `:776`). Agent wording and state transitions should distinguish label created, pickup scheduled, collected, in transit, delivered, and physically received by production.
- Webhook authentication accepts events if its configured secret is empty. Whether the deployed secret is set was not inspected. Verify authentication before allowing these events to trigger manufacturing or customer promises (`backend/app/api/webhooks/shiprocket.py:31`).

## Proposed minimum connecting workflow

1. Persist the accepted quote's pickup choice and charge allocation on the order, with brand, market and verified payment references. Preserve grandfathered fees explicitly.
2. Use the existing order-bound details page for the authoritative address. Emit an `address_confirmed` event carrying an address version, not card-engraving contents.
3. On either address completion **or** payment verification, evaluate the same durable pickup intent. This handles either event arriving first. Check supported service/market, pickup entitlement, verified payment, address, customer readiness/consent, existing leg and any cancellation.
4. Automatically check serviceability and choose a courier under an approved cost/reliability policy. Register/reconcile the correct address, create provider order, assign AWB, obtain required documents and schedule collection. Persist each step. Report “scheduled” only once the provider confirms it; send packing instructions and the appropriate tracking link.
5. Recover pending work after restarts; reconcile ambiguous provider responses before another mutation. Unserviceable locations, unavailable collection dates, insufficient wallet balance and unresolved provider errors become exception tasks with a specific reason, not an unconditional support handoff.
6. Reconcile inbound transit automatically. Workshop receipt/condition and physical manufacturing/quality checks must come from staff/device events. These events should advance the workflow without requiring staff to re-read the chat or manually coordinate every customer update.
7. When approved artwork, required incoming card, production/quality checks, address and the agreed balance/COD rules are satisfied, reuse managed outbound shipping through a narrow action. Auto-schedule workshop pickup only when the parcel is actually ready and the workshop's collection policy permits it.

The Codex agent should explain status, resolve missing information and coordinate customer choices. The application should perform deterministic booking/payment/readiness checks and own the task ledger. Routine success needs no chat-agent handoff; physical work and genuine exceptions retain accountable owners.

## Decisions and verification still needed

- Whether the pickup fee covers only inbound collection or both legs, and which service/market combinations qualify.
- Courier selection budget, air/surface preference, workshop collection days/cutoffs, customer packaging requirements and rules for failed pickup/rebooking.
- Required payment condition before inbound booking and before outbound dispatch; accepted COD exceptions.
- Which physical events staff record for received card, approved artwork, manufacturing completion and QC.
- Provider-account configuration, webhook authentication, actual serviceability, and any existing provider-side automatic booking behavior; no claims of a completed live test are made.

No courier integration replacement, live enablement, or operational policy approval is implied by this proposal.
