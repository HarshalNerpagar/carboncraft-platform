# Council workstream A: runtime guard (handoff, 2026-11-23)

Branch `council/runtime-20261123` (from `rollback/pre-council-20261123`), worktree
`/opt/carboncraft-worktrees/council-runtime`. Four commits, one per step. Nothing released, restarted or written.

## Summary

| Step | What | Flag | Default |
|---|---|---|---|
| 1 | **False-flip fix (safety fix, ships on).** 429/"rate limit" is a throttle; `usage_limit` trips only on evidence; the 500-chat sweep and every route to the old menu bot are gone; a usage limit holds turns in the queue with one team alert; auto-resume | none | on |
| 2 | **Quota governor**: owner share / effort / base-only by used %, auto-restore at reset, founder target kept apart, audited | `customer_pilot.quota_governor.enabled` | absent = off |
| 3 | **Sticky brain per conversation**: brain recorded at first queued turn; share changes reach new chats only | `customer_pilot.owner_brain.sticky` | absent = on |
| 4 | Junk usage-limit task cleanup | SQL below, **not run** | n/a |

## Why (evidence)

- P1 §5 and §10 weak joint #1, P4 §1.3 and §2.5: one `model_usage_limit` at 13:23:20 IST today, quota 86%, tripped the
  circuit; `/runtime-health` called `activate()` on up to 500 sessions per report with legacy replay: 1,082 sessions to
  the menu bot, 45 menu-bot messages, 7 junk tasks, worker `/fail` and health calls timed out. Nov 19: 5,668 sessions.
- P4 §1.4: no quota guard in code; the 70% rule is applied by hand; restore depends on a task on the founder's Mac.
- P4 §1.1: changing `owner_brain.percent` re-buckets running chats; the `brain_for` docstring claimed "Stable
  assignment per conversation, so nobody flips brains mid-chat", which was false.
- C3 plays 1-2, C1 play 10, C5 verdicts C3·1 (re-read quota before tripping, delete sweep and replay, menu bot never
  answers an active chat), C3·2 (simple governor: thresholds, sticky buckets, auto-restore, effort cap), C1·4 sub-item
  (persist the brain). Hermes: `agent/error_classifier.py` (a 429 is a quota wall only with exhaustion evidence),
  `credential_pool.py` (60 s bench for a sole credential), `account_usage.py` (single weekly `primary` window).

## What changed

### Step 1: false-flip fix

Worker (`customer-pilot/worker.py`, `customer-pilot/runtime_health.py`; also loaded by the design worker):
- `read_metrics` splits the old `LIMIT_WORDS`: usage-limit wording (`usage limit`, `usage_limit_reached`, `quota exceeded`,
  `insufficient_quota`) gives `usage_limit`; `rate limit`, `too many requests` or a bare HTTP 429 give `rate_limited`.
- `process_one`: any limit failure triggers `limit_outcome()`: one bounded `account/rateLimits/read` (the same pattern
  the auth path uses), then `Circuit.update(quota=..., error="model_limit_suspect")`. The code reported to `/fail` is
  `model_usage_limit` only if the circuit tripped, otherwise `model_rate_limited`.
- `Circuit._limit_error`: trips `usage_limit` only if (a) an account read no older than 10 min shows a window at 99% or
  more (cooldown to that window's reset), or (b) 3 distinct limit errors (errors closer than 30 s count once) over at
  least 120 s with no successful inference in between (cooldown 300 s). Otherwise the state becomes `rate_limited`
  with a 60 s claim pause that clears by itself. A completed inference clears the suspect run.
- Recovery from `usage_limit` still needs a fresh account read below 99% (unchanged rule, threshold aligned to 99).
  The monitor reads the account every 60 s while limited (300 s otherwise) so recovery is prompt.
- `worker_loop` no longer feeds a limit error to the circuit a second time.

Backend:
- `api/customer_pilot.py /runtime-health`: the 500-session `activate()` sweep is deleted. A usage limit moves no chat.
  The sign-in (authentication) branch keeps its behaviour (15-minute wait, then staff tasks) but now skips rows another
  request holds (`try_lock_session`, `SKIP LOCKED`) instead of waiting on them. Accepts the new `rate_limited` state.
  A `ready` report closes the outage alert.
- `customer_pilot.fail_run`: `model_usage_limit` / `model_rate_limited` go to `recovery.hold_for_capacity`: the clean,
  live turn goes back to `queued` (no send, no task, no menu bot). Throttle: retried after 60 s, at most 3 times, then
  the ordinary one-retry-then-team recovery (`model_rate_limited` added to `RETRYABLE`). Usage limit: held until the
  account is ready (claims are blocked by `runtime_blocked`), plus `capacity_alert()`.
- `customer_pilot.record_inbound`: no `quota_fallback` activation. During a usage limit a new message is queued as
  normal (no per-chat "Customer needs a staff reply" task, no pause) and `capacity_alert()` runs. A chat parked with the
  old flow before this release returns to Mira on its next message even when the runtime is not fresh-ready (the menu
  bot never answers it); during a sign-in failure it still goes to staff review exactly as before.
- `capacity_alert`: ONE open task "Mira is out of capacity: replies are queued" for the whole outage (advisory lock,
  global dedupe), kind `other` (default owner, so owed-alerts sends one WhatsApp to that person, not one per chat).
  No customer holding reply is sent: the codebase has no honest holding template (the recovery notice says "something
  went wrong", which would be untrue during a multi-day limit).
- `customer_pilot_fallback.py`: `quota_fallback()` and `activate()` deleted (no callers left). Restore, sweep and
  ownership helpers for already-parked chats remain. `learning_analysis` accepts `model_rate_limited`.
- `scripts/mira_replay_guard.sh` also stops replays on `model_rate_limited`.

### Step 2: quota governor (`backend/app/services/customer_pilot_quota_governor.py`, off by default)

Runs inside the `/runtime-health` handler (it already holds the settings row lock and receives the worker's quota every
30 s). Levels on the most constrained reported window: L1 used >= 70% with more than 2 days left: `owner_brain.percent`
0; L2 >= 85%: also `max_effort` capped at `medium`; L3 >= 95%: `owner_brain.force_base=true` (every chat on base, owner
effort floor). Steps up at once, steps down only when a reset is detected (window reset time jumps > 1 h, or usage
drops 25 points below its peak), then recomputes, which restores the target. `quota_governor.target` holds the
founder's share and effort; an edit of `owner_brain.percent`/`max_effort` (even while stepped down) becomes the new
target. Disabling a governor that is holding the brain down restores the target once. Every change: an entry in
`quota_governor.history` (last 30) plus a `quota_governor_change` log line. Thresholds are settable
(`step_down_percent`, `step_down_min_days_left`, `effort_cap_percent`, `effort_cap`, `base_only_percent`).

### Step 3: sticky brain (`customer_pilot_brain.py`)

`assign_brain()` records `handback_state.brain` at a conversation's first queued turn (handback writes copy the whole
dict, like `skip_onboarding`; a founder context reset clears it). `brain_for(cfg, cid, session)` returns the stored
brain when `owner_brain.sticky` is not `false`; `enabled=false` and `force_base` still win, the `always` list still gets
owner. All 10 call sites pass the session. Chats that predate this are recorded with the bucket they have at their next
turn, i.e. exactly today's answer, so **nothing changes at deploy**; behaviour differs only on a later share change,
which is the fix. Default on per the brief ("pure fix"). Note the one consequence: the Nov 26 restore to 20% (by the
governor or by hand) reaches new conversations only.

## Tests

- Baseline before changes (16 pilot files): 536 passed, 0 failed.
- Worker: `python3 -m unittest test_worker test_runtime_health test_design_worker` in `customer-pilot/`: 92 tests OK
  (new: 429 at 86% is a throttle; limit with account at 99%+ trips to the reset and reports `usage_limit`; 3 suspects
  over 2 min trip without a read; parallel slots count once; success resets the run; stale read cannot confirm;
  design-worker codes count; worker loop does not double count).
- Backend: `scripts/test.sh --all` (see "Full suite" below). New/rewritten: `test_customer_pilot_fallback_postgres.py`
  (hold + one alert + auto-resume, throttle retry bound, `/runtime-health` moves no chat and `ready` closes the alert,
  parked chats return to Mira, sign-in path unchanged), `test_customer_pilot_quota_governor.py` (thresholds, levels,
  hold-until-reset, restore, target edits, disable-restore, bounded audit, sticky assignment incl. a Postgres
  first-turn test), updated `test_customer_pilot_auth_blip_postgres.py`, `test_customer_pilot_legacy_coaching_postgres.py`
  and `test_customer_pilot_production_postgres.py` (usage limit no longer fails turns to the team or routes to the old
  flow; legacy send guards still covered for pre-release menu-bot turns), `test_customer_pilot_handback_core_postgres.py`
  (handback_state may now hold only the recorded `brain`). `fail_into_fallback` is kept as a fixture that builds the
  state the old fallback left behind, so the parked-chat sweep tests in `test_customer_pilot_holds_postgres.py` still run.

Full suite on the final head (`--all`, run t11232010197762, VPS load average about 20 from parallel agents):
**3,431 passed, 1 failed, 30 skipped**. The one failure,
`test_customer_pilot_handback_integration_postgres.py::test_private_reviewed_reply_does_not_create_temporary_human_control`,
is a timing flake under load: the test moves a patched clock 1 s past a run whose `created_at` is the real server time,
so a slow staff send between the two makes the zero-second debounce see the new run as future-dated. It passes in
isolation (3 runs, 30/30) and in one worker after every file this branch changed (116/116). Not in KNOWN_FAILURES;
not caused by this branch as far as I can tell, but worth a re-run on a quiet box before release.

## Deploy steps (orchestrator)

Order matters: **backend first** (it must accept the `rate_limited` state and `model_rate_limited` code before any new
worker reports them).

1. Backend release from the merged branch: `scripts/release-backend.sh <slug>` (backend, queue-worker, scheduler).
   No migration: no schema change.
2. Worker files, only after the backend is healthy:
   ```
   install -o root -g root -m 0644 customer-pilot/worker.py customer-pilot/runtime_health.py /usr/local/lib/carboncraft-pilot/
   sha256sum /usr/local/lib/carboncraft-pilot/{worker,runtime_health}.py customer-pilot/{worker,runtime_health}.py
   ```
3. Restart safely. **In-flight runs do not survive a restart**: `KillMode=control-group` kills the running `codex exec`
   children; their 150 s lease then expires and `claim` hands each one to the team (`worker_lease_expired`: chat paused
   plus a "Reply needs team attention" task). Restart only when nothing is running (utilisation is ~10%, so a gap comes
   within seconds):
   ```
   until [ "$(docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -Atc \
     "SELECT (SELECT count(*) FROM customer_pilot_runs WHERE status='running' AND leased_until > now())
           + (SELECT count(*) FROM order_payment_proof_captures WHERE status='running')")" = 0 ]; do sleep 1; done
   systemctl restart carboncraft-pilot
   ```
   (Staff and learning jobs are rare; check `journalctl -u carboncraft-pilot -n 20` shows no `inference_` line pending.)
4. The design worker imports `worker.py`/`runtime_health.py` at start. Until it restarts it keeps the OLD circuit code,
   so a design-side usage/rate-limit string can still trip `usage_limit` for 5 min (now harmless: turns are held, no
   menu bot, one alert). Restart it too when no design job is running:
   `SELECT count(*) FROM customer_pilot_design_jobs WHERE status='running'` = 0, then `systemctl restart carboncraft-pilot-design`.
5. Optional flips (each its own decision):
   ```sql
   -- Governor on, with the founder's target share (20 was the share before today's manual 0; confirm with the founder).
   UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{quota_governor}',
     '{"enabled": true, "target": {"percent": 20, "max_effort": "xhigh"}}'::jsonb) WHERE id = 1;
   -- Sticky brain off (back to the pure hash), only if wanted:
   UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{owner_brain,sticky}', 'false') WHERE id = 1;
   -- quota_fallback_enabled no longer does anything; remove it for clarity:
   UPDATE system_settings SET customer_pilot = customer_pilot - 'quota_fallback_enabled' WHERE id = 1;
   ```
   With the governor on at today's 87% (2.9 days left) it goes straight to L2: share 0 (already 0), owner effort capped
   at medium (affects the `always` founder chat and sticky owner chats). At the Nov 26 reset it restores 20/xhigh.

## Step 4: junk task cleanup (SQL, NOT run)

Read-only count today (open, title "Customer needs help during the usage limit", kind `other`): Oct 6: 8, Oct 22: 13,
Oct 24: 5, Oct 25: 2, Oct 26: 1, Oct 29: 1, Oct 30: 3, **Nov 19: 14, Nov 23: 7** (the 7 junk staff tasks of today are
these 7). 54 in total, more than the 21-30 the memos counted. Part A closes the 21 from the two events; part B (33
October rows) is for the founder to decide. Both exclude `payment_review` and `callback` by construction (kind must be
`other`, exact title). Closing a task changes nothing else (no session, order or payment).

```sql
-- Preview
SELECT (created_at AT TIME ZONE 'Asia/Kolkata')::date AS ist_day, count(*)
FROM customer_pilot_tasks
WHERE title = 'Customer needs help during the usage limit' AND kind = 'other' AND status IN ('open','in_progress')
GROUP BY 1 ORDER BY 1;

-- Part A: the Nov 19 and Nov 23 sweeps (expects exactly 21)
BEGIN;
DO $$ DECLARE n int; BEGIN
  UPDATE customer_pilot_tasks
     SET status = 'resolved', closed_at = now(), closed_by = 'recovery',
         resolution_note = 'Closed as noise: created by the quota-fallback sweep (Nov 19 usage limit / Nov 23 false flip), not by a customer request. Council runtime guard.'
   WHERE title = 'Customer needs help during the usage limit'
     AND kind = 'other' AND kind NOT IN ('payment_review','callback')
     AND status IN ('open','in_progress')
     AND (created_at AT TIME ZONE 'Asia/Kolkata')::date IN (DATE '2026-11-19', DATE '2026-11-23');
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 21 THEN RAISE EXCEPTION 'expected 21 junk usage-limit tasks, found %', n; END IF;
END $$;
COMMIT;

-- Part B (founder decision): the October sweeps (expects exactly 33)
BEGIN;
DO $$ DECLARE n int; BEGIN
  UPDATE customer_pilot_tasks
     SET status = 'resolved', closed_at = now(), closed_by = 'recovery',
         resolution_note = 'Closed as noise: created by an October quota-fallback sweep, not by a customer request. Council runtime guard.'
   WHERE title = 'Customer needs help during the usage limit'
     AND kind = 'other' AND status IN ('open','in_progress')
     AND created_at < TIMESTAMPTZ '2026-11-01 00:00+05:30';
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 33 THEN RAISE EXCEPTION 'expected 33 October usage-limit tasks, found %', n; END IF;
END $$;
COMMIT;
```

## Verification after release

```sql
BEGIN READ ONLY;
-- 1. No chat moved to the old flow since the release (expect 0)
SELECT count(*) FROM customer_pilot_sessions WHERE last_error = 'subscription_usage_fallback' AND updated_at > :release_at;
-- 2. Limit outcomes as the backend saw them
SELECT error, status, count(*) FROM customer_pilot_runs
 WHERE updated_at > :release_at AND error IN ('model_usage_limit','model_rate_limited') GROUP BY 1,2;
-- 3. At most one open outage alert
SELECT count(*) FROM customer_pilot_tasks WHERE title = 'Mira is out of capacity: replies are queued' AND status IN ('open','in_progress');
-- 4. Runtime state and governor (if enabled)
SELECT customer_pilot->'runtime_health'->>'state', customer_pilot->'owner_brain', customer_pilot->'quota_governor'->'level',
       jsonb_array_length(coalesce(customer_pilot->'quota_governor'->'history','[]')) FROM system_settings WHERE id = 1;
-- 5. Sticky assignments being recorded
SELECT handback_state->>'brain', count(*) FROM customer_pilot_sessions WHERE last_inbound_at > :release_at GROUP BY 1;
ROLLBACK;
```
Journal: `journalctl -u carboncraft-pilot --since <release> | grep -E 'inference_failed|quota_read_unavailable'`:
`error_code` is `model_rate_limited` for throttles; `model_usage_limit` should appear only with the account at 99%+.

Offline chaos check (no model call): the worker unit tests inject the fake 429 / exhaustion cases. A live check needs
a dedicated account: with the worker stopped, run `python3 -m unittest -v test_worker` on the host; nothing else.

## Rollback

- Backend: `scripts/release-backend.sh --rollback output/releases/<this release>.json`.
- Worker: `git show rollback/pre-council-20261123:customer-pilot/worker.py` (and `runtime_health.py`) back into
  `/usr/local/lib/carboncraft-pilot/`, then the safe restart above (sha256 of the pre-council files:
  worker `f43ce47f...75dd`, runtime_health `80c4263d...0fb10`).
- The old backend with the new worker is unsafe only in one way: it rejects the `rate_limited` health state (422,
  logged `runtime_health_report_unavailable`). Roll back both together.
- Governor: set `quota_governor.enabled=false` (restores the target once). Sticky: `owner_brain.sticky=false`.
- `handback_state.brain` keys are inert for the old code.

## Open questions for the founder

1. Governor target: 20% owner share and `xhigh` ceiling after the Nov 26 reset?
2. Part B of the cleanup: close the 33 October usage-limit tasks too?
3. During a multi-day limit, customers now get no reply until the reset (turns older than 23 h are dropped at claim).
   Do you want an approved holding line (sent at most once per chat), or the API fallback (C3 play 5)?
4. The outage alert goes to the default task owner via owed-alerts. Should it go to you instead?

## Not done / follow-ups

- Design jobs: `design_rate_limited` is not in the design `RETRYABLE` set, so a throttled design job fails as today.
- `scripts/mira_replay_*.py` `STOP_ERRORS` do not include `model_rate_limited` (the guard script does).
- 54 open usage-limit tasks: the per-session `needs_attention` flags they set are left as they are.
