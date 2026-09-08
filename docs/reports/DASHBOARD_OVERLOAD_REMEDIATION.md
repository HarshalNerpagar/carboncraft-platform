# Dashboard Overload Remediation (2026-06-25)

Viral Instagram reel → 2-day traffic spike → agents reported the support dashboard
was **slow** and **auto-logging them out**. Full read-only diagnosis (25-agent
investigation) + adversarial verification was run before any code change.

## Root causes (evidence-backed)

1. **Rate limiter keyed on a shared bucket, not per agent** *(confirmed, high)* — `get_rate_limit_key()`
   used `request.state.agent_id` (never set → always `anonymous`) + `X-Forwarded-For`, which Caddy
   rewrites to the **Cloudflare edge IP**. So every agent behind the office NAT / one CF PoP shared a
   single 120/min bucket; the dashboard's own conversation-list + counts polling self-throttled
   (100% of peak 429s were on those two endpoints). **= the slowness.**
2. **Single uvicorn worker** *(confirmed, high)* — `--workers 1` on an 8-vCPU host: one event loop
   serves all dashboard requests + WebSockets + WhatsApp/IG webhooks. The throughput ceiling.
3. **Auto-logout = hair-trigger client session-clearing** *(plausible, unproven)* — the frontend
   cleared the session on any 401 and on WS close-code 4001 with no refresh-retry. The exact peak
   trigger could NOT be proven: Caddy had **no access logs** and backend logs retained only ~7h, so
   the spike's evidence had already rotated away.

Ruled OUT: the database (idle, 23/200 conns), the co-tenant projects, and a popular
"DB-crash-logs-you-out" theory (refuted by logs — it's a separate order-create bug, now fixed).

## DONE — deployed + verified live (2026-06-25)

| # | Change | Effect | Verified |
|---|--------|--------|----------|
| 1 | Rate limit **per-agent** (JWT sub from cookie/Bearer), IP fallback via `Cf-Connecting-Ip`; tiers high 120→300 / med 60→120 / low 30→60 | Kills the 429 storm | Live: `X-Ratelimit-Limit: 300`, real agents at ~237 remaining; last 50 reqs all 200 |
| 2 | Frontend: silent `/auth/refresh`+retry on 401; WS 4001 → refresh-verify then reconnect (not blind logout); reconnect full-jitter backoff (was fixed 3s); maxAttempts 10→60; debounced list invalidation; `refetchOnWindowFocus:false` | Stops spurious logouts + request amplification | New bundle deployed, healthy |
| 3 | Caddy JSON **access logs** → `/data/access.log` (50MiB×10) incl. real client IP + duration; backend docker log retention 10m×3 → 50m×10 | Next spike is fully captured | Access log active, capturing real traffic |
| 4 | Backend Docker limits: cpus 4.0 / mem 3G (reserve 1.0 / 512M) | Defense-in-depth on shared host | Applied (`docker inspect`) |
| 5 | Fix `MissingGreenlet` 500 on `POST /admin/orders` (post-rollback lazy-load) | Order-create retry path works | App healthy; fix in retry path only |

Also: stopped idle/broken co-tenants (snacqo crash-loop, openclaw, neozap, lexai-lms) +
pruned 33 GB build cache → disk 80%→63%. (`docker start <name>` restores any.)

## DEFERRED — riskier, do WITH the user on the setup

> These are intentionally **not** done unattended. Each needs staging/load-test or a
> real maintenance window.

### R1 — Multiple backend workers + Redis WebSocket backplane  ⭐ the real capacity fix
- **Why deferred:** the WS `ConnectionManager` is in-process (`websocket/manager.py`). Naively raising
  `--workers` **silently breaks** real-time delivery (a webhook on worker B can't push to an agent
  socket on worker A). Must ship the Redis pub/sub backplane *together*, load-tested on staging first.
- **Steps:** add Redis pub/sub backplane to the connection manager → make worker count a
  `WEB_CONCURRENCY` env → start 2–4 workers → load test → set a sane non-WS request timeout.

### R2 — Decouple webhook ingestion from the agent API (task queue)
- **Why deferred:** architectural; needs a separate worker container + testing.
- **Steps:** webhook endpoints persist raw event + enqueue (Redis Streams / arq) → separate consumer
  does media download, IG profile fetch, first-touch greeting → return Meta an instant 200. Dedup
  service already gives idempotency. Also reuse one module-level pooled `httpx.AsyncClient`.

### R3 — Push counts/conversation updates over WS (remove polling)
- **Why deferred:** feature change (backend emits deltas; frontend stops polling). Batch A already
  debounced the worst amplification.

### R4 — Postgres/Redis Docker memory limits
- **Why deferred:** requires **restarting the database** — must size against PEAK RSS (a too-low
  `mem_limit` OOM-kills Postgres). Do in a window. Suggest postgres mem_limit ≥6G (shared_buffers=2G),
  redis ≥1.25G.

### R5 — Backend WS-auth: stop collapsing every error into 4001
- **Why deferred:** auth-path change. `authenticate_websocket()` (`websocket/routes.py`) swallows ANY
  exception → returns None → closes 4001. Should close transient failures as 1011/1013 (client
  retries) and reserve 4001 for genuine expiry; trust the signed JWT and load the agent off the hot
  path. (Batch A already mitigates from the client side.)

### R6 — Cloudflare `trusted_proxies` in Caddy (real client IP end-to-end)
- **Why deferred:** correctness-sensitive (needs the CF IP ranges); low current value since access
  logs already capture `Cf-Connecting-Ip`. Pin trust to CF/Caddy to prevent XFF spoofing of the
  login limiter.

### R7 — Alerting (watchdog) for disk 85% / 429 rate / WS disconnect / 5xx; demote noisy INFO logs.

## KNOWN CAVEAT — stale Caddy single-file bind mount
`config/Caddyfile` is bind-mounted as a single file; editing it on the host (atomic write) swaps the
inode, so the **container keeps serving the old inode** until recreated. The access-log change was
applied to the *running* process via `docker cp` + `caddy reload` (zero downtime), but it is **not
durable across a caddy restart** until caddy is recreated. **Fix on setup:** `docker compose up -d
caddy` (brief all-sites blip) — re-mounts the current file. The committed Caddyfile is already correct,
so any future `caddy` recreate picks it up. NOTE: confirmed `metalexpress.in` is served by the
separate `metalexpress_backend_bridge` container, NOT carboncraft_caddy, so the ME-block removal is safe.

## Open questions (need user / next spike)
- The exact auto-logout trigger — now capturable via the new access logs + backend retention.
- Are agents hitting the *login screen*, or just a "reconnecting"/data-not-loading state?
- Concurrent agents at peak (~3–6 seen) and whether the office shares one NAT IP.
- The 22× 409 (lock contention) + ~15× 500 ("Invalid message id") on the IG send path — separate
  investigation worth its own pass.
