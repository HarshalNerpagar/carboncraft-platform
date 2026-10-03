## Founder update, 3 October 2026: catalogue and pricing ownership

Production authorized. Bulk/multi-card quotes belong to the team; Mira can still help with designs and other questions. Pickup is ₹400 per separate collection, including multiple cards/orders collected together from one address. Separate dates/addresses are separate ₹400 pickups. Cross-order pickup accounting is coordinated by the team until grouping is implemented. See COMMERCIAL-RULES.md for authority and CATALOGUE-2026-10-03.md for delivery and Meta status.

# Durable business memory

Recorded 29 September 2026. This is an internal project memory, not a customer-facing policy.

## Current founder direction — 3 October 2026

4 October update: **automatic handback is deployed and enabled** (02:14:45 IST). Mira is the default handler with temporary manual control: 15-minute inactivity handback plus 2-minute unanswered-customer rescue without genuine human work. Private coaching retains ownership; assigned teammate remains accountable. Explicit human-only holds/requests, STOP and uncertain operations remain protected. Inbox shows timers/reasons and Agent Pilot has a waiting queue. [Architecture and release evidence](AUTO-HANDBACK-2026-10-04.md), source `18d52c2`. Classify prior manual sessions on fresh inbound; do not bulk replay old requests. Controls and due checks use no extra model calls.

The discovery/pilot-only wording below records the original phase. Production is now authorized and active; use [SESSION-STATE.md](SESSION-STATE.md) for the actual deployed version and rollback.

- Mira remains the customer-facing handler while staff ask private questions, prepare drafts/actions, save chat guidance or record outcomes. Those operations do not imply human takeover. Direct inbox replies and explicit takeover/pause remain separate control actions.
- Continue should act in one click. Retain review of the actual customer reply or backend action before it is sent/executed; do not add another Continue confirmation.
- Founder approved learning reviews **every three days for the first two weeks, then weekly**. Compare actual customer conversations, private staff instructions, human interventions and verified outcomes. A sent draft, open task or pending order is not a conversion or proof of completed work.
- Keep approved business facts, per-customer memory, and reviewed general lessons distinct. Learn useful reasoning principles rather than fixed replies. Historical staff replies are evidence, not automatically correct policy. Do not promote customer-specific concessions or unverified claims globally.
- Keep runtime guidance relevant and bounded. The current implementation uses at most three reviewed lessons and no added model call per ordinary turn. Scheduled reports collect evidence and run a separate bounded analysis of up to twelve redacted cases. Findings, proposed lessons, source links and measured usage are visible in Agent Pilot. Automatic policy publication is disabled.

See [learning architecture](LEARNING-2026-10-03.md), [measured audit](LEARNING-AUDIT-2026-10-03.md) and [coaching mechanism](MIRA-COACHING-2026-10-03.md).

## Founder direction

- Audit and understand the business before building. Improve the complete sales/support journey, including after payment.
- Use the existing Codex subscription for the pilot. No paid OpenAI API fallback without a later decision.
- Aim for natural, attentive, commercially effective conversations in English/Hinglish; understand images and design preferences.
- Remember customer context, handle objections, make buying easy, create orders correctly, and follow up purposefully.
- Consider selective offers for promising leads. Founder has now granted maximum ₹500 card-price discount discretion, with ₹400 pickup separate. Working premade floors are ₹2,499 self-transfer and ₹2,999 full service; see COMMERCIAL-RULES.md for the explicitly disclosed typo interpretation and TapNpay treatment.
- The founder authorizes a future customer-facing agent, but the present deliverable is audit, memory, and architecture. Live rollout remains a separate implementation phase.

## Founder expansion — 29 September 2026

Source: founder's pasted brief, attachment `e8407fc5-d733-4880-8b42-70d90ba437b0/Pasted text.txt`. These are founder requirements/reported business facts, not independently measured results.

- Scope is an evolving business operating system from acquisition through conversation, order, pickup, production coordination, return delivery, and aftercare. WhatsApp comes first; Instagram messaging expansion comes later.
- Acquisition includes organic and paid traffic. Founder reports approximately 16,000 Instagram followers and 100,000 YouTube followers. Organic viewers enter WhatsApp or Instagram; paid activity has an existing growth system at `growth.carboncraft.in`.
- Prefer connecting the existing VPS systems over rebuilding them. Address completion should feed the existing Shiprocket workflow and provide timely pickup instructions/status without an agent remembering each step.
- Self-transfer: prepare the approved card, then send it to the customer's address. Full service: receive the original card through customer-arranged courier or paid pickup, perform the workshop work, then send it back. Payment, design approval, compatibility, and production gates still need explicit definitions.
- Target a small human exception team: founder and/or one support person, rather than growth in support headcount. This is a design target, not proof that current tools can replace every human action.
- Customer history, preferences, decisions, outstanding promises, and current order state must survive sessions while remaining isolated from other customers.
- User explicitly authorized parallel research agents for this discovery. Live-system editing access is acknowledged, but no specific deployment, ad-budget change, courier booking, or customer send was performed in this discovery phase.
- Improve through measured experiments, recorded failures, regression checks, and versioned updates. Reliability means detectable/recoverable failure and accurate state; no system can be promised unbreakable.
- Printing is physical; so are original-card receipt, chip handling, quality inspection, and packing. The proposed system coordinates those steps and needs trustworthy workshop completion events.

The founder subsequently answered the first questions. [COMMERCIAL-RULES.md](COMMERCIAL-RULES.md) is the current source for those answers: optional ₹400 inbound pickup, free finished-card return shipping, one workshop operator with willingness to record milestones, maximum ₹500 card-price discount discretion with pickup separate, and dashboard alerts for human decisions while the agent continues appropriate conversation. Checkout-abandonment capture/recovery is now explicitly requested. Some operational and offer-combination details remain open; see DECISIONS.md.

Latest payment direction: prefer the existing WhatsApp payment-request/link mechanism over manually shared QR codes. Reuse an accepted order/payment attempt and trusted receipt verification. The audit found native webhook duplicate-credit and mismatched-amount handling that must be corrected before unattended collection; see PAYMENT-FLOW-2026-09-29.md. No payment request was sent during discovery.

Latest rollout direction: research recent Meta/WhatsApp releases using parallel agents, maximize supported work inside WhatsApp, test first using the founder's personal WhatsApp as the recipient of the existing CarbonCraft business number, then replace the current automated flow for incoming customer conversations when ready. This is a requested future cutover, not an instruction to disable the current flow immediately. Founder has supplied the exact test recipient; it is stored privately at `output/customer-support-pilot/recipient.private.json`, with pilot/live actions disabled. Do not copy the number into tracked documentation or guess from historical tester IDs. Read FOUNDER-PILOT-PLAN.md for isolation, acceptance and cutover details. Keep a single sender/owner and preserve human takeover.

## Commercial objective

Founder subsequently confirmed they will manage Meta messaging charges. Treat billing cost ownership as settled; do not repeatedly raise charges or request budget confirmation for planning. Actual authentication/delivery errors still need operational handling. The next recommended implementation milestone is the founder-only conversational pilot with scoped context, design retrieval, deterministic quotes, visible internal tasks and simulated commercial actions; real payment/courier capabilities follow their correctness checks.

Optimize verified purchases and contribution margin while keeping promises and earning repeat business. Order creation, customer politeness, reply volume, and discount acceptance are not substitutes for a verified sale. Post-payment delivery/design failures damage the same relationship the sales conversation creates.

Prioritize observable intent and unresolved needs: asking to pay, choosing a design, requesting an exact sample, a specific delivery requirement, or seeking reassurance. Do not infer wealth or willingness to pay from names, language, card photographs, or perceived social status. Operational urgency and purchase probability are different fields.

## Evidence hierarchy

1. Current verified order/payment/fulfilment events and explicitly approved, versioned commercial rules.
2. Approved product specifications and media with provenance, market, finish, and design identifiers.
3. Current website/application source as evidence of what the system offers, subject to reconciliation with operations.
4. Customer statements as preferences, requests, or claims; payment screenshots are claims until reconciled.
5. Historical chats as examples and hypotheses, never automatic pricing or guarantee authority.

No single existing file currently resolves all pricing and product-policy conflicts. Website constants are the strongest identified source for the current India storefront calculation, but are not proof that every accompanying marketing claim or refund automation is implemented.

## Observed storefront calculations, awaiting unified backend enforcement

Source: `new-website/lib/constants.ts` at the audited commit. India/INR only.

| Item | Observed calculation |
|---|---|
| Classic catalogue, self-transfer | ₹2,999 |
| Classic catalogue, full service | ₹3,499 |
| TapNpay, full service only | ₹6,999 |
| Custom Classic surcharge | ₹1,000; totals ₹3,999 self / ₹4,499 full |
| Booking deposit | Classic ₹1,000; TapNpay ₹2,000 |
| Optional full-service pickup | ₹400 added to upfront payment |
| COD | 20% on remaining product balance, not on deposit; pickup remains upfront |
| Re-transfer | ₹499 advertised; eligibility/condition must be checked |

Do not apply legacy WhatsApp custom pricing or discount floors to these calculations. Do not extrapolate India rules to UAE/AED. UAE checkout has its own supported product/payment combinations.

Keep storefront ₹2,999/₹3,499 list prices. The pricing follow-up is recorded with an explicitly disclosed interpretation of a typo, yielding ₹2,499/₹2,999 premade minimums under the ₹500 cap. Pickup is excluded from discount. TapNpay gets a standard quote without a proactive discount; respond to actual customer needs, not inferred wealth.

## Persistent customer context

Implementation update, 29 September 2026: the founder-only pilot is deployed. See [PILOT-IMPLEMENTATION-2026-09-29.md](PILOT-IMPLEMENTATION-2026-09-29.md). It implements scoped summaries/recent messages and staff outcomes, but not verified order/payment retrieval, actual reminders, incoming-media understanding or live commercial mutations. Those requirements below remain future scope; never infer a deployed capability from this memory's desired architecture.

Store explicit language and script preference separately: a Hinglish speaker may not read Devanagari. Remember chosen design/finish, service preference, compatibility status, open question, quote version, next agreed action, and any promised callback. Retrieve current payment/order status every time it matters.

Store facts with source message/event, timestamp, scope, and confidence. Unconfirmed inferences must remain distinguishable. Correct summaries when the customer changes a choice. Keep each customer's context isolated; other customers' private conversations are not runtime retrieval material.

## Design knowledge

Use `skills/carboncraft-laser-design/SKILL.md` and referenced approved blanks. Preserve approved geometry, finish, chip clearance, front/back consistency, and the distinction between a presentation mockup and black-on-white engraving artwork. Black marks mean engraving in production masks. Founder/production review remains necessary for feasibility and LightBurn handoff.

An image of a finished card, a generated preview, and a catalogue render are different evidence. Label each accurately. Never promise an exact physical result from an unreviewed generated image. Do not use customer card data in generated examples or public design samples.

## Non-negotiable operational behavior

- One active sender per conversation; immediate human takeover and an explicit resumption rule.
- No raw model text sent directly to WhatsApp; validate a structured message/action proposal.
- Exact brand/channel/customer binding; no name or phone-suffix guesses for purchases.
- Explicit accepted quote before order mutation; backend arithmetic and idempotency.
- Payment verification belongs to a trusted payment workflow, never an image interpretation.
- Stop sales reminders when payment is claimed/pending, purchased, opted out, disputed, or human-owned; route the actual support task instead.
- Never request PIN, OTP, CVV, password, or full card number in chat. Use a separately approved secure engraving-data workflow and keep its contents out of model context.
- Do not copy historical banking/legal guarantees, scarcity claims, social-proof numbers, or delivery promises without verified evidence.
- Changes learned from conversations become reviewed proposals, not automatic edits to live instructions.
