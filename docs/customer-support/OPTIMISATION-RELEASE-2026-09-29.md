# First optimisation release and delayed introduction

29 September 2026. Implements the first phase of [the usage audit](USAGE-OPTIMISATION-2026-09-29.md), retaining GPT-6 Astra at low reasoning and subscription-only execution.

## Implemented

- Already bound payment confirmations execute through the existing backend transaction/outbox without a discarded model call. Legacy in-flight completion remains compatible. Money, scope, ownership, confirmation identity and duplicate-payment controls stay authoritative in code.
- Reviewed policy and business facts move to a stable developer message. Customer memory, pictures, quotes and instructions remain scoped untrusted data in the user message. Compact JSON and removal of cosmetic schema titles preserve required fields and validation.
- Catalogue retrieval follows the customer's current burst and actual quoted/attached pictures rather than our own guide or earlier sales wording. Full lookup remains available for unresolved pictures and screenshots.
- Unquoted guide thumbnails are excluded from image input. Earlier pictures are omitted on clearly unrelated payment/delivery/product-function questions. New/unanswered pictures, exact/nested quotes, comparisons, corrections and ambiguous references retain images. The 24-message history and four-image cap remain.
- Before inference and during bounded process waits, the worker checks whether its attempt remains active. Superseded inference stops; final delivery still enforces all existing guards. No automatic model retry or paid API fallback is added.
- Separate attempt accounting records available numeric usage before job completion, including superseded replies and design text inference. Reporting survives cancellation and cannot revive jobs. Failed telemetry transport is privately spooled and retried; atomic writes and invalid-receipt quarantine prevent queue starvation.
- Timestamped allowance snapshots retain up to 4,096 points. The dashboard displays customer chats, founder tests, follow-ups and designs separately, with unknown usage explicitly distinguished from measured zero. Attempt counters overlap legacy totals, not additional consumption.

## Founder-requested first contact

Send the existing approved **order-guide thumbnail with YouTube video link** as an automatic response, then wait about **three minutes** before Mira's introduction. This is the existing guide asset; it is not a newly uploaded native order-guide video. DIY remains the existing native WhatsApp video.

Greeting:

> Namaste 🙏
>
> Mira here from CarbonCraft support.
> How can I help you today?

If a question was already asked, introduce Mira briefly and answer that question instead of repeating “How can I help?”. Use sir/ma'am when known/preferred. Do not claim she is human; answer AI-identity questions honestly.

The deadline is fixed from provider-accepted guide delivery, survives restarts and does not move with every new message. The first answer includes messages and unanswered pictures received during the pause. Later replies use normal batching. STOP, staff takeover, scope changes and ambiguous sends suppress the queued introduction. Existing conversations are not restarted. No chat reset, unsolicited test message or real payment probe is part of this release.

## Validation and measured limits

Twelve no-send Astra replays passed strict proposal validation, trusted price rendering and relevant behaviour checks: actual founder Arrival screenshot, older/quoted image context, exact quoted yes, burst questions, unavailable voice, fake payment screenshot, visual prompt injection, delayed greeting, first price question, Hinglish swipe and advance before address. The four new cases were manually reviewed alongside assertions. The greeting matched the requested wording; no duplicate guide was requested. No replay called live message/order/payment completion.

Final automated checks: **208 backend tests, 37 offline worker tests and 18 synthetic browser checks passed**. Backend tests cover nested replies, late onboarding questions retaining initial pictures, exact payment binding, STOP/takeover, restart recovery and independent telemetry after cancellation. Worker checks include cancellation, private policy separation, spooled-report retry and corrupt-receipt quarantine. Existing Pydantic deprecation and frontend build warnings remain unrelated to this release.

Across the **eight saved historical replay fixtures**, reported input went from **157,062 to 143,285 tokens (8.8% lower)**. New cached input was **13,184**, giving **17.2% lower uncached input** than those historical replays, which reported zero cache. Cache hits were inconsistent. These fixtures are not a representative live-traffic or conversion study; historical fixture construction also included the full name index in nonvisual cases. Do not turn this comparison into a guaranteed production or weekly-allowance saving. Repeated-image omissions and deterministic-call removal are separately covered by offline tests.

The remaining planned opportunities are measured policy consolidation, dedicated compact follow-up context, scoped persistent visual observations, same-customer completed-design reuse and quality-gated model routing. This release does not lower the conversation model or impose early fallback thresholds. Existing exhaustion fallback remains in place.

## Operations

The release requires additive migration `customer_pilot_usage_001`, updated backend/queue/scheduler/dashboard images, and updated chat/design worker files. Deploy with workers stopped only after no chat/design jobs are running or sending, then restart against the migrated backend. Enable `welcome_delay_seconds=180` while preserving other settings.

**Deployment verified around 13:04–13:09 IST:** migration applied; all affected containers healthy and both workers active; installed worker checksums match source. The live dashboard passed authenticated read-only desktop/mobile verification with the new usage section, native payments ready and no overflow/errors. The first subsequent real customer response was recorded in the new accounting table; quota history began recording. No active run remained at the chat-worker verification read. A final image check found queue/scheduler still on prior images; both were rebuilt and recreated at 13:09, with healthy status and source-matching service checksums confirmed. Actual guide-to-greeting delivery on a new live conversation remains ongoing production observation, not a forced test send.

Rollback images: `carboncraft-backend:pre-optimisation-20260929`, `carboncraft-dashboard:pre-optimisation-20260929`. Private database/settings/worker backups, metrics and evaluation fixtures are under ignored `output/customer-support-pilot/optimisation/`. Additive accounting tables can remain during rollback. Roll back backend and worker protocol together: old workers do not consume the new separate developer-policy field. Restore the previous welcome-delay setting as needed. No raw chats, images or credentials belong in Git.

Official background: [Codex configuration](https://learn.chatgpt.com/docs/config-file/config-reference) supports developer instructions; [prompt caching guidance](https://developers.openai.com/api/docs/guides/prompt-caching) explains why stable message boundaries matter. Neither source guarantees a cache hit or an exact subscription saving for this CLI workload.
