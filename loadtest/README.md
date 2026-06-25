# CarbonCraft load-test harness (k6)

Validates the backend before the high-risk multi-worker / queue cutovers. This is the
**gate** for plan gates G1 (WS backplane), G2 (webhook→queue), G3 (worker flip).

> Requires [k6](https://k6.io) on the host: `apt-get install -y gnupg ca-certificates && \
> curl -s https://dl.k6.io/key.gpg | gpg --dearmor | tee /usr/share/keyrings/k6.gpg >/dev/null && \
> echo "deb [signed-by=/usr/share/keyrings/k6.gpg] https://dl.k6.io/deb stable main" > /etc/apt/sources.list.d/k6.list && \
> apt-get update && apt-get install -y k6`

## ⚠️ Isolation — read first

**Two of the scenarios INJECT data and must NEVER hit production**, or they would create
fake customers/conversations/messages in the live DB and could trigger real outbound
WhatsApp/Instagram sends to fake users:

- `webhook_spike.js` — fires signed inbound webhooks.
- `ws_fanout.js` — fires webhooks to assert real-time fan-out.

Run these ONLY against an **isolated ephemeral backend** that uses a throwaway Postgres DB
and a **separate Redis logical DB** (so its `cc:ws:fanout` pub/sub never reaches prod
clients). See `ephemeral/` notes below. Run them off-peak.

**Safe against production (read-only):**
- `ratelimit.js` — authenticated GETs only; confirms the per-agent rate-limit tiers.

## Env vars
| var | meaning | example |
|---|---|---|
| `BASE_URL` | backend HTTP base | `http://localhost:8001` (ephemeral) / `https://api-dashboard.carboncraft.in` (ratelimit only) |
| `WS_URL` | websocket base | `ws://localhost:8001/ws` |
| `IG_APP_SECRET` | Instagram app secret (signs webhooks) | from `.env` `INSTAGRAM_APP_SECRET` |
| `IG_ACCOUNT_ID` | a seeded IG channel `phone_number_id` in the TEST db | `17841...` |
| `AGENT_EMAIL` / `AGENT_PASSWORD` | a test agent login (for WS + ratelimit) | `loadtest@…` |
| `CONV_ID` | a conversation id in the TEST db to subscribe to | uuid |
| `VUS` / `DURATION` / `RATE` | k6 load knobs | `200` / `2m` / `50` |

## Run

```bash
# 1) DB connection watcher (run in another terminal during any scenario)
./loadtest/watch_db.sh                       # polls pg_stat_activity every 2s

# 2) Webhook spike (ISOLATED target only) — proves flat 200 latency + queue drains
BASE_URL=http://localhost:8001 IG_APP_SECRET=… IG_ACCOUNT_ID=… RATE=80 DURATION=3m \
  k6 run loadtest/webhook_spike.js

# 3) WS fan-out exactly-once (ISOLATED target, run with 2 workers) — the G1 gate
BASE_URL=http://localhost:8001 WS_URL=ws://localhost:8001/ws \
  AGENT_EMAIL=… AGENT_PASSWORD=… CONV_ID=… IG_APP_SECRET=… IG_ACCOUNT_ID=… \
  k6 run loadtest/ws_fanout.js

# 4) Rate-limit tiers (SAFE against prod) — confirms per-agent budget, 429 only past tier
BASE_URL=https://api-dashboard.carboncraft.in AGENT_EMAIL=… AGENT_PASSWORD=… \
  k6 run loadtest/ratelimit.js
```

## Pass criteria (gates)
- **G1 (ws_fanout, 2 workers):** every WS client receives each `new_message` **exactly once**
  (no dupes, no misses); `new_message_dupes` == 0; p95 delivery < 1s; presence/typing cross workers.
- **G2 (webhook_spike):** webhook p95 < ~150ms and flat as RATE climbs (work is enqueued, not inline);
  queue drains after the run; `pg_stat_activity` stays < ~150.
- **G3 (flip):** above hold at the target worker count under a spike-shaped ramp.

## ephemeral/ — isolated test target (used at gate time)
At a gate, stand up a 2-worker backend on a side port sharing the host but using a throwaway
Postgres DB + Redis DB 15 (so prod is untouched), seed one IG channel + one conversation +
one test agent, point the scripts at it, run, then tear it down. (Documented at gate time;
kept out of the always-on compose.)
