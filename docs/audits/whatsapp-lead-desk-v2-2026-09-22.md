# Lead desk and WhatsApp qualification v2 - 22 September 2026

## Authority and checkpoint

Founder approved implementing the reviewed improvements: “Work on your thinking and whatever you think works best, and upgrade the flow.” Previous scope includes production flow, tracking and the separate Lead desk. Checkpoint **839e4fe** preserves the tracked application before this revision. Unrelated untracked artwork/research/output folders remain untouched.

Backend feature **e4d4847**, ownership correction **bfd6fb8**, dashboard **06e2090**. Release verification and final image receipts follow; no advertising budget, CAPI, storefront, guard or follow-up schedule change is part of this release.

## What changes

- New admissions use **live-v2 / compact-v2**: language, approved price comparison, then See designs / How it works / Talk to team. Existing sessions retain their original introduction version and choices. Both catalogues, the order guide, FAQ website and self-transfer tutorial remain accessible. No price or service-policy change.
- FAQ answers no longer depend on the decorative cover. The native question list includes the website link directly. A real private English FAQ list was accepted and delivered on the authorized primary test number before production rollout.
- Targeted English/Hindi/Hinglish routing covers design/colour preferences, contact/call requests, custom photos, website/location questions, budget objections and product-specific AmEx price requests. These do not automatically establish price acceptance or purchase readiness.
- Provider rejection, local validation failure, ambiguous acceptance, receipt failure and cancelled drafts are distinct. Only confirmed optional-image rejection permits one new correlated alternative without the image. Timeout, HTTP408 and HTTP5xx remain unknown and never automatically retry.
- Verified incoming choices remain recorded when human ownership or a technical interruption suppresses automation. Applied, suppressed, blocked and rejected interaction outcomes are separate. New card IDs and originating outbox IDs allow exact card-exposure accounting; older stage history is retained without invented backfill.
- First-conversation creation serializes on customer/channel to prevent the observed admission race. Existing duplicated historical records are retained, not silently merged or deleted.
- Work state is separate from intent. Only a provider-accepted human reply without a failure receipt clears the outstanding response. Claiming or an automated acknowledgement cannot. Failed replies stay actionable; later customer messages reopen work. Technical interruptions have their own recovery filter.
- Priority, buying help, waiting on customer and recovery cards open matching filters. One row click opens chat, alongside the list on desktop and full-height on mobile. Filters/selection remain in the URL; drafts remain in memory per agent/conversation. No draft content is persisted in browser storage or analytics.
- Owner/search filters apply to both list and overview. Context retains service, design, colour, product family and reason. Analytics distinguish people, conversations, exact card recipients, estimated link openers and verified captured advances.

## Measurement and rollout boundaries

Priority is a work-order rule, not a conversion probability. Buying interest remains visible after the human reply. Waiting time displayed in the list is elapsed time, including outside staffed hours. Link opens remain estimates; no video-playback claim. Captured advance outcomes retain their strict provider-evidence predicate and direct chat linkage. A resolved request is not a sale.

New introduction version is an operational revision, not a randomized A/B experiment. Compare age-matched cohorts and label before/after evidence observational. Existing human ownership, opt-out handling, reply windows and durable send protections are retained. Interrupted historical sessions are visible for team recovery; there is no retrospective replay or customer blast.

## Verification before rollout

- Combined flow/preview/inbound/runtime-unit/analytics suite: **186 passed**, including isolated PostgreSQL queue, ownership, payment and metric tests. Runtime lifecycle/concurrency suite separately checks real PostgreSQL with all provider calls mocked.
- Read-only production-data check of the new API: overview 164 ms, priority list 115 ms; 26 filtered rows matched the priority count at that observation. These are point observations, not throughput guarantees.
- Private native FAQ canary: one accepted, one delivered, zero failure receipts. It runs outside live analytics on the already authorized excluded founder number, with a fresh eligible recorded inbound, strict recipient/channel binding, a message limit and an expiry. The private test supports RESTART and uses compact-v2; no general customer broadcast.
- **195 distinct backend checks passed**: 186 combined checks plus nine isolated PostgreSQL runtime cases. The latter covers actual concurrent transactions, unknown-send protections and competing human ownership. All provider sends are mocked in these tests.
- Lead desk browser suite passed: direct chat, matching filter/count scope, mobile layout, owner conflict, cross-conversation drafts, failed-send retention, successful-send immediate queue refresh, and another owner disabling the composer. Shared inbox regression suite passed all six scenarios. TypeScript and explicit-production-environment build passed. Synthetic desktop/mobile/analytics screenshots were visually inspected.
- Lead desk requires a claim before composing. Accepted text/media replies invalidate its counts immediately, while preserving the open chat. The server rejects another assigned agent before provider dispatch; sending from an unassigned flow conversation atomically claims it for the actual sender. Non-flow inbox behavior remains unchanged.

## Deployment and rollback

Deployed **22 September 2026, 16:15:15 IST** (service start10:45:15UTC). Config version metadata read-back **live-v2, enabled=true** at16:16:44IST, with original21Sep21:35:52IST cutover and all three private exclusions retained. Only backend, queue-worker and dashboard were recreated.

- Backend and worker image `carboncraft-backend:lead-v2-20260922`, digest `14ca9e8c0bbad80d9f205322fbc92fe54d4afc08d5c55d695f0576d9f92afb8d`.
- Dashboard image `carboncraft-dashboard:lead-v2-20260922`, digest `1180c4c1dd991f1e06f5ea896aaf9cfa3b133615a2dc229d53de976fec1021de`.
- Dashboard explicitly built with `VITE_API_URL=https://api-dashboard.carboncraft.in/admin` and production environment; compiled output checked for the correct API address.
- All three services healthy. Public unauthenticated overview401; authenticated overview/list/detail200; dashboard route200. Read-back priority count29 matched list total29, with40 waiting-on-customer conversations and14 historical provider rejections visible.
- Actual new live-v2 admission progressed through language, price comparison and compact main menu. Subsequent verification: **four accepted/four delivered new-version messages, zero rejection/unknown/failure**, three applied interaction outcomes. This is deployment proof, not sales-lift evidence.
- The remaining original private listener resumed with its existing deadline/history. The new bounded founder canary listener remains separate and excluded from live analytics. Expired older listeners were not extended.
- Private image/config receipts: `/opt/carboncraft/logs/backend/qualification-v2-release-20260922/`.

Rollback images: `carboncraft-backend:before-lead-v2-20260922`, `carboncraft-queue-worker:before-lead-v2-20260922`, `carboncraft-dashboard:before-lead-v2-20260922`. Restore each corresponding Compose image name and recreate only those three services using `--no-deps --no-build`. Disable live qualification admission/dispatch first if needed; preserve evidence and explicitly reconcile configuration metadata. No schema migration is required. Configuration and durable histories are retained. If rollback is needed, restore the preserved image tags and recreate those services without dropping qualification data. The existing live feature flag remains the admission/dispatch stop mechanism; no automatic stop or ad guard is introduced.
