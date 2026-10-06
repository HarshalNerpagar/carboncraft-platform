# CarbonCraft inbound collection operations

This extends the existing forward-shipping collection workflow: the customer's original card travels to the Nashik workshop. Finished-card delivery remains a separate shipment. It does not use Shiprocket reverse/RTO shipping and does not retry or enroll earlier manual or DTDC collections.

## Mechanism

1. A new, paid, eligible full-service pickup order creates one durable order-bound collection intent. Enrollment requires both the production flag and a UTC cutoff; orders created before that cutoff remain in the earlier/manual desk.
2. The existing signed order details form includes collection confirmation. Its PIN lookup controls the city/state. Customer phone verification uses the genuine Shiprocket courier OTP on that secure form; no staff call or WhatsApp OTP exchange is required. The seller broker runs on the VPS and retains its protected seller session.
3. The durable worker registers/reconciles the address, confirms verification, checks serviceability, chooses eligible air service, creates the forward order, assigns an AWB, obtains a PDF and confirms actual pickup scheduling. Priority remains DTDC Air, Delhivery Air, Blue Dart Air, then other eligible air services within the configured maximum rate. It never silently uses surface.
4. A separate notification outbox sends the buyer the PDF after scheduling evidence exists. It cannot create a courier order. An ambiguous courier or WhatsApp mutation is reconciled by identity and never blindly replayed.
5. Authenticated carrier events and verified API polling feed the inbound history. The desk and Mira read the recorded facts. Physical workshop receipt is a separate staff action with actual card count and immutable audit evidence.

## WhatsApp PDF

`pickup_scheduled_v1`, language `en`, utility category, has a DOCUMENT header and five body values: buyer name, order number, pickup date, courier and AWB. Its packing instructions tell the buyer to attach the label before handover. Its current scheduled date is an estimate, not a guarantee.

Within a validated recent WhatsApp inbound window, the worker sends a document with a caption. Outside that window it checks Meta's actual approval and exact template structure before sending the document template. A form submission or OTP does not open a WhatsApp messaging window.

The recipient is the order's buyer through the matching CarbonCraft WhatsApp channel, even if the collection contact differs. STOP, human takeover and unavailable conversations prevent autonomous delivery and appear in the desk. Acceptance, delivery and read receipts are distinct. Provider callback metadata recovers a lost send response without another send. Inbox documents use an authenticated resolver; signed customer forms, provider label URLs and private labels are not published as public uploads.

The independently gated notification setting is `SR_FORWARD_PICKUP_NOTIFICATIONS_ENABLED`. The management helper `scripts/prepare-pickup-whatsapp-template.py` is read-only by default. Submission needs an explicit flag, uploads only a synthetic sample, and journals uncertain outcomes to prevent duplicate registration.

## Pickup desk and Mira

Dashboard sidebar **Pickups**, route `/pickups`, shows awaiting customer action, scheduled, travelling, carrier-delivered, workshop-received and attention filters. Global totals are independent of pagination. Earlier/manual requests remain visible with their existing actions. Every automated order has an inbound collection section, tracking timeline, label, notification status and work-step history.

New orders persist an explicit card quantity: the verified storefront and current Mira quote each sell one card, while staff orders use their actual quantity. Historical quantities remain unknown unless explicit card item rows exist; pickup service fees are never counted as cards. The desk reports known cards travelling and orders with unknown card quantities separately.

Only staff can record physical receipt, with a positive actual count and explicit confirmation. A lagging carrier scan requires a handover note. Repeated saves create one receipt/audit. Count mismatches remain in attention; a partial arrival does not claim all expected cards arrived. The action does not mutate the outbound order status or the carrier's status.

Mira's order context rechecks buyer/brand ownership and includes only minimal inbound facts. She distinguishes original-card collection from finished-card delivery, scheduling from physical collection, carrier delivery from staff receipt, and PDF readiness from WhatsApp delivery. Contact data, signed forms, staff notes and session identifiers are excluded from this context. The recorded tracking time is visible; she must not invent a live scan or promise a date.

## Rollout and validation

The prospective production cutoff is required. Founder's existing trial collections are excluded from production notifications. No historical backlog is automatically booked or messaged. Keep broad production enrollment off until the approved template, the founder's order-bound trial and readiness checks are complete. `SR_FORWARD_PICKUP_PILOT_ORDER_ID` allows exactly one explicitly selected new paid order to run while the global production flag stays off. The cutoff still applies, and notification delivery independently rechecks this order gate. An empty or invalid pilot ID enables nothing.

Release includes the additive `pickup_operations_001` migration: nullable positive order card count, physical receipt evidence and minimal deduplicated tracking events. No historical data is backfilled. Downgrade refuses to delete receipt or tracking evidence.

Qualify the actual immutable image against a schema-only production clone, isolated PostgreSQL booking/notification/ownership/receipt/concurrency tests and compiled mobile/desktop browser flows. Before switching API, queue or scheduler, run release schema, durable checkout and pickup preflights under the shared release lock. Preserve all running service environment values and verify intended hashes after recreation. Do not use container-only patches.

Meta approval is external. Building or submitting this template does not establish successful buyer delivery. A real paid, order-bound founder trial must prove genuine customer OTP, one forward booking, PDF receipt and carrier scheduling before broad enrollment. A physical collection and workshop receipt still require actual courier/staff evidence.

Meta approved the exact `pickup_scheduled_v1` utility/document template on 7 October 2026 (IST), verified read-only. No buyer messages were sent during implementation. Broad enrollment and notifications remain disabled pending the founder's order-bound live trial.

## Verified staged deployment

Implementation commit `31ee609` is deployed as immutable images:

- API/queue/scheduler: `sha256:b8b42c276b05713245e416f901c24b8eb10f799cb85beae77c8cbb59a441bf21`. All three healthy; 27 intended backend file hashes verified.
- Dashboard: `sha256:181025b7370d8f707efb75c893c82b8d661281d3eb3473e2513c1a1b3716953e`. Healthy; 33 retained/new compiled assets verified; canonical dashboard API and cookie CORS preflight passed.
- Website: `sha256:f1088802911bf54dbee20e356ee314e34cd41ba10237236e829b88fced4b2ce3`. Healthy; 121 compiled asset hashes verified, preserving the current deployed homepage and private form policies.

The candidate passed 191 focused isolated backend checks, including booking, ownership, quantity convergence, receipt concurrency, provider error privacy, notification idempotency, actual receipt-handler recovery and existing pickup/order support. The additive migration passed against a schema-only production clone before live migration. Desktop/mobile compiled desk and customer progress/tracking flows passed. Live authenticated dashboard login/reload and pickup totals passed. Read-only Meta inspection using the deployed channel confirms exact template approval. The carrier webhook secret is configured; polling remains the fallback. Mira host services were restored and are active.

Production enrollment, notification sending and the optional order pilot are still disabled/unselected. No buyer messages, new courier bookings or new OTP requests were issued during this staged rollout. The next step is an explicitly selected paid owner/team order and a complete live trial before broad production activation. Private deployment/rollback files and verification evidence remain outside Git under `output/pickup-production-release-20261007/`.
