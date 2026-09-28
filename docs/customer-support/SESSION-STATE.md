# Latest continuation: production rollout and live receipt test

Read [PRODUCTION-ROLLOUT-2026-09-29.md](PRODUCTION-ROLLOUT-2026-09-29.md) and [PRODUCTION-READINESS-2026-09-29.md](PRODUCTION-READINESS-2026-09-29.md) first. Founder explicitly authorized wider production, confirmed **Pro 20×**, and requested fallback to the existing WhatsApp flow on exhausted subscription allowance. The older founder-only constraints below are historical after this authorized cutover.

Code committed: baseline `8d78c1a`, production `2e44f2b`. Updated backend/queue/scheduler/dashboard deployed; migration `customer_pilot_production_001` applied. Two chat workers plus separate design worker active. Production admission is still OFF: founder corrected the payment UX to native WhatsApp advance FIRST, followed by the existing card-details/address template. Do not enable hosted-link production or ask for delivery details before advance. Root is validating a native advance-only request with truthful physical-goods metadata and no fabricated beneficiary; API acceptance alone must not be described as legal/compliance approval. **298 backend checks**, **29 worker checks**, **14 dashboard browser checks**, five no-send Astra proposals and the focused Graph-v21 fallback regression passed.

Founder authorized one real **₹1 receipt probe** on the existing test number ending 4558. A hosted ₹1 link was sent by mistake, then cancelled after fresh Razorpay reads confirmed zero payment. Existing commercial request financial fingerprint unchanged; ₹1 test order is held. The native ₹1 replacement on the same held test order was sent successfully with physical-goods metadata and no beneficiaries/address. WhatsApp reports it read. The receipt remains PENDING/unverified with ₹0 credited at this snapshot; founder has been asked to pay. No external link was generated. Production stays OFF pending the real receipt test and supported production payment contract. Do not recreate the probe or resend an ambiguous attempt. Private operator `output/customer-support-pilot/production-rollout/receipt-probe-operator.py` supports read-only `watch`; live receipt outcome must be recorded after confirmation. Native source is deployed; private operator `send-native` completed exactly once. Do not rerun the old hosted send or create another probe. Current config is simulation/founder-only, payment_mechanism=native, subscription_tier=pro_20x; native_payment.deferred_address_ready remains false. Live Meta audit confirms card_details_request_v3 APPROVED with correct URL; v2 has a malformed encoded-placeholder URL. Use v3. Historical manual native payments exist (112 verified advances) but legacy code mislabeled cards digital-goods; do not copy that metadata error. Private database/settings/worker/image backups and screenshots are under the same ignored production-rollout directory.

Latest native correction validation: **178 affected backend tests passed**, plus a focused safe Meta-error test. Live browser verified desktop/mobile, native-ready display, confirmed Pro20×, no overflow, no page errors or failed desk requests. Actual live screenshots: ignored `output/customer-support-pilot/production-rollout/agent-desk-live.png` and `agent-desk-live-mobile.png`. Account snapshot at 05:15 IST: weekly allowance 83% used, reset 3 Oct 22:38 IST. Backend/DB/Redis ready.

No chat context reset was requested or performed. Preserve the founder's existing ₹1,000 native request and all ledger/audit records. Photo/voice understanding remains staff-assisted; custom text-described image previews work. Follow-ups are within-window, daytime and bounded; approved-template campaigns, full courier automation and checkout-abandonment capture remain separate work.

---

# Latest continuation — business understanding and samples

Read [UNDERSTANDING-AND-SAMPLES-2026-09-29.md](UNDERSTANDING-AND-SAMPLES-2026-09-29.md) first. Deployed: Astra low, adaptive business memory from 200 recent chats, founder trust/swipe/timeline/MetalExpress answers, 14 reviewed real sample photos, exact links for the existing 27 mockups, and separate subscription custom-preview generation. Both workers active. Incoming photo understanding remains staff-assisted. Founder requested a new reset and it completed at **2026-09-28T22:39:22.860318+00:00**, preserving messages and all real payment records. No new payable request or unsolicited customer message was sent. Next inbound starts fresh. Older Luna/text-only entries below are historical.

# Resume this project

Founder follow-up: unknown answers may be escalated to the senior team. Runtime wording: “Let me get this checked by our senior team.” Unknown facts/authority require a concrete review task, not a guess or unsupported response-time promise. New staff tasks flag the conversation for attention. Background review preserves pilot ownership; explicit senior/person requests use the existing handoff. Avoid duplicate open reviews. Known pricing and missing optional checkout details still get direct answers. Deployed; 33 lifecycle checks and three no-send Luna cases (unknown fact, explicit senior request, known price) passed gateway validation. Founder then explicitly requested a fresh-test reset: conversational context reset, with original messages and payment record preserved; pilot ownership active. The next inbound starts the new conversation and re-sends the guide. Existing payable requests still prevent duplicate charges.

## Latest deployed revision — 29 September 2026, clearer conversation and advance first

Read [CONVERSATION-REFINEMENT-2026-09-29.md](CONVERSATION-REFINEMENT-2026-09-29.md). Founder-only pilot deployed and healthy. Order guide is again the approved thumbnail image with caption/link; DIY remains native video. Founder corrected the greeting to “Hi 👋 I'm Mira from CarbonCraft. How can I help you?”; omit “virtual assistant” from introductions, answer existing questions directly, and disclose AI identity honestly if asked. Prompt requires simple English/Hinglish, short spaced replies, purposeful emojis, “your customised design”, no repeated irrelevant options, and no obligatory questions. Conversational buttons remain disabled. Money comes from the same calculator; redundant currency prefixes and double-star Markdown are normalized.

New requests use `payment_mechanism=hosted_link`, `hosted_payment.ready=true`: official Razorpay checkout links sent in WhatsApp permit advance collection before address. Customer confirms the immediately preceding bound summary using a natural affirmative or “send link”; an unrelated yes cannot charge. The native configuration remains intact. The existing founder native request is still pending/sent with ₹1,000 due; it was neither replaced nor cancelled. It blocks duplicate charges. No context reset or forced customer message/payment occurred during this deployment.

Signed hosted receipts are matched against fetched provider payment/link records, credit the advance once, and keep fulfilment on hold. A deterministic payment acknowledgement asks for delivery details through the existing scoped outbox, once, only with pilot ownership and a valid customer window. STOP, takeover, disabled scope and uncertain sends suppress further autonomous sends. Later supplied delivery details persist on the verified order. Receipt-driven runs use the actual outgoing payment message as their source; they do not fabricate an inbound or extend the customer window.

Validation: **103 backend policy/lifecycle/payment/receipt checks passed** in isolated PostgreSQL with fake payment/messaging providers. Six no-send Luna replays produced 9–28-word replies and were revalidated/rendered against the real policy. Read-only live Razorpay payment-link access returned 200; no new payable link was created as a test. Backend, queue worker, scheduler and subscription worker healthy; public worker bridge 404; unsigned payment webhook 401. Existing broader qualification config hash unchanged. Live mobile rendering and a new hosted-payment receipt still require the founder's real conversation; do not call those passed.

The latest failed founder reply was `invalid_proposal` at roughly 11 seconds, not a timeout. Historical rejected content is unavailable. New diagnostics retain only rejected field/type, not customer/model text. Stale unattempted sends now cancel cleanly when a newer message or receipt supersedes them; uncertain attempts still pause for review.

Older entries below describe superseded milestones. Keep Luna low effort, six-second message grouping, subscription-only inference and the exact founder recipient. Do not switch all customer chats, duplicate the old payment, or reset history without a new instruction.

## Latest correction — 29 September 2026, fresh-test reset

Founder requested all conversational buttons removed, concise payment explanations, and old chat context cleared. Deployed: replies are plain text even if a stale model proposal includes buttons; order guide is a preview link; DIY remains native video. Payment offer is one concise text summary and the exact typed reply **Confirm payment** accepts the immediately preceding bound offer. The native payment card retains its built-in Review and Pay action. Unrequested quote appendices are removed. Prompt says not to list COD/full-upfront alternatives when asked only about the advance.

The observed missing request had two causes: the Talk to team action paused ownership before Send payment link, and native-payment readiness was still false. The requested reset resumes pilot ownership, cancels old jobs, clears summary/error/reply timestamps, and excludes pre-reset messages, quotes, tasks and resource history from inference. It preserves chat/audit records and real payment deduplication/ledger state. The next inbound starts fresh; no unsolicited message or old commercial intent was replayed.

Founder confirmed **blank cards imported from China**. Use China as product origin, CarbonCraft as importer, and the published contact address: 203, Geeta Gokulam Apartment; Vrindavan Nagar, Near Jatra Hotel; Nashik, Maharashtra 422003, India (zone MH). This resolves the prior metadata blocker. Native payment readiness is now true for the exact existing founder recipient only; customer delivery address must still come from that customer's new checkout. No real payable request or money transfer was forced during deployment. Actual provider acceptance still needs the founder's new confirmation. Do not re-ask the origin/address/setup questions or describe native sending as disabled.

Validation: 57 affected policy/PostgreSQL/payload tests passed. Two no-send Luna examples checked greeting and concise advance response; actual proposals were revalidated/rendered against gateway policy. A model-used order-guide placeholder was added to the trusted link map before release to avoid a greeting validation failure. Updated services and reset state were verified.


## Current revision — 29 September 2026, 02:25 IST

Read [PILOT-QUALITY-2026-09-29.md](PILOT-QUALITY-2026-09-29.md) first. The founder-only pilot is updated and healthy: Luna 5.6 low effort, six-second message grouping, price-first professional English/Hinglish, trusted buttons, first-contact order guide and native VPS DIY video. 95 tests passed, 20 no-send model cases were evaluated across the quality work, and the updated dashboard was checked in an authenticated browser. The original failed reply's underlying 90-second stall is unknown; improved timing/error metrics and a one-time failure acknowledgment are deployed.

The founder explicitly authorized **real payable requests on their own number**. The code now supports a quote/address-bound confirmation, one real pending order/payment, durable single-send native requests and hardened receipt accounting. Fulfilment remains on hold. `real_payments=true` records authorization, but `native_payment.ready=false` prevents sending until product origin and manufacturer/importer address are confirmed. The configured named Razorpay connection is Active; sender/WABA binding was checked. A focused question for the missing product details is pending. Do not ask for the founder number or payment authorization again. Do not invent country-of-origin/importer fields from the legacy placeholders. No payable request or transfer was forced during deployment.

The founder asked why Luna: explain the same four-case comparison passed on all three models, lower measured input usage for Luna, further sequential/payout-schema checks, and provisional selection based on quality/usage rather than instant speed. Small replays do not prove production conversion quality or exact quota savings.

The older implementation notes below are historical and superseded where they conflict with this revision.


Updated 29 September 2026 after the founder said “let's proceed.” The founder-only conversation pilot is deployed and enabled. Read [PILOT-IMPLEMENTATION-2026-09-29.md](PILOT-IMPLEMENTATION-2026-09-29.md) first for exact scope, tests, runtime and remaining live acceptance. Commercial actions remain simulated. No customer message was forced during deployment; the founder's first inbound is the next end-to-end check.

## Current implementation supersedes older planning status below

The active recipient is stored privately and bound to the verified existing CarbonCraft WhatsApp channel. `carboncraft-pilot.service` uses subscription-authenticated Astra, isolated per-turn context and no tools/API fallback. Admin page: `/agent-pilot`. Fifty automated tests passed, five synthetic subscription conversations validated, and an inference passed inside the deployed service sandbox. All affected production services are healthy; other customers' qualification configuration is unchanged. Do not ask for the founder number or redeploy the same milestone from scratch. Review the first real pilot conversation before broadening rollout. The discovery findings below remain useful context; the implementation report is the source of truth for current runtime capability.

## Latest direction

Build toward a WhatsApp-first operating system connecting sales, support, orders, pickup, workshop coordination and delivery; Instagram later. Use existing VPS systems and Codex subscription for the pilot. Keep customer-specific durable context and a small human exception team. User explicitly requested parallel research, which was completed for fulfilment, growth and media.

Further parallel source audits completed for checkout recovery and the operations desk. Parent traced payment requests and receipt accounting. Read COMMERCIAL-RULES.md for confirmed answers before re-asking any business questions.

Latest user asks for parallel deep research on recent Meta releases, maximum supported in-WhatsApp customer interaction, first test on their personal WhatsApp number, then replacement of the old automated flow when the new system is ready. See FOUNDER-PILOT-PLAN.md and three Meta research documents linked in README.md. Founder supplied the exact test recipient; it is saved in private `output/customer-support-pilot/recipient.private.json`. The pilot is enabled for that recipient only; live commercial actions remain disabled. Do not ask for it again or copy it into tracked docs. It is the recipient, not a replacement business sender. The old flow configuration remains unchanged for other customers. No test message was forced during deployment.

Start with README.md and MEMORY.md; read OPERATING-SYSTEM.md for the expanded scope. The detailed initial census remains AUDIT-2026-09-29.md. Do not repeat the entire extraction just to restart a session.

## Most important discoveries

- Address submission saves details but does not initiate an order-bound Shiprocket pickup. The public pickup form does not complete the managed booking/scheduling/tracking chain.
- The checkout mapper charges pickup but does not persist a dedicated entitlement. Existing outbound shipping marks shipped at AWB assignment; do not use that as proof of collection or reuse it unchanged for inbound original-card transport.
- Growth source/skill live in `/opt/carboncraft-ads`. Reuse its acquisition evidence and separate paid/organic/unknown. Its stricter booking denominator must not be replaced with the support audit's 252 broader verified-positive orders.
- Codex App Server inventory returned Astra 6, Sol/Terra/Luna 5.6, and 5.5, all text/image. No model generation benchmark performed. Newer models in public documentation were not returned locally.
- Image-generation capability is documented and locally enabled, but its customer workflow has not been proven. Existing live qualification hands media to humans; no working transcription integration was identified.
- Existing broad admin media access is unsuitable as a customer-scoped model capability. Introduce a scoped media gateway, including sensitive-card-data filtering.
- Current website checkout is pay-first; address is collected afterwards. Analytics and a temporary cart exist, but no durable contactable recovery queue. Track anonymous intent separately from reachable recovery cases and paid-but-details-missing tasks.
- Existing payment mechanisms include native WhatsApp Pay and hosted Razorpay links. Native receipt handling has replay/double-credit and amount-mismatch concerns; fix and test before autonomous collection. Do not confuse receipt verification with a screenshot or use a balance reconciler for a deposit unchanged.
- Existing dashboard already has Inbox, Lead Desk, Orders and Logistics. Add owned operations tasks, evidence-linked summaries and guarded workshop controls there; staff actions need scoped permissions, not blanket admin.

## Founder answers received

1. Optional inbound pickup ₹400; customer uses envelope and supplied label. Finished-card return courier is free.
2. One workshop worker currently, possibly two later; founder willing to require recorded receipt/compatibility/design/engraving/QA/packing steps.
3. Maximum ₹500 off card price; pickup is separate. Keep storefront base prices and working premade minimums ₹2,499/₹2,999. The reply typed “24,999”; assistant explicitly interpreted it as ₹2,499 in context. Preserve that provenance. TapNpay standard quote, no proactive discount; respond to real objections without assuming wealth.
4. Dashboard alerts and concise actionable chat summaries for loss/damage, unusual design, urgent delivery and human tasks. Codex can continue appropriate conversation; explicit human takeover still suppresses autonomous sends.
5. Capture payment-stage checkout opportunities and recover eligible customers.
6. Prefer existing official WhatsApp payment requests/links to manually shared QR codes; no live requests sent.

Remaining operational details (collection timing, remedy authority, stacking/bulk rules, named staff coverage, contact templates) are listed in DECISIONS.md and focused audits. No need to re-ask the whole initial questionnaire. Unit-cost information helps measurement but does not nullify the granted ₹500 authority.

## Next authorized work

The founder approved implementation and the first milestone is now deployed. Next: inspect the founder's first inbound and resulting provider delivery, then evaluate multi-turn Hinglish sales, quote changes, catalogue images, customer STOP, dashboard takeover/resume, payment-claim handling and simulated order tasks. The live acceptance check must not be described as passed until a real inbound and outbound receipt exist.

Do not repeat the billing discussion or broad questionnaire. The founder will manage Meta charges. Before wider rollout, implement/test the audited payment-accounting corrections, accepted quote/order identity, verified order-status retrieval, appropriate scoped media/voice support, recovery consent/templates and real follow-up scheduling. Pickup booking and workshop notifications require their own verified contracts. The current pilot cannot perform these actions and must not imply that it can.

Retain exact identity/brand binding, one conversation owner, narrow proposal contracts, durable attempt evidence and no paid API fallback. Use pilot traces to improve conversation quality; observations never automatically rewrite approved policy. Disable the old broad qualification flow only as part of a separately tested wider cutover, not during this founder-only test.

## Memory and privacy

General business memory and engineering findings live under this directory. The private original audit remains `/opt/carboncraft/output/sales-agent-audit-2026-09-29/` with restrictive permissions; do not commit it or feed it wholesale into customer runtime prompts. Shared business rules, individual customer state, operational events and reviewed learning examples are separate layers. Read source freshness before acting; saved findings can become outdated as code changes.
