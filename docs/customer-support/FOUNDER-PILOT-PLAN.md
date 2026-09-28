# WhatsApp-first founder pilot and cutover plan

29 September 2026. Founder requests current Meta research, a pilot on their own WhatsApp number, then replacement of the existing automated flow for incoming customer conversations. This document is the concrete proposed sequence; no pilot routing, messages or live-flow switch has been enabled.

## Intended customer experience

Customer messages the existing CarbonCraft business number. The assistant remembers that customer's preferences, answers in their chosen language/script, shows a small relevant design shortlist, and retrieves accurate product/order information. Short buttons or a WhatsApp Flow collect structured choices only where useful; the conversation should not become another compulsory menu.

The intended complete journey is:

1. Enquiry and suitable design/service selection in chat.
2. A backend-calculated quote with discount, payment split and separate optional ₹400 pickup fee.
3. Address/pickup details collected in a suitable native Flow if the account/component supports it, otherwise a scoped secure form. For native India payment requests for physical goods, collect the shipping information required by the current payload contract **before** sending payment. Free finished-card return courier is explicit.
4. Accepted quote and official WhatsApp payment request or supported hosted checkout; verified receipt before paid claims. Preserve the current website's separate pay-first journey unless deliberately changing it; do not assume all payment mechanisms use one field sequence.
5. Pickup instructions and label in the conversation, then actual booking/collection/tracking updates.
6. Labelled design preview, approval of its exact revision, and workshop steps recorded by staff.
7. Remaining payment under the selected plan, outbound shipment, delivery and aftercare.

Keep interactions in WhatsApp where supported, but do not promise that a payment authorization screen, label printing or secure sensitive engraving-data collection will never require another surface. Never collect full payment-card numbers, CVV, PIN, OTP or banking passwords through a Flow/chat just to eliminate a browser step.

## Implementation sequence

| Phase | Concrete work | Completion evidence |
|---|---|---|
| 1. Correct business actions | Fix native payment replay/mismatch handling; unify quote amounts/purpose; persist order/intent identity, discount and pickup entitlement; scoped tool permissions | Regression tests for duplicate/wrong receipts, stale quote, paid/pending state and wrong customer/brand |
| 2. Founder-only conversation runtime | Isolated Codex subscription worker, reviewed business context/assets, per-customer durable state, single sender and controlled tools; model comparison on fixed safe examples | No real-customer recipient possible; no cross-customer context; useful Hinglish answers and bounded latency/usage |
| 3. Native journey integration | Test supported WhatsApp forms/selections, design assets, payment-request generation, address/pickup states and workshop task creation | One complete founder journey with observable state at each step; unsupported features get explicit fallbacks |
| 4. Existing-dashboard operations | Owned alerts, concise evidence-linked summary, workshop milestone buttons, partial escalation and full takeover | Staff can receive/resolve a task, confirm a physical step and send an accurate update without rereading full chat |
| 5. Founder acceptance and customer cohort | Scenario tests, restart/recovery tests, shadow comparison and a bounded customer cohort | Zero critical payment/identity/duplicate-action failures; clear takeover and rollback; user-reviewed conversational quality |
| 6. Replace old flow | Disable legacy admissions/sends for migrated scope, switch ownership/router atomically, monitor and expand to all eligible incoming customer chats | Exactly one reply owner; no stale legacy sends; customer context and paid-order tasks preserved |

The first usable milestone is a private founder conversation with correct context, quotes, design retrieval and visible internal tasks. It need not wait for voice transcription, calling or every native Flow component. Conversely, payment and courier actions cannot go live merely because the conversation sounds good.

Checkout recovery is a parallel foundation: save durable intent/payment attempts; distinguish anonymous prepayment exits from paid details-incomplete orders; offer an explicit WhatsApp continuation; follow up only when contact and channel rules permit. Do not hold the basic founder conversation pilot until a full growth-attribution rebuild is complete.

## Your number as test recipient

Use the existing CarbonCraft business sender and exactly one founder-confirmed personal WhatsApp recipient. The founder sends a message to start the test conversation. This does not require replacing/migrating the business sender or turning the personal recipient number into an API account.

The founder supplied the exact recipient through the conversation's input tool. It is saved only in `/opt/carboncraft/output/customer-support-pilot/recipient.private.json` (file0600, directory0700), with pilot and live commercial actions disabled. This is a private planning record, not a deployed router configuration. Bind it to the exact existing CarbonCraft sender/channel during implementation and pin the matched conversation after verified inbound. Do not guess among historical tester records. A text saying “I am the founder” cannot enroll a different sender.

Enforce the allowlist twice: before model/task routing and immediately before any send/action. Unknown/missing identity must not default to pilot. Track provider identity in a way compatible with current WhatsApp identity changes rather than assuming all future events contain a phone number.

During this pilot, normal customer traffic keeps its existing route. Only the founder's selected case bypasses the old qualification flow and optional welcome greeting. Existing human ownership still wins. A fresh explicit test run can reset synthetic scenario state; it must not delete real chat/order history or remove a real customer's opt-out.

The repository has a bounded founder preview implementation, but it is a deterministic qualification preview, not this new agent. Reuse its strict binding and persisted-attempt ideas where appropriate; do not relabel it as a completed AI pilot. Source: `backend/app/services/qualification_preview.py`.

## Test modes and financial/physical effects

- **Conversation simulation:** real messages only to the allowlisted founder, synthetic quotes/orders/tasks with a clear test marker; payment receipts and courier transitions simulated. No charge, collection, refund or production release.
- **Provider integration test:** use provider-supported test environments/assets where available; keep test credentials/state separate. Do not assume a Meta test business number supports the same native payment/account features as the live number.
- **Controlled live verification:** only when the precise amount/recipient/order or parcel/action is selected and authorized. Confirm actual provider status and reconcile any charge; do not fake a ₹1 purchase as evidence that normal pricing/deposit flow works.

Mark test business records/events so they never enter sales totals, growth attribution, CAPI, staff commissions, fulfilment queues or real follow-up campaigns. Record dry-run versus live action in the dashboard and audit trail.

## Founder scenario checklist

Exercise short Hindi/English/Hinglish messages; script preference; typos; several messages in a burst; return after a long pause; two different design images; discount request; self/full-service change; pickup selection; customer cannot print the label; payment-modal close; screenshot/claim of payment; duplicate/late success; address correction; unserviceable pickup; design revision after approval; uncertain compatibility; urgent delivery; damaged/lost card; callback request; opt-out; staff takeover and handback; exhausted model quota; worker restart after send/booking timeout.

Images, voice, generated previews and calling each need their own proven capability. Until a capability passes a safe test, display a specific processing/exception state and route the necessary task. Never claim a voice note or video was understood when only its metadata was received.

Measure answer quality, missed questions, unsupported claims, wrong actions, useful response time, human intervention and subscription/channel usage. Test at least two isolated customer fixtures for leakage even though only the founder receives live pilot messages. Owner testing is necessary but cannot alone prove performance across the full customer population.

## Replacing the current flow without competing replies

Current qualification has an explicit `SystemSettings.qualification_flow_live` switch, cohort admission checks and dispatch-time checks. Worker processing also checks enabled status. The optional first-touch greeting is a separate webhook path. Disabling one entry path is not a complete migration plan. Source: `qualification_live.py:35–58`, `:375–409`, `:510–543`; `backend/app/api/webhooks/whatsapp.py:434–436`, `:476–484`, `:614–618`.

At cutover:

1. Save current configuration and record selected scope, timestamp and router version.
2. Stop legacy enrollment for that scope; suppress/cancel its queued messages and first-touch greeting. Reconcile in-flight/unknown sends rather than resend them.
3. Set one route/owner under the existing conversation lock. Preserve explicit human-owned, opted-out and closed cases. The eventual “all incoming” target means the router handles every event correctly, not that it overrides human takeover or sends to everyone.
4. Migrate compact factual context/open promises from old sessions; do not replay old menus into the new conversation.
5. Keep payment, courier and delivery webhooks active. These are operational evidence streams, not the obsolete chat flow. Route their notifications through the same ownership/outbox checks to avoid duplication.
6. Verify founder and controlled customer cases, monitor failed/unknown sends, pending payments, missed tasks, quota and billing. Expand scope when observed behavior passes the gates.

Rollback immediately blocks new autonomous sends/actions, preserves inbound events and existing commercial state, and exposes unresolved work to staff. Re-enabling the old flow must not replay obsolete pending messages or reset ownership. Already accepted provider requests may need reconciliation; a toggle cannot recall them.

## Account readiness and current Meta research

Use META-RELEASES-2026-09-29.md, WHATSAPP-NATIVE-JOURNEYS-2026-09-29.md and WHATSAPP-ROLLOUT-RULES-2026-09-29.md for checked sources, release dates, availability limits and verification gaps. Required account checks include supported API version, business/phone eligibility, native-payment configuration, Flow publication/test capability, templates/permissions, billing and channel quality. No live account-wide change is implied by public documentation.

Time-sensitive: Meta's current non-template pricing page says service and in-window utility messages become chargeable on 1 October 2026, and affected accounts need a payment method by 30 September. The main pricing page also announces a free monthly tier of **1,000 service messages per business phone number**, plus applicable free-entry exceptions. Both official pages were independently retrieved in this audit. Do not describe every service message as charged or assume unlimited free replies. Codex subscription usage and Meta channel charges are separate. Actual account billing state/rate was not inspected. [Non-template pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages?locale=en_US), [main pricing and allowance](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing?locale=en_US).

Local source hardcodes Graph v18.0 for generic messaging and v21.0 for native payments; treat version centralization/migration as a compatibility task with contract checks. Do not upgrade live endpoints blindly or infer a current outage solely from the source string.

No fixed delivery date or claim of a ready/live agent is made. The next implementation milestone is the isolated founder pilot and its action contracts, followed by the gated cutover above.
