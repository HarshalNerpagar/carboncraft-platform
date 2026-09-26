# Implementation plan: outbound DTDC and customer address links

Scope agreed 26 September 2026: plan CRM integration and a distinct customer-facing address link that automatically books workshop-to-customer shipping. Customer-to-workshop pickup is excluded from this release. This is a plan, not a deployed feature.

## Intended flow

CRM order → prepare shipping settings → Create address link → customer enters/reviews address → Confirm delivery → background booking → CRM label/download/print and tracking.

Agents can alternatively book directly using an already-complete order address. Both entry points must share the same booking service and duplicate protection.

Proposed URL: `https://carboncraft.in/delivery/address/<opaque-token>`. This is a new route in the existing website, not a new domain. The URL is proposed and does not exist yet. Each order receives its own distinct link, generated and copied from its CRM shipping panel. Retain existing Shiprocket `/delivery` and pickup routes during rollout; changing old shared links is a separate migration.

## Findings from current code

- `new-website/components/shipping/ShipmentForm.tsx` already provides address entry, PIN-code city/state lookup, review and submission. Reuse its visual patterns and validation utilities.
- `new-website/app/api/shipping/create/route.ts` proxies address data to the backend with a server-side website key. It has no order token and forwards both directions.
- `backend/app/services/shipping_service.py` creates standalone Shiprocket orders. It does not attach the submitted address/booking to the intended CRM order or complete the dashboard AWB/label lifecycle.
- Current customer success copy says the card is on its way after order creation. New copy must distinguish address receipt, booking and physical dispatch.
- Current PIN lookup is an address-directory lookup, not carrier serviceability.
- The existing backend/worker, dashboard shipment cards, tracking scheduler and print bridge can be reused with provider dispatch as described in `dtdc-crm-logistics.md`.

## Customer link contract

The agent prepares the actual order's parcel profile, declared value, prepaid/COD collection, workshop and provider policy before issuing an auto-book link. Link creation is the agent's instruction that this order may book automatically when a valid address arrives. No further routine approval is needed after customer submission.

Use a cryptographically random bearer token (at least 256 bits), persist only its hash, and associate it with a brand/order and shipping intent. Proposed default expiry: seven days, configurable. Reissuing invalidates the earlier token without losing the intent or booking history. Revocation/expiry prevents new submissions. Show minimal order reference/context; do not expose other orders, internal notes, payments or credentials. Exclude token pages from indexing and analytics capture; avoid token leakage in logs and referrers. Use HTTPS, no-store responses, distributed rate limits and a restrictive referrer policy.

Public access is limited to this shipping intent. The server fixes direction to outward and workshop to the configured origin. Customers cannot choose arbitrary orders, origins, AWBs, service codes, COD amounts, prices or parcel dimensions through submitted fields. Validate booking eligibility again when submitting; cancelled orders/revoked intents cannot book even if a page was already open.

Fields: recipient name, mobile, address lines, PIN, city, state, optional landmark and optional email where carrier/account requirements allow. Normalize Indian phone numbers consistently. Keep city/state editable if lookup fails. Show the confirmed address and COD collection amount (if any) before submission.

States: address form → review → booking in progress → booked with AWB → pickup awaited / tracking. On exception: “Your address is saved. Our team is arranging delivery.” Never claim dispatched or promise an ETA without carrier evidence. Workshop operators download/print labels in the CRM; recipients do not need a shipping-label action.

An expired link explains how to request a replacement. A successfully consumed link can show a scoped booking status until its read access expires; repeat POSTs return that operation, not a new booking. Address edits are permitted before submission; after booking they require staff review and do not overwrite the immutable shipment address.

## Data and API work

Add a `shipping_intents` record with order/brand, outward direction, origin/profile snapshot, provider policy, declared value, payment method/COD amount, eligibility, address revision and linked operation/shipment. Add `shipping_address_links` with token hash, intent, expiry, revoked/submitted timestamps and creator. Keep private address data under existing CRM access/retention controls.

Version the intent: if staff change COD, parcel or origin after link issuance, invalidate or revise the link and require the customer to review the current summary. Atomic submission checks the revision to avoid booking stale terms.

Proposed admin APIs:

- `POST /orders/{id}/shipping-address-links`: prepare/reuse an eligible outward intent and return its unique URL.
- `POST /shipping-address-links/{id}/revoke`: revoke outstanding submission access.
- `POST /shipments`: direct CRM booking through the same intent/orchestrator.
- `GET /shipment-operations/{id}`: durable progress and error state.
- `GET /shipments/{id}/documents/label`: authenticated PDF download.
- Admin AWB import/inventory endpoints: explicit allocation list, remaining count and audit history.

Proposed website routes:

- `GET /delivery/address/[token]`: minimal intent summary/form; GET must never book or reserve a docket because link previews and bots may visit it.
- `POST /api/delivery/address/[token]`: validate/review revision and commit address plus one booking operation.
- `GET /api/delivery/address/[token]/status`: only the linked intent's progress.

The Next.js server proxies to narrow backend public-token APIs; a website API key alone is not authorization to choose a CRM order. Use the token for ownership, and authenticated agent access for admin operations. Never send DTDC keys to the browser.

## Booking and inventory

Known inventory: `7X123270319`–`7X123270348`, inclusive. Import `319` as used, and `320`–`348` as the 29 user-reported available dockets. Preserve the full strings and prevent reimport from resetting used/reserved states. Never generate numbers beyond this allocation. Low-stock threshold should be configurable (initial suggestion: five).

Lock the order/intent and enforce one active outward shipment per order across the customer form and CRM button. Reserve one compatible AWB transactionally; use a durable operation/outbox so a queue outage does not lose submitted addresses. Do not reserve AWBs on link creation or form viewing. Match retries by intent/operation, not a browser-generated token alone.

DTDC booking uses the verified domestic v2 endpoint and configured `B2C PRIORITY` service for this tested account/product. Store actual parcel/financial data; ₹3,999 was the test shipment's value, not a universal default. A predefined 300 g / 15 × 10 × 5 cm profile can be offered for applicable parcels but must remain editable.

After acceptance, mark AWB used; schedule tracking and label retrieval. Persist request/response audit without credentials. A label-sync delay is pending, not a failed booking. Timeouts or worker crashes after possible submission enter reconciliation; never blindly retry or fallback. Cancellation does not automatically make a docket available again.

Documents are retrieved server-side and privately cached; dashboard download and print bridge use the same document service. Record booking, label and pickup states separately.

## DTDC preference and Shiprocket fallback

DTDC is default; manual Shiprocket selection remains available. Automatic routing needs verified carrier coverage, not India Post PIN lookup. Supplied docs currently contain no DTDC serviceability endpoint.

For launch, staff can issue an auto-book link with an explicitly chosen provider/service for a known route. With auto-routing enabled, verified unsupported DTDC routes may choose Shiprocket under an agent-configured courier/budget policy. Unknown coverage is saved for review unless staff explicitly select DTDC for that intent. A generic outage, service-code mismatch, low AWB stock, or ambiguous booking result must not trigger a second carrier booking.

When stock is exhausted, keep the address and show “awaiting shipping arrangement” in CRM. Alert staff; do not invent another docket or silently change provider. No automatic customer-to-workshop route is enabled.

## Delivery sequence

1. **Backend foundation:** additive provider fields, outward intent/link tables, AWB inventory, operations/outbox, origin snapshot and document storage. Retain legacy Shiprocket fields and read paths. Store configuration securely; import the confirmed inventory idempotently.
2. **DTDC workflow:** tested request adapter, transactional allocation, semantic response checks, reconciliation, delayed-label worker and tracking normalization. Verify Shiprocket behavior through the same orchestration boundaries without requiring its wallet or pickup nickname for DTDC.
3. **CRM controls:** provider selection/defaults, Create/Copy address link, address/link status, direct booking, AWB and label download/print, inventory counts and review queue. Bind customer-submitted addresses and shipments to the exact order. Do not mark an order physically shipped on AWB assignment.
4. **Customer page:** distinct token route, mobile address/review form, automatic submit-to-book, progress/status recovery, expiry/revocation and clear exception copy. Keep carrier implementation details out of customer-facing copy.
5. **Integration checks:** use mocked carrier responses for booking/retry failure tests; use existing test docket only for authorized read-only verification. Any additional production test consumes a real allocated docket and must use an intended shipment, not a disposable duplicate.
6. **Rollout:** preview/staging verification first, then CarbonCraft-only feature flags for outward CRM booking and address links. Existing provider tracking/labels continue if new-booking flags are disabled. Do not bulk send links or enable WhatsApp messages as part of rollout unless separately requested.

## Acceptance checks

- Correct order's link collects its address and creates exactly one outward shipment.
- Double-click, page refresh, second tab, CRM click and customer click racing each other cannot create duplicates.
- Concurrent orders cannot allocate the same docket; inventory reimport preserves use history.
- Docket `319` is never available; stock exhaustion creates a review item without carrier submission.
- Correct recipient/workshop, parcel, declared value and explicit COD reach the API; client tampering cannot alter server-owned fields.
- Submitted address survives queue failure, carrier rejection and sync delay.
- Accepted booking plus pending label resolves to PDF readiness without rebooking.
- Ambiguous booking remains under reconciliation; no Shiprocket fallback until non-acceptance is established.
- Expired/revoked/wrong-order tokens cannot mutate shipments; token GET and link previews have no side effects.
- Labels and tracking appear in the intended CRM order; existing Shiprocket downloads/printing still work.
- Customer success copy distinguishes booking from physical dispatch; customer-to-workshop booking is unavailable in this new flow.

## Completion boundary

This phase is complete when a CRM agent can issue an outward address link, a customer can submit it once, and the CRM displays the resulting DTDC AWB, delayed label, printable PDF and tracking without manual copying. Confirmed serviceability-based fallback can be enabled when coverage data is available. Reverse/customer pickup is deliberately deferred.
