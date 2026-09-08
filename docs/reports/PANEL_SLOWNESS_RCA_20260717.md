# Support-Panel Slowness — Root-Cause Analysis (2026-07-17)

**Symptoms:** login attempts failing repeatedly; inbox/conversations taking very
long to load (observed 26s / 69s / 140s+); general panel sluggishness since the
new-website launch window.

**Not the cause (verified):** the analytics beacons (94 events total, trivial),
the Website Analytics queries (tiny table, ms-range), the conversations SQL
itself (clean batch queries, indexed), the DB pool (50 conns, never exhausted),
watchdog (no heal actions), Redis (idle), memory (17GB free).

## Root causes (evidence-ranked)

1. **Builds and deploys ran on the production box during agent hours.**
   Every multi-request stall window in the Caddy access log (11:18, 11:29,
   12:00–12:03, 12:39–12:45 IST) coincides with host `npm build`/`tsc`,
   `docker compose build` (pegs all 8 cores for minutes), or a backend
   container recreate. Restarts hard-fail in-flight requests after exactly 30s
   (gunicorn `graceful-timeout 30`) — the 502/503s on `/admin/auth/refresh`
   in those windows **are** the "login failed" reports. ~8 restarts happened
   between the midnight cutover and 12:45 today.

2. **The hourly backup at :00 IST** — pg_dump + tar + gzip of **2.5GB, every
   hour**, on the same disk/CPU as production (57GB of backups on local disk;
   disk at 84%). The 12:00–12:03 stall window overlaps it exactly.

3. **(Latent, chronic)** Single-digit worker count (2 uvicorn workers) plus
   the **synchronous Razorpay SDK** called inside async handlers: every
   payment mint/fetch blocks a whole worker's event loop for the duration of
   the Razorpay HTTP call. Harmless at today's volume; a payment-webhook retry
   burst or slow Razorpay day would stall the panel again.

4. **Side-finding (critical, unrelated to speed): offsite R2 backup sync is
   BROKEN** — rclone gets `AccessDenied (403)`; every R2 tier is EMPTY. All
   backups currently exist only on this VPS. After the June data-loss
   incident, this deserves immediate attention.

## Fixed now

- Backup crons wrapped in `nice -n 19 ionice -c3` (same backups, lowest priority).
- `encode zstd gzip` added to the api-dashboard vhost (origin-hop hygiene;
  Cloudflare already compresses client-side).
- Postgres slow-query logging enabled (`log_min_duration_statement = 1s`) so
  any future DB-side slowness is captured with the exact query.
- Working rule going forward: **no builds/deploys 09:00–21:00 IST** (tonight's
  launch was midnight by design; today's daytime follow-ups were the mistake —
  future iterations happen off-hours or with `nice`/`ionice` + explicit warning).

## Proposed next (needs owner sign-off / off-hours window)

| # | Change | Why | Risk |
|---|---|---|---|
| 1 | **New R2 API token** (Cloudflare dash → R2 → Manage API tokens), then I re-wire rclone and verify a full sync | Offsite backups are empty — single-VPS DR right now | none |
| 2 | Hourly backup tier → **DB dump only** (~300MB); uploads/config move to the daily tier; hourly retention 24 → 8 | Cuts ~55GB disk + hourly CPU/IO burst ~8x | DR granularity for uploads becomes daily (uploads change slowly) |
| 3 | `WEB_CONCURRENCY` 2 → 4 (off-hours restart) | Halves the blast radius of any one slow/blocked worker | low (soak comment in compose already anticipated this) |
| 4 | Wrap Razorpay SDK calls in `asyncio.to_thread(...)` | Removes the sync-SDK event-loop freeze under webhook retries | low, mechanical |
| 5 | Move image builds to GitHub Actions (the old website already had this workflow) → VPS only pulls/restarts | Builds never compete with production again | medium setup effort |
| 6 | `watchdog_health_metrics` retention (1.5GB / 5.9M rows, no policy) | Biggest table in the DB for a monitoring sideline | none |
