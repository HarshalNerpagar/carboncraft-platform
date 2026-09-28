# Business understanding, samples and custom previews

Deployed 29 September 2026, 04:08 IST, for the existing founder recipient only. Founder subsequently requested a fresh test; reset completed at **2026-09-28T22:39:22.860318+00:00**. Conversation messages/audit and real payment records remain intact; earlier conversational context/resources/tasks/quotes are excluded. No unsolicited customer message or new payment was sent during deployment. Next inbound starts fresh.

## Business understanding

Read [the 200-chat audit](CUSTOMER-UNDERSTANDING-200-2026-09-29.md). All 1,187 extracted customer text messages from 200 recent active conversations were read, plus media markers/captions; media content was not part of that question audit. No fine-tuning was performed. Runtime receives distilled customer-understanding principles, founder-confirmed facts and its own session's memory. Removed the fixed response-example block; recommendations and phrasing remain generated from the customer's actual circumstances.

Added founder answers on ATM/chip/tap, magnetic swipe/full service, approximate 3–4 / 7–10 day journeys, trust signals, dummy decorative details, replacement assistance and MetalExpress. Ordinary product questions do not generate staff reviews. Unknown operational claims, failed transactions, loss/damage and explicit human requests retain appropriate review/handoff. GST proof, old Instagram link, bank-fee reimbursement, courier-loss compensation and exact warranty remain unconfirmed.

## Reviewed sample library

Read `backend/app/services/customer_pilot_samples/README.md` and its manifest. Extracted 234 human-agent outbound image messages over 60 days, yielding 91 byte-distinct local images. Inspected contact sheets, then opened 18 candidates at full size; selected 14 images. Excluded financial/identity details, payment QR codes, receipts, named customer cards and shipping labels. Source message IDs/hashes remain private under `output/customer-samples-2026-09-29/`.

Categories: AmEx-style, trading/crypto, minimal/script/crown, sports, devotional, cars, gaming, animals/fantasy and Marathi identity. Labels describe photographed appearance, not verified metal substrate. Sample photos do not prove NFC, bank benefits, stock or production approval.

The proposal selects approved IDs only, at most three. The gateway verifies the shipped sample hash, uploads actual bytes to Meta using the scoped WhatsApp channel, then sends a native image and stores a local media reference. Internal identifiers never enter Meta's message payload. The two AmEx-style images link to the owned [MetalExpress range](https://metalexpress.in); no exact historical product match was verified for the other sample images. The existing 27 mockups retain their verified exact design-page links. No storefront content was changed.

A live Meta media upload accepted a selected sample successfully. No test customer message was forced; mobile rendering/delivery is still a founder acceptance check.

## Custom concept previews

Enabled a separate subscription-authenticated Codex image worker (`carboncraft-pilot-design.service`) and durable `customer_pilot_design_jobs` table. Chat can continue during generation. Customers can request a text-described design using the four immutable, hash-checked approved blank masters from the CarbonCraft design skill. Generation uses the builtin image tool, Astra low effort, no paid API fallback. Shell, browsing, other apps and arbitrary file/tool access remain disabled in the isolated model process.

Briefs are bounded and reject banking credentials/card numbers and URLs. The image worker receives only the design brief/finish and approved reference, not the customer transcript or WhatsApp destination. Outputs must be recent PNG/JPEG files inside its generated-image directory, at most 5 MB. Backend decodes and validates image size/format and strips metadata before storing an opaque preview file. Exact brief, prompt, reference hash, selected image and concept status are archived in the service's private directory.

New customer questions do not cancel generation. Delivery waits until chat is idle, uses the existing scoped/durable outbox, and does not fabricate an inbound or extend the customer window. STOP, reset, takeover, disabled scope, replacement design and expired window suppress stale delivery. Unknown provider results pause for human review and are never automatically resent. Generation timeouts create a concrete designer task. A preview is explicitly labelled an AI-generated concept requiring designer approval; it does not release production.

A full image-worker run succeeded in the VPS service sandbox in about 39 seconds. The resulting black/gold mountain-and-initials front/back preview was visually inspected and saved under `output/laser-engraving/CC-PILOT-PREVIEW-2026-09-29/`. This proves subscription generation; live customer-triggered generation and mobile delivery still require the founder's test.

Current limit: incoming customer images/photos are retained for staff but **are not automatically analysed/transformed**. Text-driven new previews work; photo-to-card work continues through the designer. No voice transcription added. Concept generation does not promise exact pixel preservation or manufacturing suitability.

## Model choice and validation

Compared **Luna low and Astra low across the same seven synthetic scenarios**: ATM/tap, delivery estimate, swipe, trust/self-transfer, budget-sensitive Hinglish recommendation, real AmEx samples and custom preview request. All 14 proposals passed the actual strict schema and trusted-price/link renderer; all routine-question cases avoided staff tasks. Neither model was tested for real conversion uplift.

Astra produced the more focused recommendation and sample selection. Luna's budget case added four price categories and three images; Astra selected one service and one relevant real photo. Astra avoided the unsolicited bank-membership warning in the sample-only case. This small qualitative result supports switching the pilot to **gpt-6-astra, low**, with no fallback. Median subprocess duration was 8.65 s Astra vs 6.59 s Luna. Reported aggregate input tokens were 99,530 vs 81,136; output 1,117 vs 1,614. These metrics do not establish subscription quota multipliers or exact cost savings. Six-second burst grouping remains. The separate design worker has a 240-second timeout; the chat worker retains 45 seconds.

Validation: 113 distinct backend policy, lifecycle, payment and receipt checks passed across the full run plus corrected targeted rerun; 19 worker checks passed. Providers were faked in these tests. The new lifecycle checks cover delivery after a newer question, exact-once image send, STOP/takeover/reset/disabled scope, superseded design, disabled-generation proposals, bad image bytes and sample upload. Tests use disposable PostgreSQL, never production schema/data. All 14 model proposals were generated with the actual subscription and then revalidated without sending.

Rollout applied additive migration `customer_pilot_designs_001`, rebuilt backend/queue-worker/scheduler and started both isolated workers. Health and bridge checks completed. Existing broader qualification-flow JSON remained identical, recipient/channel scope unchanged and native/hosted payment settings preserved. Do not reset again or alter the pending payment without a new instruction.
