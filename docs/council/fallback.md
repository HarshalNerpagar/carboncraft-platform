# Council follow-up: confirmed quota exhaustion goes to the old WhatsApp flow (handoff, 2026-11-23)

Branch `council/fallback-20261123` from `7b00b5e` (council-r1 integration head), worktree
`/opt/carboncraft-worktrees/council-fallback`. Nothing released, restarted or written.

## Why

Founder ruling today: "whenever the quota hits, we redirect to our WhatsApp messages flow". The account is dedicated
and reset by hand; there is no API fallback. Council-r1 (runtime guard) had removed the redirect and made a usage
limit hold turns in Mira's queue. This brings the redirect back for a CONFIRMED limit only, without what made the old
one hurt (P1 §5 and §10 #1, P4 §1.3 and §2.5: one 429 at 86% moved 1,082 chats; the 500-chat sweep ran inside
`/runtime-health`, held row locks and timed the worker out; stale chats got junk staff tasks).

## Behaviour

| Runtime state | `quota_fallback_enabled` absent/true (production today: `true`) | `false` |
|---|---|---|
| `rate_limited` (429 / "rate limit" the account read did not confirm) | Never parks. Same turn retried after 60 s (council-r1) | same |
| `usage_limit` (account read >= 99%, or 3 limit errors over >= 2 min: council-r1 worker rule) | Old flow, as before the council (below) | Hold in Mira's queue + one alert (council-r1) |
| back to `ready` (fresh heartbeat) | Parked chats return to Mira by themselves | Queued turns answered |

With the flag on, during a confirmed limit:
- **Failed turn** (`fail_run`, `model_usage_limit`): `activate()` moves the chat to the old flow and replays that turn
  once (pre-council semantics). Payment/order/preview/uncertain-send/staff chats get staff review, as before.
- **New message** (`record_inbound`): routed to the old flow (`activate(..., replay=False)` returns the legacy route),
  for Mira's active chats and for already-parked chats.
- **Fleet move** (`customer_pilot_fallback.sweep_quota_fallback`): runs from a new queue-worker cron
  `quota_fallback_tick_task` every 15 s, **not** inside `/runtime-health` (that handler now only records health).
  Per tick: at most 25 chats moved, 200 looked at; one chat per transaction; rows another request holds are skipped
  (`SKIP LOCKED`), so it never waits; a moved chat is no longer pilot/active, so a second tick never touches it again
  (idempotent). Only chats with an unanswered customer message under 23 h old; everyone else reaches the old flow on
  their next message. Never a chat a person owns (owner `human`, assigned, stopped), and chats that would need staff
  review (payment, order, preview, uncertain send) are left as they are, with no task (the old sweep's 14 + 7 junk
  tasks came from exactly that).
- **One outage alert** (`capacity_alert`), wording now says chats are moving to the old flow. Closes on `ready`.
- **Return**: while ready and fresh, the tick (25 per tick) and every claim (5 per claim) run the pre-council restore
  sweep `sweep_fallback`: parked chats with a customer turn under 23 h go back to Mira, and an unanswered turn is
  queued (a menu-bot answer counts as answered). Any parked chat also returns on its next message once the limit is
  over (also when the heartbeat is stale or only rate-limited).

## Files

- `backend/app/services/customer_pilot_fallback.py`: `quota_fallback()` (flag default on) and `activate()` restored
  from `rollback/pre-council-20261123` (plus `staff_review_allowed`), new `sweep_quota_fallback`,
  `quota_fallback_tick_task`, `replay_enabled`.
- `backend/app/services/customer_pilot.py`: `fail_run` and `record_inbound` routes above; claim's restore sweep gated by
  `replay_enabled` (absent = on; it was `is True`, i.e. off in production).
- `backend/app/queue/worker.py`: cron `quota_fallback_tick_task` at seconds 2/17/32/47, unique, 60 s timeout.
- `backend/app/api/customer_pilot.py`: comment only (no sweep in the request).
- `backend/app/services/customer_pilot_recovery.py`: alert wording per mode.
- `backend/app/services/customer_pilot_handback.py`: `_replayable_pending` ignores the outage alert task on a run, so a
  parked turn can be replayed to Mira on return (otherwise it blocked as `pending_effect_review`).
- Tests: `test_customer_pilot_fallback_postgres.py` (rewritten), `test_customer_pilot_production_postgres.py`,
  `test_customer_pilot_legacy_coaching_postgres.py` (back to the pre-council version: the old flow answers again),
  `test_customer_pilot_final_safety_postgres.py` (restore sweep default).
- Worker files: **unchanged** (council-r1 worker already reports `usage_limit` only on confirmed exhaustion).

## Flags

| Key | Default | Today in production |
|---|---|---|
| `customer_pilot.quota_fallback_enabled` | absent = **on** | `true` |
| `customer_pilot.fallback_replay_enabled` | absent = **on** (was off) | absent |

## Tests

- New/rewritten (all pass): transient 429 never parks (flag on); confirmed limit mid-run parks and replays once to
  the old flow; a new message during a confirmed limit routes to the old flow; the health report moves nothing and the
  cron moves owed chats in batches of 2 then the rest, idempotently, skipping an answered chat, a staff-owned chat and
  a paying chat (no task); parked chats return to Mira after `ready` with no new message and their turn is queued;
  parked chat stays with the old flow while the limit lasts and returns under stale/rate-limited/ready; flag false
  keeps hold-and-queue (the council-r1 tests run with the flag off).
- Worker unit tests: OK (unchanged files).
- `scripts/test.sh --changed` (82 files): 2,190 passed, 1 failed; the failure was
  `test_customer_pilot_final_safety_postgres.py::test_parked_chats_are_not_replayed_on_quota_recovery_until_the_flag_is_on`,
  which asserted the old default (restore sweep off). Rewritten for the new default (absent = on, false = parked until
  the customer writes): that file 68/68. So 2,191/2,191 across the changed set.

## Deploy steps

1. Backend release (backend, **queue-worker**, scheduler) from the merged branch: `scripts/release-backend.sh <slug>`.
   The queue-worker image must carry the new cron. No migration. No worker file copy, no pilot restart.
2. Before release, decide the restore sweep: it is now on by default. Read-only today: 9,002 chats are parked with the
   old flow, **69** of them with a customer message in the last 23 h. Within a minute of release those 69 return to
   Mira; the unanswered ones get a Mira reply (possibly hours late). To keep the old behaviour (return only on the
   customer's next message), set it off first:
   `UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{fallback_replay_enabled}', 'false') WHERE id = 1;`
3. Make sure `carboncraft-pilot-design` was restarted after council-r1 (it imports `worker.py`/`runtime_health.py`).
   An old design process can still trip `usage_limit` on a design 429, and with this branch that would park chats.

## Verification (read-only)

```sql
BEGIN READ ONLY;
-- Moves since release (expect 0 unless the account was really exhausted)
SELECT count(*) FROM customer_pilot_sessions WHERE last_error = 'subscription_usage_fallback' AND updated_at > :release_at;
-- Runtime state at the time (usage_limit only on confirmed exhaustion)
SELECT customer_pilot->'runtime_health' FROM system_settings WHERE id = 1;
-- Junk-task check: no "usage limit" staff tasks from the sweep
SELECT count(*) FROM customer_pilot_tasks WHERE title = 'Customer needs help during the usage limit' AND created_at > :release_at;
-- Parked chats waiting to return
SELECT count(*) FILTER (WHERE last_inbound_at > now() - interval '23 hours') FROM customer_pilot_sessions WHERE owner = 'legacy' AND status = 'fallback';
ROLLBACK;
```
Queue-worker log: `quota_fallback_moved chats=N` per tick that moved anything.

## Rollback

- Release rollback manifest (back to council-r1 behaviour: hold and queue), or
- without a release: `jsonb_set(customer_pilot, '{quota_fallback_enabled}', 'false')` gives hold-and-queue at once.

## Open questions

1. Restore sweep on by default (69 chats now): keep, or set `fallback_replay_enabled=false` before release?
2. A customer with an open payment/order who writes during the outage still gets the pre-council staff review task
   (one per such chat). Keep, or hold those with Mira instead?
