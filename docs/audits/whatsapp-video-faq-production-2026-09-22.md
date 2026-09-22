# Approved video-first introduction in production - 22 September 2026

Founder approved the personal-number test for production: “Yeah now it's pretty good so you can keep it for production.” Implemented in commit **48ef1e0**, following checkpoint **1c719f9**. Live configuration read-back at **16:32:20 IST** reports enabled / `live-v3`.

New eligible CarbonCraft enquiries now follow **English or Hindi → order-guide video thumbnail and tracked Watch video link → Common questions list**. Price is the first FAQ topic, with the existing service explanations and self-transfer tutorial available. Initial price/safety questions retain their context and get this introduction after language selection. Subsequent questions receive the relevant answer without repeatedly sending the opening video. Explicit team/order/payment/support requests and opt-outs retain their existing handling.

New sessions save `video-faq-v3`; the approved private alias remains compatible. Existing classic-v1 and compact-v2 sessions keep their saved variants, choices and history. No session migration, replay or bulk outbound. The original 21 September 21:35:52 IST admission cutover, exact channel, three private-test exclusions and approved media configuration are unchanged. Overview version now comes from the runtime constant, avoiding a separately hardcoded label.

## Verification

- **209 checks passed:** 200 flow, preview, inbound, runtime-unit and analytics checks plus nine isolated PostgreSQL runtime checks. Provider operations mocked in these tests. Both languages, initial price/safety question ordering, saved context, old-session continuity, signed video/FAQ URLs, native list payload, production removal of test footer/Restart, durable deduplication, STOP, human ownership, send ambiguity and concurrency verified.
- Public overview, priority list, actual lead detail and dashboard page returned HTTP200; unauthenticated overview401. Active version live-v3. Priority list total31 matched overview31 at read-back.
- Backend, queue worker and unchanged dashboard healthy. Backend and worker use `carboncraft-backend:video-faq-live-20260922`, digest `3e1dd066cb703481b333160beabce029729758aea62c9b956798c84d7b98e862`. Dashboard remains `1180c4c1dd991f1e06f5ea896aaf9cfa3b133615a2dc229d53de976fec1021de`.
- **16:33:06 IST live proof:** one new real admission; language choice, order guide, FAQ list and FAQ answer all provider-accepted and delivered, four messages total, zero failed/rejected/unknown. This verifies the live sequence and a subsequent question; it establishes no conversion improvement or verified video playback.
- Primary private listener remains running independently with its existing deadline. Third tester was cleanly stopped for backend maintenance and resumed with the same history/deadline. No extension or fresh test send was triggered by this rollout.

## Execution and rollback

Source and tests committed before deployment. Prior image identities and live config saved owner-only under `logs/backend/qualification-v3-release-20260922`; tokens/recipients are not included in this document. There were no pending/attempting production outbox rows at the pre-deploy check. Worker stopped gracefully, backend and worker replaced, settings version/upgraded_at changed under a row lock with exact prior-config and read-back checks. No dashboard/storefront/CAPI/ad/budget/scheduler changes.

Original images retained as `carboncraft-backend:before-video-faq-live-20260922` and equivalent queue-worker tag. For a routine welcome rollback, prefer **`carboncraft-backend:video-faq-compatible-rollback-20260922`** for both backend/worker: it restores the previous admission runtime (compact-v2/live-v2) while retaining the new reducer's ability to handle already-created video-faq-v3 sessions. Reconcile current config, update version metadata, preserve cutover and session evidence. Do not blindly restore the original image over v3 sessions because its reducer predates this variant. Emergency flow shutdown uses the existing enabled flag; never replay uncertain sends or delete evidence.

Initial build attempted a local sha256 ID in FROM, which BuildKit treated as a remote repository; build failed before service changes. Rebuilt successfully using the verified local rollback tag. No production state was affected by that build failure.
