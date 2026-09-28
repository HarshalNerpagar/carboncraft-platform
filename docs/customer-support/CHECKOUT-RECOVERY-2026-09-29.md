# Checkout recovery and customer intent

29 September 2026. Read-only source audit and proposed integration following the founder's instruction to capture customers who progress toward payment. No website, service, database, payment-provider setting, or customer message was changed. This review did not query live abandoned-payment counts or provider contact availability.

## Finding

The founder's commercial point is correct: choosing a design and attempting payment is a stronger observed signal than a casual visit. Current source already records some funnel events and a temporary cart, but does not turn these into durable, contactable recovery cases.

One important detail changes the implementation: **the current CarbonCraft checkout is pay-first**. It intentionally collects neither phone nor address before opening Razorpay. Razorpay collects contact during payment; the website asks for delivery details after a verified result. Consequently, many visitors leaving before payment are anonymous to the CRM. We cannot promise to recover every such visitor through WhatsApp, and a customer abandoning the address form is potentially an already-paid customer needing fulfilment help.

These findings describe the checked-out source, not a new deployed-browser verification. Older storefronts and manually created orders can follow different sequences.

## Current foundations and gaps

| Stage | Verified source behavior | Operational consequence |
|---|---|---|
| Select a design/service | Checkout derives design, tier, service and plan from URL/state; pickup is an optional local toggle. [Checkout](/opt/carboncraft/new-website/app/checkout/page.tsx:73) | Useful preference evidence, but a page view does not identify a reachable person. |
| Enter checkout | Emits `checkout_started`; clicking pay emits `payment_started`. [Checkout](/opt/carboncraft/new-website/app/checkout/page.tsx:111), [payment click](/opt/carboncraft/new-website/app/checkout/page.tsx:166) | Some funnel recording already exists. Do not report this as zero tracking. Events are observations, not proof that payment was attempted at the provider. |
| First-party analytics | Browser sends session/path/UTM/metadata through `/api/track`; backend stores best-effort `website_events`, with daily-rotating visitor hash and no customer/order foreign keys. [Analytics](/opt/carboncraft/new-website/lib/analytics.ts:43), [ingest](/opt/carboncraft/backend/app/api/website/events.py:153), [model](/opt/carboncraft/backend/app/models/website_event.py:29) | Useful aggregate reporting, unsuitable as a transactional lead queue or identity proof. Do not add phone/address to generic analytics metadata. Source comments about hashing do not establish legal consent requirements. |
| Start payment | Website sends selected product, prices, pickup flag and acquisition context, explicitly omitting phone. Backend creates the provider order and writes a best-effort Redis cart with 48-hour TTL. [Payload](/opt/carboncraft/new-website/app/checkout/page.tsx:194), [proxy](/opt/carboncraft/new-website/app/api/razorpay/order/route.ts:63), [stash](/opt/carboncraft/backend/app/api/website/orders.py:943), [mint](/opt/carboncraft/backend/app/api/website/orders.py:1656) | Redis preserves payment recovery temporarily; it is not durable checkout history. A provider order is not yet a CRM sale or a contactable lead. |
| Customer identity | Provider collects contact; successful browser callback posts to `/api/orders/create`. Website order builder resolves provider contact if absent; `OrderService` finds/creates the customer during order creation. [Payment adapter](/opt/carboncraft/new-website/lib/checkout/razorpay.ts:144), [contact resolution](/opt/carboncraft/backend/app/api/website/orders.py:994), [customer creation](/opt/carboncraft/backend/app/services/order_service.py:95) | Current flow has no equivalent durable CRM creation on merely opening checkout. An unpaid provider attempt may or may not contain retrievable contact; this was not tested and must not be assumed. |
| Modal closes / phone switches to UPI | Dismissed and processing results become payment-pending; browser has a session-only marker. [Pending handling](/opt/carboncraft/new-website/app/checkout/page.tsx:277), [marker](/opt/carboncraft/new-website/lib/checkout/session.ts:111) | Closing the window is not reliable abandonment. The buyer may be paying in another app. Marker lacks a durable intent/provider attempt link for recovery. |
| Capture recovery | Signed webhook fetches provider evidence, reconciles existing order, uses cart to rebuild otherwise; INR can fall back to flagged placeholder, AED requires original cart. [Reconciliation](/opt/carboncraft/backend/app/api/webhooks/razorpay.py:90), [capture/cart](/opt/carboncraft/backend/app/api/webhooks/razorpay.py:140), [retry response](/opt/carboncraft/backend/app/api/webhooks/razorpay.py:377) | Reuse this path. A late capture must cancel recovery sales tasks and become an order/support task. Keep currency-specific behavior. |
| Address form | Catalogue buyer is routed to details after success; form values remain React state until explicit save to `/api/orders/complete-details`. [Routing](/opt/carboncraft/new-website/app/checkout/page.tsx:245), [fields](/opt/carboncraft/new-website/app/checkout/details/[order]/page.tsx:50), [save](/opt/carboncraft/new-website/app/checkout/details/[order]/page.tsx:131) | A form exit may lose unsaved fields, but the paid order can already exist. Queue “complete delivery details,” never a new discount/payment request. |
| UAE checkout | Also explicitly pay-first, separate AED reservation and details path. [UAE](/opt/carboncraft/new-website/components/uae/UaeCheckout.tsx:82) | Keep country/currency/offer policies distinct; India discount and pickup rules cannot be copied across. |

No explicit recovery-message opt-in field was found in the reviewed India/UAE checkout components or website order schema. This is a bounded source observation, not a claim that no consent exists elsewhere in the business.

## Proposed practical integration

Reuse the existing [customer journey evidence architecture](/opt/carboncraft-ads/docs/architecture/CUSTOMER_JOURNEY_EVIDENCE.md:60), which already proposes durable `checkout_intent`, identity links, append-only events and receipt linkage. That earlier design was deferred; this document narrows the next proposed slice rather than activating a competing growth ledger.

1. **Persist an intent before creating a payment attempt.** A server-generated ID binds brand, market/currency, validated design/service, quote/version, totals, pickup choice, known acquisition references and nullable customer/conversation references. A checkout visit can create a minimal anonymous draft; the pay endpoint must commit its validated commercial snapshot before provider creation. Redis becomes a cache of durable state. Avoid treating an anonymous intent as a new CRM customer or sales order.
2. **Represent repeated attempts separately.** One intent can have multiple provider attempts. Store each provider order mapping, status/evidence and timestamps. The attempt records payment purpose, so a balance-payment attempt cannot become a new acquisition lead. Reuse existing order/payment uniqueness and shared browser/webhook builders.
3. **Make customer association explicit.** Existing authenticated order context or confirmed WhatsApp continuation can associate a case. A signed link click proves a link was used, not that its original recipient used it. Retain forwarded-link lineage without merging customers. Do not join anonymous visitors by IP, timing, name, phone suffix or ad creative.
4. **Offer a voluntary way to continue.** Keep the existing low-friction payment flow as the baseline. Add a visible “Save this design / get help on WhatsApp” option carrying an opaque, expiring intent reference; customer sends the message to continue. An optional phone form must clearly state contact purpose and save the agreed permission and its version/time/source. Avoid requiring a full address simply to make a marketing lead. A raw typed number must not reveal any existing account or chat history; confirm association before retrieving private context.
5. **Create an actionable recovery case only when reachable and eligible.** The dashboard can show aggregate anonymous stalled intents separately. A known, permission-eligible case gets an owner, last meaningful action, selected design/service, payment evidence state, unresolved blocker, next action and due time. Unknown contacts are not silently placed on an outbound WhatsApp list.
6. **Recheck at execution time.** Before an allowed recovery message, read current intent/order/payment/consent/ownership state under the same dispatch policy used for other follow-ups. Suppress on captured payment, unresolved payment claim, opt-out, active human ownership, dispute, or newer conversation progress. Existing WhatsApp session/template rules still apply; opening website checkout does not itself open a WhatsApp service window.

The contact and messaging policy is a deliberate product behavior to finalize before implementation; this audit does not establish legal advice or approve a particular outreach template.

## Define abandonment without guessing

Use distinct durable states: `draft`, `payment_attempt_created`, `payment_pending`, `verified_paid`, `recovery_eligible`, `resolved`, `expired`. Failed provider attempt and customer-declined assistance are different events, not interchangeable terminal labels.

An “eligible stalled checkout” means the case has had no meaningful progress for a configured grace period, no verified payment or unresolved payment claim, known permissible contact, and no suppression condition. The exact grace period and message cadence remain proposed settings; no immediate automated discount on modal close. Record actual timestamps and reasons. UI events cannot assert provider capture or provider failure.

Handle these races explicitly:

- Browser closes while UPI capture is arriving: pending, then receipt wins; no second payment request.
- Browser callback and webhook finish concurrently: one order and one initial receipt, both attached to the intent.
- Provider creates an order but response times out: reconcile the known attempt rather than blindly mint another. A retry strategy needs provider-supported identifiers and server deduplication.
- Customer changes design, price or pickup: new quote revision; old payable attempt needs explicit handling. Do not silently apply its receipt to the new amount.
- Several tabs or repeated payment clicks: deduplicate within one intent where evidence allows; unrelated baskets remain distinct.
- Buyer purchased through WhatsApp or MetalExpress: supported exact identity/order evidence resolves or reroutes the case; do not send another acquisition pitch.
- Payment verified but shipping details unfinished: operational completion task, not abandoned sale.
- Details arrive days later, Redis expires or browser storage is lost: durable server intent still supports receipt reconciliation and scoped resumption.
- Recovery worker races with human reply or opt-out: send-time version/owner check cancels the obsolete action.

## Sales behavior and economics

Checkout progression increases observed intent, not proven willingness to pay or automatic discount entitlement. Start by asking whether payment failed or the buyer needs help with the chosen design/service. Do not tell someone who is still paying that they “abandoned” checkout. Offer a resumable selection with a valid, current quote. Use an approved discount only when a real price objection and commercial policy justify it; measure margin as well as recovered orders.

Founder pricing follow-up is recorded in COMMERCIAL-RULES.md: maximum ₹500 off card price, pickup excluded, working premade floors ₹2,499/₹2,999 with a disclosed typo interpretation. Do not invent extra stacking/bulk/UAE rules.

## WhatsApp payment continuation

Founder prefers the existing WhatsApp payment-request/link mechanism over manually shared QR codes. A recovered checkout should resolve its intent and existing attempt/order before preparing the correct advance/full/balance request. Reuse a valid official request where possible; a later website capture must resolve the same commercial intent, not create a second sale. Native WhatsApp Pay and hosted links are distinct mechanisms. Read PAYMENT-FLOW-2026-09-29.md before exposing either through agent tools: legacy pricing, purpose/brand binding, duplicate-event handling and mismatch reconciliation need correction. This preference does not authorize an unsolicited recovery send to an anonymous visitor.

## Verification and rollout proposal

Implement the smallest durable intent/attempt foundation first, then contact capture and dashboard visibility, then shadow recovery proposals. Customer sends are a later capability release, not part of this audit.

Required checks before enabling recovery:

- Existing checkout still works without an optional contact field, and storage refusal does not merge visitors.
- Late capture, duplicate callback/webhook, server timeout, Redis loss and multi-tab retries preserve one correct commercial outcome.
- Anonymous sessions never produce invented contact; forwarded references never expose another customer's data.
- Contact-purpose/opt-out and human ownership changes suppress queued sends immediately.
- Paid-but-details-missing cases produce support tasks with the existing order, not new sales.
- India/UAE, CarbonCraft/MetalExpress, full-service/self-transfer and initial/balance payment remain correctly separated.
- A resumed cart revalidates current quote and pickup entitlement; phone, address, payment credentials and card data stay out of analytics/model logs.

Measure distinct eligible intents, reachable/consented fraction, recovery cases, resolved blockers, verified first-payment orders, opt-outs, wrong-stage sends and contribution margin. Separate anonymous funnel loss from contactable opportunities and paid operational incompleteness. Attribute “recovery-assisted” separately from proven incremental conversions; compare mature cohorts before claiming sales uplift.

No historical recovery volume or expected revenue uplift is asserted in this document.
