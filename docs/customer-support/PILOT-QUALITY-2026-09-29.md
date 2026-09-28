# Pilot conversation and payment revision

**Later deployed correction:** conversational buttons removed; payment summaries shortened; founder context reset with history preserved. Founder confirmed China-origin imported blanks and authorized the published CarbonCraft address. Native payment readiness is now enabled for the founder only. See the latest entry in SESSION-STATE.md; the prior missing-metadata status below is historical.

29 September 2026. Deployed at approximately 02:25 IST. Backend, queue worker, scheduler, dashboard and the isolated Codex worker are healthy. Founder-only model is now `gpt-5.6-luna`, low effort, with a six-second inbound quiet period. Native payment sending remains disabled pending verified product metadata. This report supersedes the initial implementation's blanket simulation and text/image-only descriptions where stated below.

## Founder feedback and verified diagnosis

The founder's first conversation repeatedly requested pricing. The agent delayed an answer behind service/pickup/payment-plan questions, repeated a long disclaimer, and lacked the existing tutorial/payment-method context. This was a workflow defect, not evidence that the founder needed more qualification. Casual address such as “bhai” is forbidden; use respectful aap/you and sir/ma'am appropriately without guessing gender.

The final short affirmative hit the old worker's 90-second deadline. Earlier completed calls took roughly 5–12 seconds. The old worker discarded raw diagnostics, so the underlying stall cannot be determined from retained evidence. Some other generic bridge errors were obsolete leases after a new inbound; these are now classified separately. A six-second quiet period groups message bursts. It is not intended to conceal the assistant's identity.

A focused review of five converted journeys reinforced prompt prices, advance/balance clarity, relevant design examples and tutorials. This is qualitative evidence, not a causal conversion study. Historical outdated prices, contradictory shipping claims and unsupported marketing promises were excluded.

## Conversation changes

- Answer prices immediately using trusted inline price values, even before service/pickup/payment choices are complete. Distinguish catalogue personalisation from original bespoke artwork.
- Short paragraphs, WhatsApp bold formatting, restrained relevant emojis, fewer questions, and contextual reply buttons. Typed answers remain supported.
- First sales greeting includes the existing order-guide thumbnail/Watch video CTA. The order guide remains YouTube-hosted; it was not downloaded or claimed to have been watched in full.
- Native DIY demonstration uses the existing VPS file `new-website/public/videos/self-transfer-v1.mp4`, reachable at `https://media.carboncraft.in/videos/self-transfer-v1.mp4`: verified HTTP 200, H264/AAC, 95.36 seconds, 15,444,437 bytes. No upload required.
- Track sent resources, retain chosen options, and show the private-pilot notice once rather than on every ordinary answer.
- Smaller scoped context: recent twelve messages, concise memory/tasks and relevant catalogue descriptions. One measured actual-history prompt fell from 24,509 to 13,335 bytes before the additional payment contract; this is not a claim about exact subscription savings.
- Numeric usage/timing diagnostics and fixed error categories, without retaining customer/model text in routine logs. A 45-second model deadline now produces one fixed acknowledgment and a review task instead of silence; no automatic model retry or paid API fallback.

## Model evidence

Twelve no-send cases compared four pricing/payment/tutorial scenarios on Astra, Terra and Luna, all at low reasoning effort. All passed schema and expected business checks. Median model times were approximately 8.7, 7.0 and 8.0 seconds respectively. Mean reported input usage was 10,381 / 9,254 / 7,750 tokens. The deployed selection is `gpt-5.6-luna`; it used less reported input in this small comparison. This is not a general quality benchmark or guaranteed quota reduction. Six further sequential Luna turns covered prices, DIY, Hinglish advance breakdown and human handoff. Two further no-send Luna cases passed with the final payment/address schema (6.8 and 8.6 seconds). A response-schema incompatibility in the new address country literal was caught during validation and fixed before deployment; an explicit strict-schema test now covers it.

## Real founder payment authorization

The founder explicitly answered “Real payable request on my number.” This supersedes simulation for payment requests on the already bound founder recipient only. Other customer traffic stays on the existing workflow. Pickup, production, shipment, reminders and refund payouts are not enabled by that answer.

The adapter prepares one quote/address review card. Only the actual interactive confirmation ID, bound to the same session and immediately preceding sent offer, can create a pending order and payment. Plain text cannot impersonate that button. Expired/stale/foreign-session confirmations fail closed. Amounts come from the existing deterministic quote policy. Order/payment references are reserved before the durable outbox's single external attempt. A pending, paid, failed or uncertain existing pilot payment requires reuse/review; a new request is never blindly minted.

Native payload uses the existing Razorpay configuration with current Meta `physical-goods`, `beneficiaries`, `payment_settings` and `review_and_pay`. Card advance/full payment and optional pickup sum exactly to the amount requested now. The real order and verified payment remain held for staff review; no provider SMS, automatic production, courier, refund or reminder hooks are invoked by this adapter.

A read-only named-configuration lookup returned `Active`; the configured WABA includes the pilot sender. The collection endpoint returned an empty list, so a list-only check would have been misleading. No provider mutation was used for that check. Required product country-of-origin/importer metadata is not established by the legacy service's hardcoded placeholders. Native sending remains disabled until verified metadata or a verified catalogue binding is supplied. The founder was asked for the specific missing details.

Receipt accounting now serializes order/payment updates, prevents repeated/cross-reference transaction credits, validates amount/currency/channel, preserves successful receipts against later failures, and sends one truthful confirmation after durable accounting. Mismatches produce review without fabricated credit. Scope and signature verification remain separate from customer screenshots, which are not evidence of payment.

## Acceptance limits

Automated tests use disposable PostgreSQL and fake provider responses. No live payable request was forced as a deployment test, and no money was transferred. Actual mobile rendering, native request acceptance and receipt processing remain founder-inbound acceptance checks. Do not claim payment collection is fully live while product metadata is missing.

## Deployment verification

95 tests passed: 20 quote/proposal-policy, 27 PostgreSQL pilot lifecycle/payment, 8 native payload, 23 PostgreSQL native receipt, and 17 isolated worker tests. Dashboard production build passed. Authenticated browser review showed Luna, real-payment authorization, the explicit pending-setup notice and existing session controls, with no browser errors. The previous qualification configuration hash remained unchanged. Public worker bridge still returns 404. Existing conversation memory and ownership were preserved; no historical message was replayed and no outbound test was forced.
