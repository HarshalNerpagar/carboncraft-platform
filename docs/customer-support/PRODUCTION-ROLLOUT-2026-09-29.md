# CarbonCraft sales/support production rollout

The founder authorized rollout beyond the personal test number on 29 September 2026, then confirmed the subscription is Pro 20× and requested automatic return to the existing WhatsApp flow when its allowance is exhausted. This supersedes the older founder-only scope notes once the explicit production gates are enabled. The founder also authorized one separate ₹1 payment callback test on the existing personal test number.

## Conversation and commercial behavior

Default to “metal card”; use “Classic metal card” only for a useful comparison with TapNpay. Avoid bare “Classic” and em dashes in customer messages. Keep replies short, spaced and professional. Routine security reassurance mentions PIN and OTP. Engraving details belong in the secure order form, never the inference context; credential redaction remains active.

Explain the advance when the customer asks to pay: ₹1,000 for normal metal cards, ₹2,000 for TapNpay, with optional ₹400 full-service pickup separate. The approved calculator remains authoritative for the selected design, service, discount, pickup and payment plan. Remaining advance-plan balance is due when the card is ready, before dispatch. COD is available with the existing 20% surcharge on the remaining card balance. Do not silently select it or hide its cost.

A confirmed quote creates a pending ordinary CC dashboard order and a real hosted Razorpay payment link sent through WhatsApp. Address collection is after payment. A signed webhook plus independently fetched provider payment/link records must verify identity, amount, currency and capture status before a single ledger credit. A verified advance sends the existing secure card/delivery-details link and creates a staff production-review task. Submitted secure details confirm the order. Engraving, pickup and dispatch still require actual workshop actions and design approval. Historical founder orders remain held.

The ₹1 probe is a separate, explicitly labelled CCP-PROBE record with fulfilment held. It tests the same hosted-link, signed callback, fetched receipt and durable acknowledgement path, but does not reserve a card, satisfy a normal advance, send a card-details link or change the older pending founder payment. It cannot be created by model output or repeated blindly.

## Ownership, limits and follow-ups

Fresh inbound after cutover on the existing CarbonCraft India WhatsApp channel is eligible. Existing assigned, human-owned, opted-out, closed or ambiguous-delivery conversations are not automatically reclaimed. Every message destination is resolved from the locked conversation and customer. New messages supersede old queued model replies; a six-second grouping delay handles bursts. Two bounded chat workers and a separate single image worker share one subscription circuit.

On verified subscription exhaustion, eligible conversations move to the existing deterministic WhatsApp flow. Human-owned chats and sensitive payment/design/ambiguous-send cases go to staff instead of restarting checkout. Old-flow outboxes and AI outboxes cannot both own a chat. A fresh healthy quota report and a new customer message are required before a fallback chat resumes AI. Authentication failures are staff incidents, not subscription fallback. There is no paid API fallback.

The model records a reviewable assessment of buying intent, heat, goal, reason and next action. Staff can override it. A later customer decline or move into support vetoes sales follow-ups even if an earlier staff review was hot. Heat is a judgment, not a measured conversion probability.

Initial automated follow-ups are deliberately bounded: one relevant check-in per unanswered exchange for warm/hot buying or browsing leads. Hot leads wait two hours; warm leads wait six. Sending is restricted to 09:00–20:00 IST and a conservative 23-hour window from the genuine customer inbound. Payment, newer inbound, opt-out, staff takeover, active design work, ineligible review or loss of scope cancels sending. Outside-window opportunities are shown for review; approved-template campaigns and checkout-abandonment capture remain separate work.

## Operations desk and capacity

The existing `/agent-pilot` route is renamed **Sales & Support**. It shows conversation ownership, intent, reasoning, next action, follow-up plan, verified order/payment facts, secure-details completion, design status, staff tasks and reply audit. Staff can take over, resolve tasks with an outcome, review leads and cancel follow-ups. Quota fallback and staff escalation are visually distinct. Counts refer to the current page of up to 100 conversations.

The confirmed 20× tier is stored separately from actual account-reported allowance. Ten observed Astra pilot replies averaged approximately 14,868 input and 229 output tokens, with median inference 8.8 seconds. This is a small pilot sample, not a daily production capacity promise. Actual account limits, shared development usage and image work determine available capacity. Daily text-token usage and subscription window percentages are shown separately; cached input is a subset of total input. The worker reports sanitized account limits and does not expose account credentials.

## Verification and deployment evidence

Baseline working pilot committed as `8d78c1a` before these changes. Initial production suite: 130 backend checks plus 29 offline worker/design/circuit checks. Five no-send Astra examples covered advance payment, COD, security concern, ATM/tap comparison and contextual follow-up; all validated against the strict schema and trusted price rendering. The dashboard passed desktop/mobile browser action checks with synthetic customers and no external sends. Subsequent fallback/probe tests and the final rollout result are recorded in SESSION-STATE.md.

Private backups and model/browser evidence are under the ignored `output/customer-support-pilot/production-rollout/` and `agent-desk-2026-09-29/` directories. Do not stage credentials, real customer exports or database backups. Additive migration: `customer_pilot_production_001` after `customer_pilot_designs_001`. Back up settings, worker files, database and deployed image references before cutover. Preserve the old flow configuration for quota fallback; control dispatch by conversation ownership rather than globally enabling two responders.
