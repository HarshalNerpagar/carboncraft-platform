# Decisions before implementation and rollout

29 September 2026. Questions here record unresolved facts and choices; they did not block completion of the read-only audit.

## Already directed by the founder

- Audit, build memory, and discuss architecture before building the agent.
- Use the existing Codex subscription for the pilot; paid API migration can come later.
- Improve sales, design guidance, follow-ups, order creation, and support together.
- Aim for natural contextual Hinglish/English and accountable business behavior.
- Expanded brief: WhatsApp first; Instagram conversation automation later. Connect existing growth, support, order and courier systems; minimize routine support handoffs and track physical workshop events. Parallel discovery explicitly authorized.

## Resolve first

| Decision | Evidence needed / proposed default |
|---|---|
| Authoritative price rules across channels | Reconcile storefront, WhatsApp catalogue, custom surcharge, bulk pricing, and existing customer quotes into one backend contract. Existing accepted quotes need explicit grandfathering rules. |
| Fulfilment charges | Founder confirmed optional inbound pickup ₹400 and free finished-card return courier; customer envelopes and attaches label. Remaining: serviceability/collection cutoffs, exact booking/payment readiness and exceptions; UAE rules remain separate. |
| Discount authority | Founder granted maximum ₹500 card-price concession; ₹400 pickup separate. Working premade floors ₹2,499/₹2,999, with disclosed typo interpretation. Standard TapNpay quote; no proactive offer. Remaining: stacking/multi-card rules and unit economics for profitability measurement. Do not re-request the granted authority. |
| Product claim register | Production validates chip/tap/swipe/ATM compatibility, materials/weight/finish, feasible artwork, and relevant limitations. Do not inherit universal claims from marketing copy. |
| Delivery and remedy promises | Confirm achievable lead times, warranty period, approved compensation, refund decision/execution owner, and whether advertised auto-refunds are actually implemented. Track commitments instead of inventing dates. |
| Task ownership | One workshop person currently, possibly two later; founder willing to have steps recorded. Map actual staff accounts, coverage and escalation timing. Use internal action tasks without transferring the whole chat unless a human explicitly takes over. |
| Follow-up policy | Approve cadence, local quiet hours, opt-in/opt-out handling, permitted templates, and sales versus service reminders. Proposed cap in PLAYBOOK.md needs approval. |
| Subscription runtime eligibility and capacity | Confirm applicable provider conditions for this use, then measure the selected model/interface on replay and shadow workload. No assumed unlimited service or automatic paid fallback. |
| Sensitive engraving-data flow | Verify collection, access, retention/deletion, and fulfilment handoff outside model context. Do not copy historical plaintext card collection. |
| Pilot scope | Choose initial supported brands/markets, languages/media, opening cohort, success targets, and individually enabled actions. Proposed starting scope: CarbonCraft India text plus approved-media retrieval, with other cases handed over. |

## Practical sequencing

First reconcile the commercial rulebook and select historical replay examples. Next implement the model-independent quote/action contracts and durable ownership/task controls. Then connect the Codex adapter in offline/shadow mode. Only after the checks pass should the selected customer cohort receive replies.

Avoid rebuilding the dashboard or replacing working payment/logistics systems wholesale. The useful additions are a clear business-policy boundary, reliable context, narrow actions, and visible accountability.

## Discovery update after expanded brief

Read the focused audits linked from README.md. Address completion currently does not trigger order-bound pickup; standalone pickup and managed outbound workflows are separate. Pickup entitlement, shipment legs and physical readiness need explicit state. Growth's canonical paid-acquisition booking predicate is stricter than the initial support census. VPS model discovery completed without inference; image generation is documented/enabled locally but not end-to-end integrated, and no voice transcription path was identified.

The founder answered the initial questions; current rules are in [COMMERCIAL-RULES.md](COMMERCIAL-RULES.md). Optional inbound pickup is ₹400, return shipping is free, customer envelopes/labels the original card, staff can record workshop steps, and exceptions should appear with actionable summaries in the existing dashboard. A ₹500 card discount is authorized, with pickup excluded. Model selection remains an engineering evaluation task.

New requested scope: capture high-intent payment-stage checkout exits and recover eligible customers; add an operations desk for damage/loss, unusual designs, urgent delivery and workshop tasks. Read the focused checkout and operations audits before implementation. Current India checkout collects address after payment, so do not promise an address/contact record for every abandoned checkout.

Latest payment direction: prefer existing official WhatsApp payment requests/links rather than manual QR collection. The mechanism exists but must be corrected for native receipt replay, amount mismatch and scoped payment purpose/brand before autonomous use. See PAYMENT-FLOW-2026-09-29.md. This source finding changes implementation priority: payment-accounting correctness precedes automatic collection/pickup release.

Latest rollout direction: test the new agent first with the founder's personal WhatsApp as the sole recipient on the existing CarbonCraft sender, then replace the old automated flow when ready. Exact test recipient has been supplied and saved privately in `output/customer-support-pilot/recipient.private.json`; no need to ask again. Pilot/live actions remain disabled. Native Flows/payment availability, Meta billing, current identity/API compatibility and pilot/cutover checks are documented in FOUNDER-PILOT-PLAN.md and the linked current Meta research. Do not disable the old customer flow during research or founder-only setup.

## Known gaps requiring further audit

- Original image/voice content and external calls were not inspected; tool availability on the VPS is unproven.
- The 165 noncaptured-but-verified payment records were not independently bank-reconciled.
- Actual cost/margin data, customer opt-in provenance, live template inventory, and a complete delivery/warranty claim register were not established in this pass.
- Website policy wording is not evidence that all promised automation exists.
- Historical case review is targeted, not a statistically representative quality assessment of every employee or conversation.
- Infrastructure/tool security, cross-brand authorization, and end-to-end refund/production behavior need focused implementation review before the agent can act through them.

Record new decisions below with date, decision maker, scope, supporting source, and policy version. Do not silently turn a proposal into an approved rule.
