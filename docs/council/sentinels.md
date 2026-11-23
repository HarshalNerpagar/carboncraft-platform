# Workstream E: sentinels and weekly scoreboard

Branch `council/sentinels-20261123` (base `rollback/pre-council-20261123`). New host job only: no backend,
worker, prompt or DB change, no customer-visible behaviour, no flag needed.

## Summary

`ops/sentinels/` is a deterministic watcher. It makes **no LLM call**, runs on the host every 5 minutes from a
systemd timer, reads only, and pages the engineering operator. It does three jobs:

- **14 probes**, each with an id, a severity, a cadence, its SQL or command, a threshold, a message template, an
  owner and a one-line runbook (`python3 ops/sentinels/sentinels.py --list` prints them all).
- **Dedupe by content hash.** The fingerprint is the level plus the sorted item ids. It never includes the
  free text, so a count drifting by one does not re-page.
- **Two scheduled reports:** a daily digest at 08:30 IST and a weekly scoreboard on Monday at 09:00 IST. Both
  are one screen.

The notifier can be `telegram` (needs the env file), `file`, or dry-run to stdout. With no Telegram
configuration it falls back to `/var/lib/carboncraft-sentinels/outbox.log` without failing. A Telegram send
error also falls back to that file.

## Why (evidence)

- **C4 play 2 and play 3:** sentinels and the brief.
- **C3 play 8:** push alerts.
- **C5 (verdicts C4·2 and C4·3):**
  - hash-dedupe, at most one page a day per issue;
  - route pages to the engineering operator, not WhatsApp;
  - weekly scoreboard with no LLM;
  - keep the "source down >50%" detector.
- **P3 and P4:** the list of silent failures each probe covers.
- **Hermes patterns (H §8):**
  - the monitor change-hash: unchanged output means no alert;
  - the cron wake gate: everything is code, the model is never woken;
  - advance-before-run: state is saved before sending, so a message is delivered at most once;
  - one serial timer, never parallel jobs.

## Files

| File | What |
|---|---|
| `ops/sentinels/sentinels.py` | CLI and runner: read-only `Db`, flock, state, notifiers, digest |
| `ops/sentinels/engine.py` | Pure dedupe and paging policy (`decide`, `record_error`, `due_daily`/`due_weekly`) |
| `ops/sentinels/probes.py` | The 14 probes. Thresholds are in one dict `T`; pure `*_eval` functions are unit-tested |
| `ops/sentinels/scoreboard.py` | Weekly scoreboard. Imports `prelude()` from `scripts/mira_weekly_review.py`, so it counts leads and payments the same way |
| `ops/sentinels/test_sentinels.py` | 29 stdlib unit tests: dedupe, thresholds, log parsing, file fallback, end to end with fake probes |
| `ops/sentinels/carboncraft-sentinels.service` / `.timer` | Hardened oneshot (`ProtectSystem=strict`, writes only its `StateDirectory`) on a `*:0/5` timer |
| `ops/sentinels/sentinels.env.example` | Template for `/etc/carboncraft/sentinels.env` |

## Read-only guarantees

- **Database.**
  - Every query runs as `docker exec carboncraft_postgres psql` with `PGOPTIONS=-c default_transaction_read_only=on`,
    the same path as `/root/mira2-alarms.sh` and `mira_weekly_review.py`.
  - Each query is wrapped in `begin read only; set local statement_timeout='25s'; ...; rollback;`.
  - No read-only DB role exists, so none is used.
- **Host commands.** All are read-only:
  - `git --no-optional-locks status`, `ls-tree` and `cat-file`;
  - `systemctl is-active`;
  - `docker logs --tail`;
  - a `docker exec` of a hash-only Python one-liner in the backend container;
  - `shutil.disk_usage`;
  - a backwards tail read of `backup-offsite.log`.
- **The unit** runs with `ProtectSystem=strict` and `ProtectHome=read-only`. It can write only
  `/var/lib/carboncraft-sentinels` (`state.json`, `outbox.log`, `lock`).

## Probes

| id | sev | every | threshold | owner |
|---|---|---|---|---|
| pickup_stuck | page | 15m | A confirmed order pickup intent that is not booked or collected after 2 h. The page also shows the OTP reservation state and the age of the last successful booking | ops |
| backup_offsite | page | 15m | The last `[SUCCESS] Offsite sync complete` is more than 6 h old, or the newest local hourly backup is more than 3 h old | engineering |
| money_disputes | page | 5m | Any `not_received` approval on a live order (level `dispute`), or an open `payment_review` task owned by father or by nobody in the last 14 days | founder |
| qr_no_screenshot | digest | 60m | A pending direct-QR payment more than 24 h old (last 30 days) with no proof attachment or capture | sales |
| codex_quota | page | 5m | Levels: `stale` (no snapshot in 20 min) < `stop_line` (≥70% with more than 2 days left **and owner share > 0**) < `will_exhaust` (least-squares 24 h burn forecast ≥100% before reset) < `exhausted` (≥99%) | engineering |
| runtime_health | page | 5m | Any of: state != `ready`; heartbeat older than 300 s; ≥20 sessions flipped to legacy/fallback in 15 min (the Nov 23 13:23 flip moved 1,081); ≥5 `quota_fallback_staff_review` events in 15 min | engineering |
| stuck_chats | page | 5m | `intent_unowned > 0` in 3 consecutive `stuck_snapshot` lines from the queue worker, or `inv1_unanswered ≥ 3` three times; also fires when no snapshot arrives in 20 min | sales |
| lead_source_down | page | 60m | See the note below this table | founder |
| owed_aging | digest | 60m | Any owed item open for more than 7 days. Shows open / older than 7 d / closed in 24 h per owner | founder |
| disk | page | 5m | `/` at 85% or more (critical at 92%), as df reports it | engineering |
| db_bloat | digest | 60m | Oldest `watchdog_health_metrics` row older than 35 days, or the DB at 5 GB or more | engineering |
| code_drift | digest, **page** if live code is committed nowhere | 60m | Running backend `app/**/*.py` whose git blob id is in no git object (page). Digest only for: a running file that differs from HEAD, a dirty tree under `backend/` or `customer-pilot/`, or a deployed pilot worker file that differs from HEAD | engineering |
| pilot_worker | page | 5m | `carboncraft-pilot` or `-design` not active (`service_down`); or, between 09:00 and 23:00 IST, customer WhatsApp messages in 30 min but no chat inference for 30 min | engineering |
| design_failures | page | 5m | At least 3 failed **and** at least 30% of preview jobs in 60 min | engineering |

**`lead_source_down` threshold.** It reads the last complete IST day and fires in two cases:

- **drop:** that day is below 50% of **both** the trailing 7-day mean and the same-weekday mean of the previous
  4 weeks, with each baseline at least 10 a day;
- **dead:** the source was at most 10% of its old 28-day mean on each of the last 3 days.

Sources:

- website sessions, classified by first UTM or referrer: `ig_organic_social`, `instagram_referral`, `search`,
  `youtube`, `direct`, `paid_social`, `ai_assistant`, plus `website_total`. The residual `web:other` class is
  not paged;
- new WhatsApp and Instagram conversations;
- `ads_ctwa` and `ads_total`.

Because it reads a complete day, its state is stable all day. Its reminder is off (`repage_hours=None`): while
the source stays down, it appears in each daily digest instead of re-paging.

## Paging policy (`engine.decide`, unit-tested)

| Event | Action |
|---|---|
| First fire | Page |
| Level escalates (for example quota `stop_line` → `exhausted`) | Page at once, even inside the daily cap |
| New item ids or a level change while the issue is open | Page if the last page is at least 24 h old. Otherwise it is **held**, and the digest marks the issue "changed since last page". This gives at most one page a day per issue |
| Unchanged | Silent. One `[STILL OPEN 24h]` reminder a day (configurable per probe; off for lead sources) |
| Items only shrink | Silent |
| OK on 2 consecutive evaluations | One `[RESOLVED]` line (pages only). This stops flapping |
| A probe raises | Contained; the other probes still run. After 6 failed runs in a row (30 min) it sends one `[SENTINEL BROKEN]` page. Errors also show in the digest |
| Severity `digest` | Never pages; listed in the 08:30 IST digest while firing |

## Proof: dry run against production (Mon 23 Nov, 19:19 IST, read-only)

Command: `python3 -B ops/sentinels/sentinels.py --once --dry-run --fresh -v --digest --scoreboard`. This is a
first run with an empty state, so every firing page-probe pages once. Order numbers are masked.

```
  pickup_stuck       FIRING page    0.9s
  backup_offsite     FIRING page    0.0s
  money_disputes     FIRING page    0.3s
  qr_no_screenshot   FIRING -       0.4s
  codex_quota        ok     -       0.6s   (87%, but owner share is already 0: J2 rule satisfied)
  runtime_health     ok     -       0.8s
  stuck_chats        ok     -       0.3s
  lead_source_down   FIRING page    2.0s
  owed_aging         FIRING -       0.4s
  disk               ok     -       0.0s   (81% after today's prune)
  db_bloat           FIRING -       1.0s
  code_drift         ok     -       0.6s   (running backend == HEAD 7991352)
  pilot_worker       ok     -       0.6s
  design_failures    ok     -       0.6s
========================================================================
[PAGE] pickup_stuck [stuck] open 0m
12 Shiprocket pickups stuck >2h (oldest 42d; pickup_exception 2, review_required 3, verification_queue 7). OTP reservation: busy (expires 11-23 19:19 IST). Last successful booking 33d ago. Orders: CC-2610-00xx, CC-2610-00xx, CC-2610-00xx, CC-2610-00xx, CC-2610-00xx, CC-2610-00xx, CC-2610-00xx, CC-2611-00xx
Action (ops (Shiprocket panel login)): Log into the Shiprocket seller panel, clear the busy OTP reservation, then rebook; tell waiting customers.

[PAGE] backup_offsite [failing] open 0m
offsite: last success 2026-11-10 12:01:31 host time (13d ago). Latest cause: Offsite host is 99% full (limit 85%) - refusing to sync. Every backup exists only on this VPS.
Action (engineering): Free space on the offsite host (or add a second target) and run scripts/backup-offsite.sh by hand; check backup-offsite.log.

[PAGE] money_disputes [money_task] open 0m
15 open payment_review tasks nobody is alerted about (owner father or none; oldest 18d).
Action (founder (father's queue)): Open the desk money lane: answer each dispute customer and close or reassign each payment_review task.

[PAGE] lead_source_down [down] open 0m
Lead sources down on Sun 22 Nov (IST): web:ig_organic_social dead: 1 or less a day for 3+ days (was 17/day).
Action (founder (growth)): Check what changed for that source yesterday (ad paused, link removed, tracking broken) and fix or confirm it is deliberate.

========================================================================
CarbonCraft sentinels daily digest Mon 23 Nov 19:19 IST
Open issues (4):
- pickup_stuck (0m): 12 Shiprocket pickups stuck >2h (...)
- backup_offsite (0m): offsite: last success 2026-11-10 12:01:31 host time (13d ago). (...)
- money_disputes (0m): 15 open payment_review tasks nobody is alerted about (owner father or none; oldest 18d).
- lead_source_down (0m): Lead sources down on Sun 22 Nov (IST): web:ig_organic_social dead (...)
Digest items (3):
- qr_no_screenshot: 53 direct QRs sent >24h ago (last 30 days) with no payment screenshot; 2 of them crossed 24h since yesterday. Follow-ups are off, so nobody asks.
  -> Daily: pick the QRs from yesterday and send one human check-in each (follow-ups are off).
- owed_aging: Owed items by owner (open / older than 7d / closed in 24h): sayali 189/115/0; piyush 64/43/0; hitesh 40/21/0; father 15/10/0; founder 1/0/0.
  -> Daily: each owner closes or reassigns items older than 7 days; nothing closes order_ready/design_review but a Done tap.
- db_bloat: DB 3.5 GB; watchdog_health_metrics 2.5 GB on disk, ~5.4M rows, oldest 184 days (keep 35). After pruning, VACUUM returns the space to Postgres, not to the disk.
  -> Delete watchdog_health_metrics rows older than 30 days in batches (metrics_retention_days is never applied).

========================================================================
CarbonCraft weekly scoreboard 16 Nov-22 Nov (IST)
Leads 1266 | real convs 520 | advance Rs 11,699 (verified, these leads)
Per 100 real convs: quote / QR / paid
  base        17 /   2 /   0   (n=408, Rs 2,400)
  no session   0 /   0 / 100   (n=1, Rs 1,400)
  owner       41 /   8 /   4   (n=111, Rs 7,899)
All verified cash in week: Rs 16,699 on 12 orders (any lead age, any channel)
Quota peak 100%
Open money tasks 15 (10 older than 7d)
Staff closures (all / Done taps): sayali 13/2, father 3/0, hitesh 3/0, founder 1/0
Top open sentinels:
  pickup_stuck (0m): 12 Shiprocket pickups stuck >2h (...)
  backup_offsite (0m): offsite: last success 2026-11-10 12:01:31 (...)
  money_disputes (0m): 15 open payment_review tasks nobody is alerted about (...)
```

The whole cycle takes about 6 s. The slowest probe is `lead_source_down`, which runs hourly and takes about 2 s.

**Dedupe on production data.** Two real cycles wrote to a throwaway state dir in `/tmp`, which was then deleted.
The second cycle forced every probe with `--probe`.

- **Run 1:** 4 `[PAGE]` messages, plus the digest and the scoreboard (both were due).
- **Run 2:** all 7 firing probes were evaluated, and they produced **0 new messages**.

**Lead-source backtest** over the last 14 days on production data:

- **Nov 10–11:** `chat:whatsapp_new` drop. This is the end of the Oct 30–Nov 4 spike: 85 against 411 a day.
  `web:youtube` also dropped.
- **Nov 16 onward:** `web:ig_organic_social` dead. It burst to 63/166/184/54 sessions on Nov 10–13 and then
  went to 0–1 a day.

So the detector catches the new collapse within 3 days. The Oct 12 version was missed for 6 weeks.

**Same hardening as the unit.** The run was repeated through
`systemd-run --wait --pipe -p ProtectSystem=strict -p ProtectHome=read-only -p PrivateTmp=yes -p NoNewPrivileges=yes -p Environment=HOME=/root`.
That run found that git needs `HOME=/root` to read `safe.directory`, and the unit now sets it.

## Tests

- **Sentinel unit tests:** `python3 -B -m unittest discover -s ops/sentinels -p 'test_*.py' -v` runs
  **29 tests, OK**, both on the host (Python 3.10.12) and on the Mac. They use stdlib only, with no database
  and no network.
- **`scripts/test.sh --root <worktree> --changed rollback/pre-council-20261123`:** reports "changed files: 9 ...
  not covered by backend tests ... selected 0 test file(s)". This branch touches nothing under `backend/`, so
  there are 0 new failures and the known-failure baseline is unchanged. With the default base (the live
  release) the runner selects 81 files. That comes from drift between the base tag and the live release, not
  from this branch. That run was stopped, and no test databases were left behind.

## Deploy (orchestrator)

**1. Merge, then confirm the files are on the host.**

```sh
ls /opt/carboncraft/ops/sentinels/sentinels.py /opt/carboncraft/scripts/mira_weekly_review.py
```

**2. Dry run from the merged checkout.** It changes nothing.

```sh
cd /opt/carboncraft && python3 -B ops/sentinels/sentinels.py --once --dry-run --fresh -v
python3 -B -m unittest discover -s ops/sentinels -p 'test_*.py'
```

**3. Create the env file.** Telegram stays empty until the founder provides a bot; until then output goes to
the outbox file.

```sh
install -d -m 0755 /etc/carboncraft
install -m 0600 -o root -g root /opt/carboncraft/ops/sentinels/sentinels.env.example /etc/carboncraft/sentinels.env
```

**4. Install the units.** Copies of the repo files, like the other `.service` units.

```sh
install -m 0644 /opt/carboncraft/ops/sentinels/carboncraft-sentinels.service /etc/systemd/system/
install -m 0644 /opt/carboncraft/ops/sentinels/carboncraft-sentinels.timer /etc/systemd/system/
systemctl daemon-reload
systemctl start carboncraft-sentinels.service     # one cycle now; check it
systemctl status carboncraft-sentinels.service --no-pager; journalctl -u carboncraft-sentinels -n 30 --no-pager
cat /var/lib/carboncraft-sentinels/outbox.log
systemctl enable --now carboncraft-sentinels.timer
```

The first cycle pages every issue that is firing; 4 are expected today. If it runs on a Monday after 09:00 IST,
it also sends the digest and the scoreboard at once.

**5. Telegram, later.**

1. Put `SENTINELS_TELEGRAM_BOT_TOKEN` and `SENTINELS_TELEGRAM_CHAT_ID` in `/etc/carboncraft/sentinels.env`. No
   restart is needed; the next cycle reads them.
2. Test once with `python3 -B ops/sentinels/sentinels.py --once --probe disk --digest`. This sends a
   real digest.
3. A failed send goes to `outbox.log` prefixed `[telegram failed]`, and the journal logs
   `telegram send failed`. The token is never logged.

## Verification after install

- `systemctl list-timers carboncraft-sentinels.timer` shows the next run within 5 min.
- `journalctl -u carboncraft-sentinels --since -1h` shows one oneshot every 5 min, each exiting 0.
- `python3 -c "import json;s=json.load(open('/var/lib/carboncraft-sentinels/state.json'));print({k:v.get('firing') for k,v in s['probes'].items()}, s.get('digest_key'))"`
  prints the probe states.
- No probe has `errors` greater than 0 in `state.json`.
- `outbox.log` (or Telegram) holds no repeated `[PAGE]` for the same probe within 24 h.

## Rollback

```sh
systemctl disable --now carboncraft-sentinels.timer
rm /etc/systemd/system/carboncraft-sentinels.{service,timer} && systemctl daemon-reload
# optional: rm -r /var/lib/carboncraft-sentinels /etc/carboncraft/sentinels.env
```

Nothing else depends on the sentinels, and they write no product data.

## Not done, risks, open questions

- **Sentinels that act are not built.** These are C4 play 2 4a–c: the quota guard that flips the owner share,
  the false-trip re-read, and the task sweeper. The quota probe **alerts** on the J2 rule and stays quiet when
  the owner share is already 0. Acting is a class-A decision for the founder and belongs to the runtime
  workstream (A).
- **No dead-man's switch.** If the timer dies, nothing says so. The Monday scoreboard and the daily digest are
  the liveness signals: if neither arrives, the sentinels are down. An external heartbeat (for example
  healthchecks.io) needs a founder decision.
- **There is no 08:30 brief header from Claude (C4 play 3).** This is deliberate: C5 asks for a deterministic
  report.
- **Telegram bot and chat id.** The founder must create them and say who the engineering operator is. Until
  then, pages sit in `outbox.log`, so nobody is paged.
- **Money tasks re-page once a day** while the 15 father-owned `payment_review` items stay open. That is the
  intended pressure. If it becomes noise, set `repage_hours=None` on `money_disputes`.
- **`pickup_stuck` includes 3 `review_required` intents from Oct 6.** They may be test or trial leftovers.
  Closing or cancelling them in the panel clears them; nothing in the code excludes them.
- **`code_drift` treats any blob in the shared object store as committed.** Worktrees share that store, so a
  file committed on a branch counts even if it was never pushed. It also ignores files in the image that HEAD
  does not have, such as a stray `/app/app/app/services/` copy of 2 files in the running image. Those count
  only if their content is in no git object.
- **The source classes** follow the A6 analysis. `ig_organic_social` means UTM source `ig`/`instagram` with
  medium `social`. What that source actually is remains the founder's open question (P5 §345).
