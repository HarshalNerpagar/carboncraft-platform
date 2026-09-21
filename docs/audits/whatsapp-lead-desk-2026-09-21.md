# WhatsApp live flow and Lead desk - 21 September 2026

## Authority and checkpoint

Founder approved moving the reviewed private WhatsApp flow into production, building customer-behaviour tracking, and a separate lead-priority panel. Requested a commit before dashboard changes. Commit `5c0efe4` checkpoints the clean tracked dashboard/backend; unrelated untracked artwork/research/output folders excluded. Prior accepted private implementation is `f72a8fa`.

The production cohort is **new incoming CarbonCraft WhatsApp conversations after explicit cutover** on the configured CarbonCraft channel. Existing historical conversations, other brands, Instagram, and the three private testers are not enrolled. No historical outbound campaign or nurture was authorized by this implementation. Existing ad configuration and guards are untouched.

## Design decision

Build a separate `/lead-desk` route with embedded existing chat and customer context, instead of rebuilding the inbox. Agents can claim, release and resolve work, see saved language/service/design and activity, and send through the existing window-aware messaging controls. Claim pauses the automation; release keeps it paused; resolving is not a paid conversion. A new customer message after resolution reopens human work without restarting the sales introduction.

Priority is an explainable work-order rule, not a trained probability or customer quality judgment. Payment/order problems or technical interruptions rank first (100), explicit team requests (90), explicit order request (80), accepted price plus design preference (70), advice/human assistance (60), recorded preferences (35), product questions (20), otherwise exploring (10). Repeated clicks add **no priority points**. Sales opt-out stays suppressed; an explicit order/payment-support request remains serviceable. Older unresolved leads remain visible by default, with optional enrollment-cohort filters.

## Measurement contract

- PostgreSQL `qualification_sessions`, `qualification_events`, and `qualification_outbox` are authoritative. Flow version and original source cohort are saved at enrollment. `other` means no recorded ad source, never inferred organic.
- Provider inbound message identity is deduplicated. Exact sent context and button/list choice establish a confirmed selection. Older menu selections retain the stage of their originating message.
- Per-action tables count all selections and distinct customer IDs. Stage tables count distinct customers with accepted messages, all selections, and distinct selecting customers. Repeat visits mean these are **not a strict sequential funnel**.
- Signed, fixed-destination links identify a random session/outbox, without phone/name in URLs. Order guide, CarbonCraft catalogue, AmEx catalogue, FAQ and self-transfer guide are covered. Headers classify recognized preview/bot/HEAD requests separately. Human opens are estimates, and a forwarded link retains its originating customer identity. No video-playback claim; no external website behaviour after redirect is inferred.
- Accepted, delivered, read and failed outbound statuses remain distinct. Existing message-status webhooks supply delivery/read evidence.
- Captured advance outcomes require a successful positive advance/full payment with verification, provider `captured` evidence, a directly linked CarbonCraft order, and payment after enrollment. People deduplicate repeated payments/orders. Unmatched and manual payments are not represented as provider-captured flow outcomes; no causal attribution is claimed.
- Historical private-test traffic is not imported as real customer engagement. No historical clicks are reconstructed.

## Production runtime

Feature config is `system_settings.qualification_flow_live`, disabled when absent. New inbound and durable events commit atomically; existing arq worker processes them, with one-minute recovery for durable pending work. This recovery is infrastructure, not scheduled customer follow-ups.

Conversation-then-session row locks serialize intake, ownership and dispatch. One advisory lock serializes workers per session. A persisted attempting record precedes one provider request; ambiguous attempts are never retried automatically. New inbound cancels obsolete drafts. Agent takeover suppresses queued sends, including the gap between claiming an attempt and dispatch. Technical interruption enters human review with history retained. Only fresh genuine inbound establishes the conservative 23-hour reply window. The live adapter removes private-test footers, payment-test copy and restart controls.

Release rollback: disable the live config to stop new admissions and dispatch; retain all tables/evidence. Restore previous backend/worker and dashboard images if needed. Do not drop evidence tables during a runtime rollback. No automated rollback or advertising pause is introduced.

## Research sources

Meta's [official Cloud API collection](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api) documents API messaging and webhook integration; [interactive messages reference](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/api-reference/messages/interactive/) distinguishes interactive formats. Current [CarbonCraft FAQs](https://carboncraft.in/faq) were rechecked during this work. Modern Meta developer pages returned fetch errors/429 in the research tool; implementation also relies on the previously tested real Cloud API payloads and current inbound parser. No claim of native CTA-open webhooks or video-watch tracking.

## Verification and deployment

- Core commits: `614a868` dashboard, `ee776eb` API/tracking, `7cec385` production worker, `65ff003` payment-evidence regression, `254f6a2` public redirect middleware.
- **179 combined backend checks passed**, plus an isolated PostgreSQL lifecycle/concurrency scenario with mocked provider sends and the desktop/mobile browser suite. The public-link middleware regression was also rerun independently (4 passed). Captured-payment tests reject authorized/unverified/balance-only rows and deduplicate repeat receipts.
- Production schema-only backup: `/opt/carboncraft/backups/qualification-live-20260921/schema-before.sql` (private). Migration `qualification_live_001` applied additively from `canonical_customer_phones_001`. Rollout remained disabled through migration and deployment.
- All four configured Meta image assets returned HTTP200/image/png on read-only metadata preflight.
- Deployment check exposed a frontend build missing its production API address. Previous dashboard was promptly restored, then rebuilt with explicit `VITE_API_URL=https://api-dashboard.carboncraft.in/admin` and `VITE_ENVIRONMENT=production`. No production-flow admissions were enabled during this correction. A separate public-link check found the website-key middleware needed a signed-link exemption; fixed and regression-tested before activation.
- Final backend/worker image `carboncraft-backend:qualification-live-links-20260921`, manifest `2c625b1dc61bb427ade9ca1684e346cb94e16477f2dbc1b8d5788abc6dc9c68a`.
- Final dashboard image `carboncraft-dashboard:lead-desk-20260921`, manifest `a641d7a214c9644026eb4a29198757ece3d66aa03bc543fb6bf666ec989addcc`.
- Recreated only backend, queue-worker and dashboard. All healthy. Storefront, scheduler, campaigns and ad guards unchanged. Three private listeners stopped for service maintenance and resumed afterward with existing histories/deadlines; all running and excluded from live analytics.
- Public verification: healthy API; unauthenticated Lead desk401; authenticated overview/leads200; signed fixed redirect302 and invalid signature404; browser loads production dashboard and redirects unauthenticated staff to login without JavaScript errors.
- **Enabled at 21 September 2026, 21:35:52 IST** (`2026-09-21T16:05:52.294618+00:00`). Exact read-back enabled=true, live-v1, one configured CarbonCraft channel, three private testers excluded. Receipt/config backup remain in the private runtime directory. Initial production sessions/outbox/events all zero; no synthetic rows or test customer sends inserted into production analytics.

### Runtime rollback

Set `SystemSettings(id=1).qualification_flow_live.enabled=false` through an authenticated operator database session; do not print its private exclusions. Existing evidence remains. Previous backend/worker image: `carboncraft-backend:before-live-flow-20260921`; previous dashboard: `carboncraft-dashboard:before-lead-desk-20260921`. Retag those to the relevant Compose image names and recreate only backend/queue-worker/dashboard with `--no-deps --no-build` if a code rollback is necessary. No table downgrade is needed. Rollback would stop temporary private processes; resume only valid original private configurations if testing should continue.


### First live observation - 21 September, 21:38:35 IST

Authenticated production read-back: **2 real enrolled customers, 1 confirmed button selection, 7 accepted and 7 delivered flow messages, 1 read receipt, 0 failed message receipts**. The first language selection progressed into the five-part approved welcome; source-stage analytics show language2reached/1selected and menu1reached. No link opens or captured advances recorded at this early observation. Actual non-empty lead detail returned200 with its existing conversation context. These are operational checks, not conversion-effectiveness evidence. No synthetic/private events were included.
