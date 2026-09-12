# Tracked greeting and five-minute design follow-up

User requested production rollout, preceded by a tracked WhatsApp preview on
their phone to assess redirect latency and YouTube app/browser opening.

## Deployment state

Backend and queue worker contain the implementation. Customer rollout is ON:
Redis `cc:greeting-sequence:enabled` is `1`, verified in both services. Owner
reported "Opens smoothly in YouTube app" for the tracked device preview, after
which the previously authorized customer rollout was activated. CarbonCraft now
sends the tracked video first and queues the two catalogues for five minutes later.
Set the rollout key to `0` to revert future greetings to the direct-video,
immediate-catalogue sequence; pending non-preview delayed jobs also check the key.
The public redirect must remain available for links already sent, even if the
customer rollout switch is later disabled.

Public redirect: `/api/v1/greeting-links/{signed-token}` on
`https://api-dashboard.carboncraft.in`. The destination is fixed to
`https://youtu.be/742ZIBOSYqs`; there is no user-controlled target. Signed tokens
contain a random greeting ID, issuance timestamp and preview bit, not customer
details. No new database tables or migrations.

Admin report: `GET /api/v1/greeting-links/report?days=30`. Uses existing admin
authentication. Optional `include_preview=true&run_id=<UUID>` inspects one preview.
Reports raw requests, estimated human opens, unique greeting links opened and
accepted greeting links. This measures estimated link opens, not distinct people
or YouTube viewing; forwarded links share the original greeting identity. Known
preview bots, HEAD and prefetches are excluded from estimated human opens. Test
traffic is excluded by default. Analytics uses `website_events` with dedicated
server-only event names and campaign; records contain no raw IP or user agent.

Redirect response is emitted before a background analytics insert (750 ms bounded
timeout). Analytics write failures do not block the redirect. Writes are best
effort, so counts can undercount during outages. A redirect service outage itself
is still a dependency; do not promise zero latency or perfect availability.

## Sequence behavior

With rollout enabled, CarbonCraft sends one tracked video greeting, then the two
existing design cards after 300 seconds from API acceptance. Job reservation
precedes the video send; early jobs defer until the full delay has passed. Per-card
claims avoid resending accepted or ambiguous attempts. Follow-ups recheck brand,
channel, customer, open reply window and rollout/greeting switches. Failed video
receipts, closed conversations and stale jobs suppress follow-ups. Matching design
URLs/summaries already sent during the wait are skipped to reduce duplicates.
This does not add new natural-language detection for design requests; existing
agent/AI replies continue normally. There is no exactly-once delivery guarantee.

Order confirmation remains live v1; unrelated staged v2 is excluded from this
release. Build context `/tmp/carboncraft-tracked-greeting-release-20260912` extends
the previous release images with the tracking/sequence modules, router registration,
website API-key exemption, welcome integration and worker registration only.
Release tags: `carboncraft-backend:tracked-greeting-20260912` and
`carboncraft-queue-worker:tracked-greeting-20260912`. Prior image tags:
`carboncraft-backend:before-tracked-greeting-20260912` and
`carboncraft-queue-worker:before-tracked-greeting-20260912`.

## Validation and owner preview

26 isolated checks passed across greeting sequence, link tracking and existing
greeting delivery (tracking suite repeated after middleware integration). Covers
signed-token tampering, bot/prefetch/HEAD exclusion, preview exclusion, unique-link
aggregation, database failures/timeouts, redirect-before-write ASGI order, admin
auth, public route API-key exemption without opening other APIs, queue reservation,
preview allowlist, duplicate starts, closed window and premature/stale jobs.

Public HTTPS probes confirmed a 302 to the fixed YouTube link, no-store caching,
and unauthenticated report denial. One initial post-deployment probe took 11,143 ms;
subsequent requests took 36–119 ms. Fresh-connection traces then measured 82.8 and
74.6 ms, and direct localhost measured 16.4 ms. The slow initial observation was
not reproduced or conclusively explained; these are server probes, not phone
latency measurements. Both runtime services and public API health passed.

Owner preview run: `d0e95642-0982-472f-9997-4178b143500e`. Video accepted
2026-09-12 08:54:58.569111 UTC (14:24:58 IST); follow-ups due approximately
08:59:58 UTC (14:29:58 IST). Video CRM ID
`f6b9e627-de86-47b2-90f1-7cd048fc987d`. Sent from CarbonCraft +91 89990 10753 to
owner +91 8149804558. Video delivered/read. Owner confirmed smooth YouTube-app
opening. Preview analytics recorded 2 estimated human opens of 1 unique greeting
link, with 1 accepted greeting. These test records are excluded from the default
customer report. Both design follow-ups delivered at 09:00:01 UTC (14:30:01 IST),
about 5 minutes 2 seconds after video delivery. CRM IDs:
`1593edde-3b12-48de-9e1e-b9fdef3cf930` and
`fe06027b-268a-4375-be5e-525cc86ca74e`.

Final review corrections were deployed after this preview: sequence sends now use
an explicit single-attempt CTA transport (existing callers keep their prior retry
behavior); catalogue deduplication excludes known failed messages. Added tests
exercise actual follow-up branches, failed/delivered prior messages, per-card
claims, routing/window guards, and HTTP timeout single-attempt behavior. Customer
rollout was briefly paused during this correction, then re-enabled in both
services. The release context also includes the WhatsApp client method addition.

Inspect using the staged `scripts/preview_tracked_greeting.py --status <run_id>`.
Do not rerun --send merely to inspect results: it sends another greeting.
