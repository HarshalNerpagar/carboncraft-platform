# Growth and customer operations integration

29 September 2026, Asia/Kolkata. Read-only source/runtime audit and proposed integration. No advertising, customer messages, services, database records, model calls or scheduled tasks were changed. This document does not activate the previously deferred customer-journey architecture.

## Founder direction and existing ownership

The founder describes two acquisition channels: organic Instagram/YouTube and paid marketing. Approximately 16,000 Instagram followers and 100,000 YouTube subscribers are **founder-reported in this conversation, not freshly externally verified**. WhatsApp is the immediate operating priority; Instagram conversation automation comes later. The business should retain one coherent customer context from enquiry through payment, incoming-card logistics, production and outbound delivery.

The existing ownership boundary is useful and should remain:

| System | Responsibility |
|---|---|
| `/opt/carboncraft` | Authoritative customers, conversations, orders, payment evidence, fulfilment and support actions. |
| `/opt/carboncraft-ads` | Meta access, acquisition experiments, derived reporting, creative evidence and growth decisions. |
| `growth.carboncraft.in` | Growth dashboard; cached reporting is not an autonomous salesperson or a continuously reasoning Codex process. |

## Verified foundations

The relevant project skill is [carboncraft-growth-operator](/opt/carboncraft-ads/.agents/skills/carboncraft-growth-operator/SKILL.md). It requires reading the latest [growth instructions](/opt/carboncraft-ads/AGENTS.md) and [current state](/opt/carboncraft-ads/docs/CURRENT_STATE.md), checking source freshness/account/brand/windows, separating payment certainty from acquisition evidence, and using existing authorization and audited execution controls for ad changes. It explicitly says scheduled collectors do not mean Codex independently wakes and reasons.

The growth API service was active/running at inspection; its read-only health response reported the dashboard installed and CAPI disabled. Existing dashboard-refresh and acquisition-guard timers were active. The snapshot file was updated at **29 September 00:33:07 IST**, with no recorded source error in its five source envelopes. These checks establish runtime availability, not independent verification of every source value or fresh Meta delivery. No collector or guard was manually run.

Latest recorded advertising mandate: the P27 launch on 27 September has India D02 configured at ₹4,000/day across six ads, with UAE and WhatsApp acquisition paused. A 28 September receipt records a restart of two preparing ads. This is dated repository evidence, **not a fresh Graph status/budget audit and not new spending authority**. Current campaign decisions must return to the growth project's latest mandate and verified live settings.

Existing useful components:

- CRM native WhatsApp/Instagram ad referrals preserve source IDs, supplied click identifiers and append-only referral observations. Prefill text is a weaker, editable signal. No referral signal means **unknown acquisition**, not proven organic.
- Website checkout carries saved paid-entry identity. Growth reconciliation validates it against registered campaign identities, otherwise considers eligible recent WhatsApp evidence. It preserves direct/inferred/unknown distinctions.
- The V2 growth dashboard reads an atomic cached snapshot; ordinary dashboard reads do not call Meta or alter ads. The API also has a separate authenticated deposit-event write route; it is not a customer-support tool.
- The existing [customer-journey evidence design](/opt/carboncraft-ads/docs/architecture/CUSTOMER_JOURNEY_EVIDENCE.md) already proposes durable checkout intent, append-only touches, explicit identity links, receipt events and order timelines. It was explicitly deferred on 27 September. Reuse and reconcile this design rather than introduce a competing attribution ledger.
- Creative portfolio stages are dated investment decisions, separate from actual delivery and observed assistance. Moving a dashboard stage does not authorize a campaign mutation.

## Important measurement distinction

The support audit's **252 recorded verified-positive initial-payment orders** use a broader historical evidence definition than growth's canonical acquisition-booking query. Do not substitute 252 into a growth CPA calculation or imply all 252 have reconciled provider captures.

`growth_measurement.booking_evidence_sql` additionally checks expected amount, currency/brand, exact captured provider evidence **or** explicit staff-verification conditions, and separates refund-review orders. It counts one earliest qualifying initial receipt per order; subsequent balance payments are not additional acquisitions. It keeps INR/India separate from international orders. The support and growth views need explicit evidence-tier labels and a reconciliation report, not silent denominator changes.

Likewise, an ad may introduce a buyer, another creative may be observed in the payment session, and WhatsApp may resolve an objection. These can all be true for **one order**. They do not establish causal credit or justify counting three conversions. Unknown attribution is distinct from unpaid, failed or organic.

## Gaps that matter to the operating system

| Gap found in source/design evidence | Practical consequence |
|---|---|
| Website keeps a single seven-day paid first touch; session UTMs can remain frozen within a session. | Later creative assistance is incompletely represented. Do not force the whole journey into the first creative label. |
| Qualification catalogue links lead to `/designs` without a durable checkout bridge. | A useful WhatsApp interaction can disappear from checkout attribution. A forwarded link also cannot prove the opener is its original recipient. |
| Payment recovery may depend on a 48-hour Redis cart stash for original acquisition context. | Money may be recovered while journey context is missing. Persist validated checkout intent durably before payment creation. |
| Growth reconciliation returns one attribution projection and discards the input touch list from that output. | The support timeline should consume canonical events and original referral records, not mistake the reporting projection for complete customer memory. |
| Different dashboards use different paid-order predicates. | Agents must ask payment services for state, never infer payment from a marketing label or a customer screenshot. |
| Conversion-only reporting ends too early for the founder's goal. | Track pickup completion, card receipt, production approval, outbound dispatch, balance and refund/support outcomes alongside first advance. |

These are source-based findings and existing design gaps; this review did not re-audit every live payment or original media asset.

## Proposed integration contract

Use the CRM as the transactional source of truth and publish a derived growth projection. Each relevant event should retain `brand_id`, customer/conversation/order references where known, a producer event ID, occurred/received timestamps, event version and evidence origin. Use exact IDs and scoped access; no name guessing, phone-suffix matching or exposure of card data to growth analytics.

The support agent should receive a compact, read-only acquisition context: observed entry source, exact referred creative when known, promised offer/version, relevant design asset and evidence confidence. This lets it continue the customer's actual interest without asserting “you saw this ad” when that is uncertain. Catalogue recommendations should follow stated taste, service compatibility and budget, not assumed wealth from the creative clicked.

Support should produce structured operational facts such as:

1. Customer chose a design/service, asked a compatibility question, or identified a blocker.
2. Versioned quote offered; checkout initiated; provider/staff payment evidence received.
3. Pickup address confirmed; booking attempted/accepted; collection missed; parcel received by the workshop.
4. Production/design approval pending or confirmed; outbound shipment booked; delivery exception; balance/refund state.
5. Follow-up agreed, completed, declined or suppressed because the customer has already progressed.

Each fact needs its real evidence and owner. An AI-inferred objection is a revisable hypothesis; customer-confirmed preference is different; courier acceptance is not physical collection. Private chat/media remain in the CRM. Growth gets scoped aggregate trends and exact receipt/attribution identifiers only where necessary.

The business learning loop becomes: **acquisition promise → customer question → resolved blocker → verified payment → fulfilled order → measured contribution**. For example, repeated questions about full-service card collection should inform both accurate ad messaging and the pickup workflow; they should not merely trigger more discounts. Discount cost, paid acquisition cost, fulfilment cost and refunds must eventually meet in an order-level economic view.

## Authority and rollout boundaries

- Customer-service execution, ad-spend execution, public publishing, refunds and production approval have distinct scopes. The support runtime should not possess Meta mutation credentials or broad growth-shell access.
- Support queue pressure may be reported to growth. It must not silently reinstate WhatsApp pause rules the founder previously rejected. Changes to ad controls require the applicable growth mandate.
- Do not enable CAPI, duplicate schedulers, or alter the current attribution model merely because an agent pilot begins.
- Start with read-only context and matched outcome reporting. Then add durable checkout/order linkage and operational events alongside tested support tools. Implement the larger touch/identity graph incrementally when its scope is explicitly selected.
- Evaluate the agent within comparable mature acquisition cohorts. Changing ads, prices, discounts and conversation behavior simultaneously makes conversion changes difficult to interpret. Essential correctness fixes should not be withheld from a control group.

## Source map

- [Growth operator skill](/opt/carboncraft-ads/.agents/skills/carboncraft-growth-operator/SKILL.md), [current mandate](/opt/carboncraft-ads/AGENTS.md), [current state](/opt/carboncraft-ads/docs/CURRENT_STATE.md).
- [Growth architecture](/opt/carboncraft-ads/docs/GROWTH_ARCHITECTURE.md), [journey evidence architecture](/opt/carboncraft-ads/docs/architecture/CUSTOMER_JOURNEY_EVIDENCE.md), [creative portfolio policy](/opt/carboncraft-ads/docs/CREATIVE_PORTFOLIO_SYSTEM.md).
- [Cached API and separate deposit route](/opt/carboncraft-ads/src/carboncraft_ads/growth_api/main.py), [attribution projection](/opt/carboncraft-ads/src/carboncraft_ads/growth_api/attribution.py), [dashboard presentation](/opt/carboncraft-ads/src/carboncraft_ads/growth_api/dashboard.py).
- [Canonical growth receipt query](/opt/carboncraft/backend/app/services/growth_measurement.py), [native referral capture](/opt/carboncraft/backend/app/services/ad_attribution_service.py).

No raw customer records, tokens or private configuration values are included in this memory.
