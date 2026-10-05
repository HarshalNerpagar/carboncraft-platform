# DTDC-first CRM logistics

Design assessment: 26 September 2026. This document proposes implementation; it does not change production behavior.

## Product decision

Extend the existing logistics module with provider-independent shipment orchestration. Default CarbonCraft outward shipments to direct DTDC; retain Shiprocket for routes DTDC cannot serve and explicit operator selection. Do not interpret the current 70–80% DTDC share as a quota. Choose a provider independently for each shipment leg.

An order can have a customer-to-workshop leg and a workshop-to-customer leg. Each leg has its own docket, addresses, tracking, documents, and collection state. Receipt at the workshop must never mark the finished customer order delivered.

## Verified facts and limits

- The supplied account key authenticates against `https://pxapi.dtdc.in`. The playground's `app.shipsy.in` host rejected it.
- The domestic endpoint supplied by the user is `POST /api/customer/integration/consignment/upload/softdata/v2`. An assigned docket goes in `reference_number`; our stable internal reference goes in `customer_reference_number`.
- Real outward test `7X123270319` succeeded with `B2C PRIORITY`, one non-document parcel, 0.3 kg, 15 × 10 × 5 cm, declared value ₹3,999, no COD. Sending `PRIORITY` instead was rejected for service/docket mismatch. Tracking still calls the service `PRIORITY`; keep booking code and tracking label separate.
- Acceptance returned `success: true` and the exact docket. Tracking initially returned `softdata_upload`. Approximately 30 seconds later it returned `pickup_awaited` and the label endpoint returned a PDF. This is evidence of asynchronous synchronization, not a timing guarantee.
- Tracking and PDF endpoints are authenticated GETs. Label requests can return a validation error specifically saying booking sync is incomplete. Treat that particular condition as pending; do not retry booking.
- User confirmed the zeros in label phone fields are masking. Preserve submitted phone numbers; never overwrite CRM contact details from a masked label.
- Pickup Awaited is not a scheduled collection or completed pickup. The test did not verify a pickup scheduling API, reverse booking, COD booking, cancellation, manifest generation, rates, or a DTDC serviceability API.
- A tracking response saying a reference is invalid cannot establish whether a docket is unused or allocated to the account. User-supplied allocation inventory is the authority for candidates; existing tracking is a collision warning.
- The test docket is consumed. It must be recorded as used when inventory is imported. Link/import its existing booking only after identifying the correct CRM order; never recreate it.

## Current implementation and required changes

| Current source | Finding | Required change |
| --- | --- | --- |
| `backend/app/models/shipment.py`, `models/order.py` | One `Order.shipment_id`; Shiprocket IDs/status fields; destination snapshot only | Multiple legs and historical attempts; origin and destination snapshots; provider-neutral state |
| `backend/app/services/shipment_service.py` | Grouping, eligibility, booking, tracking, order projection combined with direct Shiprocket calls | Preserve grouping rules; separate orchestration from provider adapters |
| `shipment_service.py::_consolidate` | Requires Shiprocket pickup nickname | Validate selected provider's configuration only |
| `shipment_service.py::create_shipment` | Shiprocket wallet preflight for every shipment | Apply wallet requirement only to Shiprocket |
| `shipment_service.py::_fulfill` | Synchronous order → AWB → label; label failure changes shipment to failed | Durable booking operation and independent label progress |
| `shipment_service.py::_mirror_shipped` | Projects shipping into orders after AWB assignment | Separate booking from physical dispatch and use leg-specific projections |
| `backend/app/services/shipping_service.py` | Standalone address forms create Shiprocket orders without CRM order linkage; customer pickup registers a pickup address | Route validated, linked requests through the same orchestration; preserve compatibility deliberately |
| `backend/app/services/scheduler.py` | Two-hour tracking job skips rows without a Shiprocket shipment ID | Dispatch polling by provider/account; frequent bounded sync checks for new bookings |
| `backend/app/services/print_job_service.py` | PDF retrieval assumes a label URL and Shiprocket regeneration | Retrieve provider-neutral document bytes, reuse print bridge |
| `dashboard/src/components/orders/CreateShipmentDialog.tsx` | Requires numeric courier selection; chooses cheapest Shiprocket courier | Default DTDC selection with route evidence, parcel summary, one booking action |
| `ShipmentPanel.tsx`, `dashboard/src/pages/Logistics.tsx` | Single shipment card, Shiprocket tracking URLs and pickup actions | Separate legs, provider badges/links, capability-driven actions |
| `backend/app/queue/tasks.py` | Existing tracking message assumes shipment shipped and configured tracking link | Leg/provider-aware wording, event-based notifications and durable deduplication |

## Operator experience

On an eligible order show **Book DTDC shipment**, with recipient, parcel profile, declared value, and COD amount already populated. Editing those details remains available. Preview and address validation perform no carrier writes and reserve no docket.

One click creates a durable operation, reserves a docket, and starts booking. The interface shows Booking → Booked / preparing label → Download label / Print label. Refreshing the page, closing the dialog, or clicking twice resumes the same operation. Pickup state is displayed separately throughout.

For a verified unsupported route, show Shiprocket and the reason before submission. Reuse its courier choices and prices. Never display a made-up DTDC rate; use “contract rate” unless an actual tariff integration exists.

Each order shows two sections: **Customer pickup** and **Delivery to customer**. Logistics adds provider, direction, and exception filters plus an AWB inventory counter. Existing batch printing remains available; an unready label waits rather than triggering a new booking.

Parcel defaults belong to a named, editable brand/direction profile. The test's 300 g / 15 × 10 × 5 cm may seed a profile after operational validation; ₹3,999 is not a global declared value. Declared value derives from the actual contents/order. COD is a separate amount based on confirmed outstanding collection instructions; do not collect the full declared value automatically.

## Data design

1. `logistics_accounts`: provider, brand scope, customer code, credential reference, enabled directions/services, warehouse profile and feature flags. Secrets stay server-side and out of audit payloads.
2. Extend `shipments`: provider/account, direction (`inbound`/`outbound`), immutable sender/recipient snapshots, service code, declared value, COD amount, native status, normalized transport status, booking state, document state, pickup state and timestamps. Keep legacy Shiprocket fields during migration.
3. `order_shipment_links`: order, shipment, direction, active/history information. Preserve consolidation of several compatible orders into one parcel. Enforce at most one active link per order/direction. Retain historical cancelled/replaced shipments.
4. `dtdc_awb_batches` and `dtdc_awbs`: explicit assigned strings, account, service/direction restrictions if provided, import provenance and allocation state (`available`, `reserved`, `used`, `uncertain`, `retired`). Unique account/AWB constraint; preserve leading zeros. Do not fabricate numbers by expanding an unverified numeric range/check-digit scheme.
5. `shipment_operations`: durable operation type, idempotency key, immutable request snapshot/hash, attempt history, submission marker, response classification, next reconciliation time and error. No secrets in stored requests. Scope idempotency by account/operation and reject reuse with different inputs.
6. `shipment_documents`: document type, private storage key, hash, readiness and generation time. `shipment_events`: provider event IDs or stable deduplication fingerprints, occurrence/receipt times and redacted raw data. Notification outbox has a unique shipment/event/template key.

Booking state and transport state must not compete for one enum. Label Ready can coexist with Pickup Awaited or In Transit; a failed label download cannot erase a successful booking.

## Booking orchestration and crash recovery

Use the existing Postgres, Redis/ARQ worker, scheduler, and WebSocket stack; no additional service is required.

1. Validate agent/brand access, addresses, order eligibility, direction, COD, dimensions, configured service, routing evidence and provider account.
2. In a short database transaction lock participating orders in stable order, enforce active-leg uniqueness, create operation/shipment/link rows, and reserve one compatible docket with `FOR UPDATE SKIP LOCKED`. Commit before the external request. Use a DB sequence for internal shipment numbers instead of read-last/increment.
3. Publish work using a transactional outbox. A scheduled sweeper recovers committed operations if Redis enqueue fails. Workers acquire an operation lease and never concurrently submit the same booking.
4. Persist the submitting marker, send one booking request using the reserved docket and stable customer reference, and record the response. Require semantic success and an exact docket match, not HTTP 200 alone.
5. Mark the docket used after confirmed acceptance. Schedule independent synchronization, label retrieval and tracking jobs. Return `202 Accepted` plus operation/shipment IDs to the UI without waiting for DTDC sync.
6. After a timeout or a crash spanning submission, mark uncertain and reconcile the same docket. A single “invalid reference” result is not proof of rejection: allow the provider sync window. Do not reserve another docket or switch provider. Unresolved ambiguity becomes operator review.
7. An explicit pre-booking validation rejection may be corrected with the same reserved docket after checking for acceptance. Never automatically return a submitted docket to the available pool. Cancelled numbers remain retired unless DTDC explicitly confirms reuse.
8. Retry label retrieval and tracking with bounded exponential backoff/jitter. Expose long sync delays as attention-needed without changing the successful booking state. No automatic mutation retries on generic 429/5xx/transport exceptions without reconciliation.

## Routing and serviceability

Serviceability is currently an integration gap: the supplied documentation has no route-check API. Until DTDC supplies one or a maintained coverage file, do not claim complete automatic PIN-code fallback.

Represent coverage as `supported`, `unsupported`, or `unknown`, keyed by account, origin PIN, destination PIN, direction, service, parcel constraints and COD requirement. Persist evidence/source, checked time and expiry. Use approved carrier data plus explicit administrative overrides. A successful forward shipment does not establish reverse collection coverage or permanent serviceability.

Routing policy: supported → DTDC; unsupported → Shiprocket serviceability and courier choice; unknown → visible review/manual provider choice until reliable coverage is available. A documented, definitive unsupported-route booking rejection can inform fallback, but only once non-acceptance is established. Authentication errors, low AWB stock, delayed labels, timeouts and generic validation errors are not route failures.

Shiprocket fallback is a new audited provider attempt linked to the same fulfillment intent. It uses Shiprocket's own AWB; the DTDC docket is not passed to Shiprocket. Never have two live carrier bookings for the same leg.

## Tracking, documents and notifications

Define a small adapter interface: capabilities, check-serviceability, book, reconcile-booking, get-tracking, get-label-bytes, cancel, and request-pickup where supported. Unsupported capabilities return a typed result rather than guessed endpoints.

DTDC mapping starts from observed events: `softdata_upload` → syncing; `pickup_awaited` → awaiting pickup; `pickup_scheduled` → scheduled; `pickup_completed` → collected; `not_picked_up` → pickup exception. Unknown events retain their raw status for review; delivery/RTO mappings require verified examples. Reject stale/regressive event updates while retaining history.

Inbound delivery updates “card received at workshop”; outbound delivery updates customer delivery. AWB allocation does not mean dispatched. Direction-specific recipient selection prevents customer-pickup updates being sent to the workshop contact.

Download labels through an authenticated CRM endpoint such as `GET /shipments/{id}/documents/label`. Fetch/cache DTDC PDFs server-side with the API key; browser code never receives credentials. The print bridge reads the same internal document service directly, rather than recursively downloading an authenticated CRM URL. Use private persistent storage, validate PDF bytes and apply access/retention rules.

Shiprocket webhook processing remains in place. DTDC uses polling until a verified webhook contract exists. Use bounded early synchronization checks followed by lower-frequency tracking with fair pagination, rate limiting and backoff. Explicitly track dispatch/delivery timestamps rather than deriving performance metrics from `updated_at`.

WhatsApp notifications should use suitable approved templates and provider-aware links. Persist send state and failures; the current expiring Redis guard should not be the sole record. Do not send “shipped” on softdata upload. Existing production sends are not part of this design exercise.

## Rollout and verification

Phase 1: additive schema, provider abstraction, atomic AWB import/allocation, existing Shiprocket behavior covered by regression tests. Backfill legacy rows as Shiprocket/outbound; preserve old IDs and document access. Dual-read during link migration and retain the old pointer as an outward compatibility mirror.

Phase 2: DTDC outward booking, worker recovery, delayed PDF handling, tracking, download/print and operator inventory. Enable only for CarbonCraft initially. Import the test booking instead of rebooking it after its CRM order is identified. Keep unknown coverage explicit.

Phase 3: verified serviceability source, controlled Shiprocket fallback and COD validation. Extend coverage only from evidence; do not use arbitrary live customer bookings as probes.

Phase 4: independently test DTDC customer-address collection (including whether an original outbound AWB is required), then enable inbound workflow and adapt the address forms. A forward address swap alone does not demonstrate reverse collection support.

Required tests: concurrent booking clicks reserve only one AWB; concurrent different shipments never share an AWB; crash before/after submission; enqueue outage; accepted booking with delayed label; transport timeout without duplicate/fallback; definitive unsupported route fallback; masked phones preserved; COD distinct from declared value; out-of-order tracking; inbound delivery does not complete outbound; authenticated PDF access; Shiprocket historical shipments and print bridge still work.

Operational signals: AWBs available/reserved/uncertain, booking errors, sync/label delay, overdue pickups, last tracking refresh, unresolved operations, print failures, and fallback reason counts. Disable new DTDC bookings with a feature flag if needed while continuing tracking/documents for already accepted consignments. Rollback must never rebook them through Shiprocket.

## Inputs still needed for implementation/rollout

- User has explicitly confirmed the inclusive allocation `7X123270319`–`7X123270348`: 30 dockets total. `7X123270319` is already used by the successful live test; `7X123270320`–`7X123270348` are the remaining 29 user-reported available dockets. The explicit CSV inventory is saved at `/opt/deliverables/dtdc-check/awb-inventory/assigned-awbs-7X123270319-7X123270348.csv`; it has not yet been imported into the CRM database. Service restrictions and replenishment owner still need establishing. This confirmed range may be expanded exactly; never allocate beyond it or invent later numbers.
- DTDC route serviceability source and reverse-collection account capability; these are not established by the current docs/test.
- Confirmed COD service/account rules before enabling COD bookings; current successful test was prepaid.
- Match the successful live test to a CRM order before importing it. Do not infer the link solely from a similar customer name.

The first deliverable should be DTDC outward booking plus labels/tracking in the existing CRM, with infrastructure for both legs. Fully automatic reverse pickup and route fallback remain gated on carrier capability evidence.


### Shared pool series routing — 2026-10-05

Owner-supplied account PO4362 ranges: 25 surface dockets 7D142829548–7D142829572 and 100 air dockets 7X123398774–7X123398873. Both brands use the same `dtdc_awbs` inventory. Remora allocates only 7D / B2C SMART EXPRESS; Carbon Craft allocates only 7X / B2C PRIORITY. The stock counts follow the same filters and neither brand falls back across series when stock is exhausted. Historical reservations remain unchanged and existing booked shipments continue tracking.

The CSV importer validates assigned 7D/7X numbers, selects the corresponding service, and does not overwrite existing rows. Remora also blocks non-surface service snapshots and AWBs before first submission. Five Remora parcels that were waiting for empty stock with no docket or submission were returned to PREPARED for the owner to book manually after replenishment.

Deployment: targeted backend image `carboncraft-dtdc-series:20261005`, derived from the running `carboncraft-public-preview-backend:20261005`, changes only the DTDC service and importer. The active public-preview compose image override points backend, queue-worker and scheduler to this image. The source changes must be included in subsequent builds. Both databases/configuration and old pool functions are backed up under `/opt/remora/backups/20261005-dtdc-series/` (private). No real shipment was created during verification. Account-specific acceptance of the new surface service awaits the owner's first booking; the service mapping is supported by a DTDC-issued 7D label with B2C Smart Express and Mode SF.
